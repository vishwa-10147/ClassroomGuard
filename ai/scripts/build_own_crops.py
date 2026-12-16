"""Hard-negative / own-camera training data from the exam-hall recordings.

The deployed detector was trained only on other schools' CCTV and web photos, and on these
cameras it fires on pens, paper, hands, shadows and calculators. This script cuts crops from
our own recordings so they can be checked by hand and added to training.

  cut     crops around deployed-pipeline alerts + random desk crops, pre-labelled by the
          current detector (conf >= 0.05). Room 207-B is the held-out test room.
  sheets  3x3 review sheets with numbered candidate boxes (red = phone, blue = calculator)
  build   reads review.csv (id,status,phone,calc: box numbers that are real, status ok/drop)
          and writes YOLO images on a 1280x720 grey canvas so objects keep the inference scale

Crops are 320x320 at inference scale (the pipeline resizes 2560-wide frames to 1280), i.e.
640x640 native pixels, so a reviewer can see every object in the crop.

    .venv/Scripts/python scripts/build_own_crops.py cut
    .venv/Scripts/python scripts/build_own_crops.py sheets
    .venv/Scripts/python scripts/build_own_crops.py build
"""

import argparse
import csv
import json
import random
from pathlib import Path

import sys

import cv2
import numpy as np

AI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DIR))
from src.camera_manager import is_corrupt_frame  # noqa: E402
EVAL = AI_DIR / "runs" / "event_eval"
OUT = AI_DIR / "data" / "own_cctv"
VIDEOS = AI_DIR / "sample_videos"
INFER_W = 1280          # the pipeline's detector input width
CROP = 320              # crop side at inference scale
TEST_ROOM = "207-B"
VAL_VIDEOS = {"206-a-3", "306-B-2"}
EXAM_VIDEOS = {"206-a-3", "206-A-4", "206-A-5", "207-A", "207-A-2", "207-A-3"}
NAMES = ["cell_phone", "calculator"]


def split_of(video: str) -> str:
    return "test" if video.startswith(TEST_ROOM) else "val" if video in VAL_VIDEOS else "train"


