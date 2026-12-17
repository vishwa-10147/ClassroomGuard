"""Box-level comparison of two detectors on the held-out own-camera crops (room 207-B).

Counts, per model, at the deployed per-class thresholds (config_exam.yaml):
  phones found / missed, calculators found / missed, false boxes (any class), crops with a false box.
A prediction matches a label of the same class at IoU >= 0.3 (objects are 10-40 px, so a loose IoU).

    .venv/Scripts/python scripts/compare_detectors.py models/exam_detector.before_own.pt models/exam_detector_own.pt
"""

import json
import sys
from pathlib import Path

import yaml

AI_DIR = Path(__file__).resolve().parents[1]
TEST = AI_DIR / "data" / "own_cctv" / "test"
NAMES = ["cell_phone", "calculator"]


def iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / max(1e-9, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def score(preds: list, labels: list) -> dict:
    """preds/labels: [cls, x1, y1, x2, y2]; greedy one-to-one matching, highest-confidence first."""
    used, tp = set(), [0, 0]
    false = 0
    for p in preds:
        best = max((j for j, g in enumerate(labels) if g[0] == p[0] and j not in used),
                   key=lambda j: iou(p[1:], labels[j][1:]), default=None)
        if best is not None and iou(p[1:], labels[best][1:]) >= 0.3:
            used.add(best)
            tp[p[0]] += 1
        else:
            false += 1
    n = [sum(g[0] == c for g in labels) for c in (0, 1)]
    return {"tp": tp, "n": n, "false": false}


assert score([[0, 0, 0, 10, 10], [0, 50, 50, 60, 60]], [[0, 1, 1, 10, 10]]) == {"tp": [1, 0], "n": [1, 0], "false": 1}


def main() -> None:
    from ultralytics import YOLO
    thr = yaml.safe_load((AI_DIR / "config_exam.yaml").read_text())["models"]["detection"]["class_confidence"]
    thr = [thr["cell_phone"], thr["calculator"]]
    images = sorted((TEST / "images").glob("*.jpg"))
    out = {}
    for w in sys.argv[1:]:
        model = YOLO(w)
        tot = {"tp": [0, 0], "n": [0, 0], "false": 0, "crops_with_false": 0, "empty_crops": 0, "empty_with_false": 0}
        for img in images:
            W, H = 1280, 720
            labels = []
            for line in (TEST / "labels" / f"{img.stem}.txt").read_text().split("\n"):
                if line.strip():
                    c, x, y, w_, h_ = map(float, line.split())
                    labels.append([int(c), (x - w_ / 2) * W, (y - h_ / 2) * H, (x + w_ / 2) * W, (y + h_ / 2) * H])
            r = model.predict(str(img), imgsz=1280, conf=0.10, verbose=False)[0]
            kept = sorted(((p, int(c), b) for b, c, p in zip(r.boxes.xyxy.tolist(), r.boxes.cls.tolist(), r.boxes.conf.tolist())
                           if p >= thr[int(c)]), key=lambda q: -q[0])
            preds = [[c, *b] for _, c, b in kept]
            s = score(preds, labels)
            for k in ("tp", "n"):
                tot[k] = [a + b for a, b in zip(tot[k], s[k])]
            tot["false"] += s["false"]
            tot["crops_with_false"] += s["false"] > 0
            if not labels:
                tot["empty_crops"] += 1
                tot["empty_with_false"] += s["false"] > 0
        out[Path(w).name] = tot
        print(f"{Path(w).name}: phones {tot['tp'][0]}/{tot['n'][0]}, calculators {tot['tp'][1]}/{tot['n'][1]}, "
              f"false boxes {tot['false']} in {tot['crops_with_false']}/{len(images)} crops "
              f"(empty crops with a false box: {tot['empty_with_false']}/{tot['empty_crops']})")
    (AI_DIR / "runs" / "compare_detectors_207B.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