def pick(rng: random.Random) -> list[dict]:
    reviewed = {r["id"]: r for r in csv.DictReader(open(EVAL / "review_full.csv", encoding="utf-8-sig"))}
    alerts = [r for r in csv.DictReader(open(EVAL / "review_full.csv", encoding="utf-8-sig"))]
    boxes = {}
    for p in (EVAL / "videos").glob("*/alerts.json"):
        for a in json.loads(p.read_text()):
            if a["variant"] == "full":
                boxes[(a["video"], str(a["t"]), str(a["track_id"]))] = a["object_bbox"]
    for a in alerts:
        a["vid"] = a["video"][:-4]
        a["box"] = boxes[(a["video"], a["t"], a["track_id"])]
    seen, items = set(), []

    def add(a, source):
        key = (a["vid"], round(float(a["t"]) / 5), a["box"][0] // 200, a["box"][1] // 200)
        if key not in seen:
            seen.add(key)
            items.append({"video": a["vid"], "t": float(a["t"]), "cx": (a["box"][0] + a["box"][2]) / 2,
                          "cy": (a["box"][1] + a["box"][3]) / 2, "source": source})

    for a in alerts:  # every alert confirmed as a real phone
        if reviewed[a["id"]]["correct"] == "Y" and split_of(a["vid"]) != "test":
            add(a, "alert_true")
    train_exam = [a for a in alerts if a["vid"] in EXAM_VIDEOS]
    train_other = [a for a in alerts if split_of(a["vid"]) != "test" and a["vid"] not in EXAM_VIDEOS]
    test = [a for a in alerts if split_of(a["vid"]) == "test"]
    for pool, n in ((train_exam, 180), (train_other, 100), (test, 60)):
        for a in rng.sample(pool, min(n, len(pool))):
            add(a, "alert")
    # random desk crops: calculators, phones and ordinary scenes the alerts never point at
    durations = {p.parent.name: json.loads(p.read_text())["duration_s"] for p in (EVAL / "videos").glob("*/done.json")}
    other = [v for v in durations if split_of(v) != "test" and v not in EXAM_VIDEOS]
    tests = [v for v in durations if split_of(v) == "test"]
    for vids, n in ((sorted(EXAM_VIDEOS), 80), (other, 20), (tests, 60)):
        for _ in range(n):
            v = rng.choice(vids)
            items.append({"video": v, "t": rng.uniform(5, durations[v] - 5), "cx": rng.uniform(320, 2240),
                          "cy": rng.uniform(480, 1120), "source": "random"})
    for i, it in enumerate(items):
        it["id"], it["split"] = i + 1, split_of(it["video"])
    return items


def cut(args) -> None:
    from ultralytics import YOLO
    rng = random.Random(2026)
    items = pick(rng)
    model = YOLO(str(AI_DIR / "models" / "exam_detector.before_own.pt"))  # candidates numbered from this model; review.csv depends on it
    (OUT / "crops").mkdir(parents=True, exist_ok=True)
    by_video: dict[str, list[dict]] = {}
    for it in items:
        by_video.setdefault(it["video"], []).append(it)
    for v, its in by_video.items():
        cap = cv2.VideoCapture(str(VIDEOS / f"{v}.mp4"))
        for it in sorted(its, key=lambda x: x["t"]):
            # HEVC: a direct seek lands between keyframes and decodes grey garbage, so seek 6 s early and read forward
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, it["t"] - 6) * 1000)
            while cap.get(cv2.CAP_PROP_POS_MSEC) < it["t"] * 1000 - 1 and cap.grab():
                pass
            ok, frame = cap.read()
            if not ok:
                it["skip"] = True
                continue
            s = INFER_W / frame.shape[1]
            small = cv2.resize(frame, (INFER_W, round(frame.shape[0] * s)), interpolation=cv2.INTER_AREA)
            x0 = int(np.clip(it["cx"] * s - CROP / 2, 0, small.shape[1] - CROP))
            y0 = int(np.clip(it["cy"] * s - CROP / 2, 0, small.shape[0] - CROP))
            crop = small[y0:y0 + CROP, x0:x0 + CROP]
            if is_corrupt_frame(frame) or is_corrupt_frame(crop, 0.2):
                it["skip"] = True
                continue
            cv2.imwrite(str(OUT / "crops" / f"{it['id']:04d}.png"), crop)
            # candidates at inference scale and on the 2x native crop (finds small phones the first pass misses)
            cands = []
            nx, ny = round(x0 / s), round(y0 / s)
            native = frame[ny:ny + 2 * CROP, nx:nx + 2 * CROP]
            for img, f in ((crop, 1.0), (native, 0.5)):
                canvas = np.full((720, INFER_W, 3), 114, np.uint8)
                canvas[40:40 + img.shape[0], 40:40 + img.shape[1]] = img
                res = model.predict(canvas, imgsz=INFER_W, conf=0.03, verbose=False)[0]
                for b, c, p in zip(res.boxes.xyxy.tolist(), res.boxes.cls.tolist(), res.boxes.conf.tolist()):
                    cands.append([int(c), round(float(p), 3), *[round((z - 40) * f, 1) for z in b]])
            it["cands"] = nms(sorted(cands, key=lambda c: -c[1]))
            it.update(x0=x0, y0=y0)
        cap.release()
        print(v, len(its))
    items = [it for it in items if not it.get("skip")]
    (OUT / "crops.json").write_text(json.dumps(items, indent=1))
    print(len(items), "crops,", sum(len(it["cands"]) for it in items), "candidate boxes")


def iou(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / max(1e-9, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def nms(cands: list, thr: float = 0.5) -> list:
    """Class-agnostic: one box per object, highest confidence first; drops boxes outside the crop."""
    keep = []
    for c in cands:
        if c[4] <= 0 or c[5] <= 0 or c[2] >= CROP or c[3] >= CROP:
            continue
        if all(iou(c[2:], k[2:]) < thr for k in keep):
            keep.append(c)
    return keep[:12]


assert nms([[0, .9, 10, 10, 20, 20], [1, .5, 11, 11, 20, 20], [0, .4, 50, 50, 60, 60]]) == [[0, .9, 10, 10, 20, 20], [0, .4, 50, 50, 60, 60]]


def on_canvas(crop, pos=(480, 200)):
    canvas = np.full((720, INFER_W, 3), 114, np.uint8)
    ox, oy = pos
    canvas[oy:oy + CROP, ox:ox + CROP] = crop
    return canvas, (ox, oy)


def sheets(args) -> None:
    items = json.loads((OUT / "crops.json").read_text())
    (OUT / "sheets").mkdir(exist_ok=True)
    S = 480
    for k in range(0, len(items), 9):
        sheet = np.full((3 * (S + 34), 3 * S + 16, 3), 255, np.uint8)
        for j, it in enumerate(items[k:k + 9]):
            img = cv2.resize(cv2.imread(str(OUT / "crops" / f"{it['id']:04d}.png")), (S, S), interpolation=cv2.INTER_CUBIC)
            f = S / CROP
            for n, (c, p, x1, y1, x2, y2) in enumerate(it["cands"], 1):
                col = (0, 0, 255) if c == 0 else (255, 120, 0)
                cv2.rectangle(img, (int(x1 * f) - 2, int(y1 * f) - 2), (int(x2 * f) + 2, int(y2 * f) + 2), col, 1)
                cv2.putText(img, str(n), (int(x1 * f), max(12, int(y1 * f) - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 2)
            r, q = divmod(j, 3)
            y, x = r * (S + 34), q * (S + 8)
            sheet[y + 34:y + 34 + S, x:x + S] = img
            cv2.putText(sheet, f"#{it['id']} {it['video']} {it['split']}", (x + 4, y + 24),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
        cv2.imwrite(str(OUT / "sheets" / f"s{k // 9 + 1:03d}.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
    print((len(items) + 8) // 9, "sheets in", OUT / "sheets")


def parse_nums(s: str) -> list[int]:
    return [int(x) for x in s.replace(";", " ").split()] if s.strip() else []


def build(args) -> None:
    items = {it["id"]: it for it in json.loads((OUT / "crops.json").read_text())}
    review = list(csv.DictReader(open(OUT / "review.csv", encoding="utf-8-sig")))
    rng = random.Random(0)
    counts = {}
    for r in review:
        it = items[int(r["id"])]
        if r["status"].strip() != "ok":
            continue
        split = it["split"]
        img_dir, lab_dir = OUT / split / "images", OUT / split / "labels"
        img_dir.mkdir(parents=True, exist_ok=True)
        lab_dir.mkdir(parents=True, exist_ok=True)
        crop = cv2.imread(str(OUT / "crops" / f"{it['id']:04d}.png"))
        pos = (rng.randrange(0, INFER_W - CROP), rng.randrange(0, 720 - CROP))
        canvas, (ox, oy) = on_canvas(crop, pos)
        lines = []
        for cls, col in ((0, "phone"), (1, "calc")):
            for n in parse_nums(r[col]):
                _, _, x1, y1, x2, y2 = it["cands"][n - 1]
                x1, x2 = np.clip([x1, x2], 0, CROP) + ox
                y1, y2 = np.clip([y1, y2], 0, CROP) + oy
                lines.append(f"{cls} {(x1 + x2) / 2 / INFER_W:.6f} {(y1 + y2) / 2 / 720:.6f} {(x2 - x1) / INFER_W:.6f} {(y2 - y1) / 720:.6f}")
                counts[(split, cls)] = counts.get((split, cls), 0) + 1
        name = f"own_{it['id']:04d}"
        cv2.imwrite(str(img_dir / f"{name}.jpg"), canvas, [cv2.IMWRITE_JPEG_QUALITY, 95])
        (lab_dir / f"{name}.txt").write_text("\n".join(lines) + ("\n" if lines else ""))
        counts[(split, "images")] = counts.get((split, "images"), 0) + 1
    print(counts)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["cut", "sheets", "build"])
    a = ap.parse_args()
    {"cut": cut, "sheets": sheets, "build": build}[a.cmd](a)
