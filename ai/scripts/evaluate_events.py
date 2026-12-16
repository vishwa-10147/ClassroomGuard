"""Event-level evaluation on real exam-hall recordings (paper Section VI).

Detection and pose run once per sampled frame; the same results then go through several copies
of the live rules engine (src/pipeline.py) with different settings, so one pass gives:
  * the deployed pipeline ("full"), whose alerts are saved with evidence frames for human review,
  * the ablation stages (detector only -> +2-frame confirmation -> +1 s persistence -> +de-duplication),
  * a persistence sweep (0.5 / 1 / 1.5 / 2 s) for the detection-rate vs false-alarm curve.

Step 1 - run (GPU, resumable: finished videos are skipped):
    .venv/Scripts/python scripts/evaluate_events.py run
    .venv/Scripts/python scripts/evaluate_events.py run --videos sample_videos/306-B.mp4 --limit-seconds 120
Step 2 - review runs/event_eval/review_full.csv (open in Excel): fill correct / right_student /
         in_hand_correct with y or n by looking at each evidence image.
Step 3 - optional ground truth: runs/event_eval/labels.csv with columns video,start_s,end_s,note
         (one row per real phone/calculator use; the video name without folder).
Step 4 - report (no GPU needed):
    .venv/Scripts/python scripts/evaluate_events.py report
"""

import argparse
import copy
import csv
import json
import shutil
import sys
import time
from pathlib import Path

AI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DIR))
OUT = AI_DIR / "runs" / "event_eval"
OBJECT_ALERTS = ("phone_usage", "calculator_usage")
MATCH_AFTER_S = 2.0  # an alert up to 2 s after an event ends still counts for that event
REVIEW_COLS = ["correct", "right_student", "in_hand_correct", "notes"]


def variants(base: dict) -> dict[str, dict]:
    """Rule settings per variant. 'full' is the deployed config unchanged."""
    def make(consecutive=None, persist=None, cooldowns=True):
        cfg = copy.deepcopy(base)
        if consecutive is not None:
            cfg["false_positive_filter"]["min_consecutive_frames"] = consecutive
        for rule in ("phone_usage", "calculator_usage"):
            if persist is not None:
                cfg["cheating_rules"][rule]["alert_after_seconds"] = persist
        if not cooldowns:
            cfg["alerts"]["cooldown"] = 0.0
            cfg["alerts"]["object_cooldown"] = 0.0
        return cfg

    return {
        "full": make(),
        "s1_detector_only": make(consecutive=1, persist=0.0, cooldowns=False),
        "s2_confirm_2frames": make(persist=0.0, cooldowns=False),
        "s3_persist_1s": make(persist=1.0, cooldowns=False),
        "sweep_0.5s": make(persist=0.5),
        "sweep_1.5s": make(persist=1.5),
        "sweep_2.0s": make(persist=2.0),
    }


class Replay:
    """Stands in for the detector / pose model and returns this frame's results."""

    def __init__(self):
        self.detections, self.poses = [], []

    def detect(self, frame):
        return [dict(d) for d in self.detections]  # the filter rescales confidences in place

    def full_analysis(self, frame):
        return list(self.poses)  # the pipeline only reads poses

    def draw_detections(self, frame, detections):
        return None

    def draw_pose(self, frame, analyses):
        return None


def run(args) -> None:
    import cv2
    import yaml

    from recording_worker import VideoClock, sample_frames
    from src.detector import YOLODetector
    from src.gaze_estimator import GazeEstimator
    from src.pipeline import FrameAnalyzer
    from src.pose_analyzer import PoseAnalyzer

    global OUT
    if args.limit_seconds:  # quick tests never mix with the real results
        OUT = OUT / "quick_test"
    base = yaml.safe_load((AI_DIR / args.config).read_text())
    base["cheating_rules"]["posture"]["enabled"] = False  # deployed default; keeps the evaluation to objects
    if args.weights:  # compare a retrained detector with the deployed one on the same footage
        base["models"]["detection"]["weights"] = args.weights
    detector, pose = YOLODetector(base), PoseAnalyzer(base)
    replay = Replay()
    analyzers = {name: FrameAnalyzer(cfg, replay, replay, GazeEstimator(cfg)) for name, cfg in variants(base).items()}
    fps_sample = args.fps or float(base.get("recording_analysis", {}).get("analysis_fps", 10))

    videos = [Path(v) for v in args.videos] if args.videos else sorted((AI_DIR / "sample_videos").glob("*.mp4"))
    if args.shard:  # "i/n": this process takes every n-th video, so parallel processes never overlap
        i, n_shards = map(int, args.shard.split("/"))
        assert 1 <= i <= n_shards, "--shard must be i/n with 1 <= i <= n"
        videos = videos[i - 1::n_shards]
    OUT.mkdir(parents=True, exist_ok=True)
    for n, video in enumerate(videos, 1):
        vdir = OUT / "videos" / video.stem
        if (vdir / "done.json").exists():
            print(f"[{n}/{len(videos)}] {video.name}: already done")
            continue
        shutil.rmtree(vdir / "evidence", ignore_errors=True)  # drop images left by an interrupted run
        (vdir / "evidence").mkdir(parents=True, exist_ok=True)
        cap = cv2.VideoCapture(str(video))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        stride = max(1, round(fps / fps_sample))
        clock = VideoClock()
        states = {name: a.new_state(clock=clock) for name, a in analyzers.items()}
        rows, started, frames = [], time.monotonic(), 0
        spent = {"wait": 0.0, "detect": 0.0, "pose": 0.0, "rules": 0.0}
        tick = time.monotonic()
        for index, frame in prefetch(sample_frames(cap, stride)):
            spent["wait"] += time.monotonic() - tick
            clock.t = index / fps
            if args.limit_seconds and clock.t > args.limit_seconds:
                break
            frames += 1
            t0 = time.monotonic()
            replay.detections = detector.detect(frame)
            t1 = time.monotonic()
            replay.poses = pose.full_analysis(frame)
            t2 = time.monotonic()
            spent["detect"] += t1 - t0
            spent["pose"] += t2 - t1
            for name, analyzer in analyzers.items():
                for alert, _ in analyzer.analyze(states[name], frame, 0).alerts:
                    if alert["alert_type"] not in OBJECT_ALERTS:
                        continue
                    row = {
                        "variant": name, "video": video.name, "t": round(clock.t, 2),
                        "track_id": alert["track_id"], "alert_type": alert["alert_type"],
                        "in_hand": alert.get("in_hand"), "confidence": round(alert.get("confidence", 0), 3),
                        "object_bbox": [int(v) for v in alert.get("object_bbox", [])],
                        "person_bbox": [int(v) for v in alert.get("person_bbox", [])], "evidence": "",
                    }
                    if name == "full":
                        row["evidence"] = save_evidence(cv2, frame, row, vdir / "evidence")
                    else:  # the report needs only when and who for the other variants (keeps files small)
                        row = {k: row[k] for k in ("variant", "video", "t", "track_id", "alert_type")}
                    rows.append(row)
            spent["rules"] += time.monotonic() - t2
            if frames % 300 == 0:
                rate = frames / (time.monotonic() - started)
                ms = " ".join(f"{k} {1000 * v / frames:.0f}" for k, v in spent.items())
                print(f"  {video.name} {clock.t / 60:5.1f} min, {rate:.1f} frames/s, ms/frame: {ms}, "
                      f"GPU {gpu_util()}, {len(rows)} alert rows", flush=True)
            tick = time.monotonic()
        duration = clock.t
        cap.release()
        with open(vdir / "alerts.json", "w") as f:
            json.dump(rows, f)
        (vdir / "done.json").write_text(json.dumps({
            "video": video.name, "duration_s": round(duration, 1), "frames_analysed": frames,
            "sample_fps": fps_sample, "processing_s": round(time.monotonic() - started, 1),
        }))
        print(f"[{n}/{len(videos)}] {video.name}: {duration / 60:.1f} min, "
              f"{sum(r['variant'] == 'full' for r in rows)} alerts (full pipeline)")
    write_review_sheet()


def progress(args) -> None:
    """Percent of footage analysed and time left, from done.json files and the last line of each shard log."""
    import re

    import cv2

    total = {}
    for v in sorted((AI_DIR / "sample_videos").glob("*.mp4")):
        cap = cv2.VideoCapture(str(v))
        total[v.stem] = cap.get(cv2.CAP_PROP_FRAME_COUNT) / (cap.get(cv2.CAP_PROP_FPS) or 25.0)
        cap.release()
    done = {p.parent.name: json.loads(p.read_text())["duration_s"] for p in (OUT / "videos").glob("*/done.json")}
    seconds, rate = sum(done.values()), 0.0
    for log in sorted((AI_DIR / "runs").glob("event_eval_shard*.log")):
        lines = [ln for ln in log.read_text(errors="ignore").splitlines() if "frames/s" in ln]
        m = lines and re.search(r"(\S+)\.mp4\s+([\d.]+) min, ([\d.]+) frames/s", lines[-1])
        if m and m[1] not in done:
            seconds += float(m[2]) * 60
            rate += float(m[3])
    all_s = sum(total.values())
    print(f"{len(done)}/{len(total)} videos done, {seconds / 3600:.1f} of {all_s / 3600:.1f} h analysed "
          f"({100 * seconds / all_s:.1f}%)")
    if rate:  # frames/s over both shards; 10 frames analysed per second of video
        left_h = (all_s - seconds) * 10 / rate / 3600
        print(f"current speed {rate:.0f} frames/s -> about {left_h:.1f} h left")


def prefetch(frames, depth: int = 16):
    """Decode the next frames in a background thread while the GPU works on this one."""
    import queue
    import threading

    q: queue.Queue = queue.Queue(maxsize=depth)
    done = object()

    def work():
        for item in frames:
            q.put(item)
        q.put(done)

    threading.Thread(target=work, daemon=True).start()
    while (item := q.get()) is not done:
        yield item


def gpu_util() -> str:
    try:
        import pynvml
        pynvml.nvmlInit()
        h = pynvml.nvmlDeviceGetHandleByIndex(0)
        u = pynvml.nvmlDeviceGetUtilizationRates(h)
        return f"{u.gpu}% ({pynvml.nvmlDeviceGetMemoryInfo(h).used / 2**30:.1f} GB)"
    except Exception:  # monitoring only; never stop the run for it
        return "n/a"


def save_evidence(cv2, frame, row: dict, folder: Path) -> str:
    """Frame with the student (green) and object (red) boxes, the way the dashboard shows it."""
    img = frame.copy()
    if row["person_bbox"]:
        x0, y0, x1, y1 = row["person_bbox"]
        cv2.rectangle(img, (x0, y0), (x1, y1), (0, 200, 0), 2)
    if row["object_bbox"]:
        x0, y0, x1, y1 = row["object_bbox"]
        cv2.rectangle(img, (x0 - 4, y0 - 4), (x1 + 4, y1 + 4), (0, 0, 255), 3)
    where = "in hand" if row["in_hand"] else "at desk"
    label = f"{row['alert_type']} {where} {row['confidence']:.2f} t={fmt(row['t'])}"
    cv2.putText(img, label, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2)
    name = f"{row['t']:08.2f}_track{row['track_id']}_{row['alert_type']}.jpg"
    cv2.imwrite(str(folder / name), img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return str((folder / name).relative_to(OUT))


def fmt(t: float) -> str:
    return f"{int(t // 60):02d}:{t % 60:04.1f}"


def load_alerts() -> tuple[list[dict], dict[str, float]]:
    rows, durations = [], {}
    for done in sorted((OUT / "videos").glob("*/done.json")):
        info = json.loads(done.read_text())
        durations[info["video"]] = info["duration_s"]
        rows += json.loads((done.parent / "alerts.json").read_text())
    return rows, durations


def write_review_sheet() -> None:
    """review_full.csv: one row per deployed-pipeline alert. Existing review answers are kept."""
    rows, _ = load_alerts()
    path = OUT / "review_full.csv"
    old = {}
    if path.exists():
        with open(path, newline="", encoding="utf-8-sig") as f:
            old = {(r["video"], r["t"], r["track_id"]): r for r in csv.DictReader(f)}
    cols = ["id", "video", "time", "t", "track_id", "alert_type", "where", "confidence", "evidence"] + REVIEW_COLS
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        for i, r in enumerate(x for x in rows if x["variant"] == "full"):
            key = (r["video"], str(r["t"]), str(r["track_id"]))
            w.writerow({
                "id": i + 1, "video": r["video"], "time": fmt(r["t"]), "t": r["t"], "track_id": r["track_id"],
                "alert_type": r["alert_type"], "where": "in hand" if r["in_hand"] else "at desk",
                "confidence": r["confidence"], "evidence": r["evidence"],
                **{c: old.get(key, {}).get(c, "") for c in REVIEW_COLS},
            })
    print(f"Review sheet: {path}")


def match_events(alerts: list[dict], events: list[dict]) -> tuple[int, int]:
    """(events caught, alerts outside every event). Alerts and events must be from labelled videos."""
    caught = sum(
        any(a["video"] == e["video"] and e["start_s"] <= a["t"] <= e["end_s"] + MATCH_AFTER_S for a in alerts)
        for e in events
    )
    false = sum(
        not any(a["video"] == e["video"] and e["start_s"] - MATCH_AFTER_S <= a["t"] <= e["end_s"] + MATCH_AFTER_S
                for e in events)
        for a in alerts
    )
    return caught, false


def _self_test() -> None:
    ev = [{"video": "v", "start_s": 10.0, "end_s": 20.0}, {"video": "v", "start_s": 50.0, "end_s": 55.0}]
    al = [{"video": "v", "t": 21.5}, {"video": "v", "t": 100.0}, {"video": "w", "t": 12.0}]
    assert match_events(al, ev) == (1, 2)


def yes(v: str):
    v = (v or "").strip().lower()
    return True if v in ("y", "yes", "1", "true") else False if v in ("n", "no", "0", "false") else None


def report(args) -> None:
    _self_test()
    rows, durations = load_alerts()
    if not rows and not durations:
        raise SystemExit("No finished videos in runs/event_eval - run step 1 first")
    hours = sum(durations.values()) / 3600
    by_variant: dict[str, list[dict]] = {}
    for r in rows:
        by_variant.setdefault(r["variant"], []).append(r)

    events = []
    labels = OUT / "labels.csv"
    if labels.exists():
        with open(labels, newline="", encoding="utf-8-sig") as f:
            events = [{"video": r["video"], "start_s": float(r["start_s"]), "end_s": float(r["end_s"])}
                      for r in csv.DictReader(f) if r.get("video")]
    labelled = {e["video"] for e in events}
    lab_hours = sum(durations.get(v, 0) for v in labelled) / 3600

    out = [f"# Event-level evaluation\n\n{len(durations)} videos, {hours:.2f} h of footage"
           + (f"; {len(events)} labelled events in {len(labelled)} videos ({lab_hours:.2f} h)" if events else "") + "\n"]

    def stage_row(name: str, label: str) -> str:
        alerts = by_variant.get(name, [])
        cells = [label, f"{len(alerts) / hours:.1f}" if hours else "-"]
        if events:
            on_lab = [a for a in alerts if a["video"] in labelled]
            caught, false = match_events(on_lab, events)
            cells += [f"{false / lab_hours:.1f}" if lab_hours else "-", f"{caught}/{len(events)} ({caught / len(events):.0%})"]
        else:
            cells += ["needs labels", "needs labels"]
        return "| " + " | ".join(cells) + " |"

    out += ["## Ablation (Table: rules engine)\n",
            "| Pipeline stage | Alerts / camera-hour | False alerts / hour (labelled) | Event recall |",
            "|---|---|---|---|"]
    for name, label in (("s1_detector_only", "Detector only, every frame"), ("s2_confirm_2frames", "+ 2-frame confirmation"),
                        ("s3_persist_1s", "+ persistence (1 s)"), ("full", "+ de-duplication (deployed)")):
        out.append(stage_row(name, label))

    sweep = [("sweep_0.5s", 0.5), ("full", 1.0), ("sweep_1.5s", 1.5), ("sweep_2.0s", 2.0)]
    out += ["\n## Persistence sweep (with de-duplication)\n",
            "| Persistence | Alerts / camera-hour | False alerts / hour (labelled) | Event recall |", "|---|---|---|---|"]
    for name, s in sweep:
        out.append(stage_row(name, f"{s} s"))

    # Human review of the deployed pipeline's alerts
    review = OUT / "review_full.csv"
    if review.exists():
        with open(review, newline="", encoding="utf-8-sig") as f:
            rv = list(csv.DictReader(f))
        done = [r for r in rv if yes(r["correct"]) is not None]
        out += ["\n## Review of deployed alerts\n", f"Reviewed {len(done)} of {len(rv)} alerts."]
        if done:
            ok = [r for r in done if yes(r["correct"])]
            share = len(done) / len(rv)
            out.append(f"- Alert precision: {len(ok)}/{len(done)} = {len(ok) / len(done):.1%}")
            out.append(f"- False alerts per camera-hour: {(len(done) - len(ok)) / share / hours:.2f}"
                       + ("" if share == 1 else " (scaled from the reviewed share)"))
            for col, label in (("right_student", "Correct student"), ("in_hand_correct", "In-hand / at-desk correct")):
                ans = [yes(r[col]) for r in ok if yes(r[col]) is not None]
                if ans:
                    out.append(f"- {label}: {sum(ans)}/{len(ans)} = {sum(ans) / len(ans):.1%} (of true alerts)")

    proc = [json.loads(p.read_text()) for p in (OUT / "videos").glob("*/done.json")]
    rate = sum(p["frames_analysed"] for p in proc) / max(1e-9, sum(p["processing_s"] for p in proc))
    out.append(f"\nThroughput during evaluation: {rate:.1f} frames/s (detector + pose + 7 rule variants)")
    (OUT / "report.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))

    if events:
        plot_sweep(by_variant, sweep, events, labelled, lab_hours)
        plot_timeline(args.timeline or sorted(labelled)[0], by_variant.get("full", []), events, durations)


def plot_sweep(by_variant, sweep, events, labelled, lab_hours) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    pts = []
    for name, s in sweep:
        alerts = [a for a in by_variant.get(name, []) if a["video"] in labelled]
        caught, false = match_events(alerts, events)
        pts.append((false / lab_hours, caught / len(events), s))
    fig, ax = plt.subplots(figsize=(3.5, 2.6), dpi=300)
    ax.plot([p[0] for p in pts], [p[1] for p in pts], "o-", color="#1f4e8c")
    for x, y, s in pts:
        ax.annotate(f"{s} s", (x, y), textcoords="offset points", xytext=(4, -10), fontsize=7)
    ax.set_xlabel("False alerts per camera-hour", fontsize=8)
    ax.set_ylabel("Event detection rate", fontsize=8)
    ax.tick_params(labelsize=7)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "fig_persistence_sweep.png")
    print(f"Saved {OUT / 'fig_persistence_sweep.png'}")


def plot_timeline(video: str, alerts, events, durations) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    mins = durations.get(video, 0) / 60
    fig, ax = plt.subplots(figsize=(7.0, 1.6), dpi=300)
    for e in (e for e in events if e["video"] == video):
        ax.axvspan(e["start_s"] / 60, e["end_s"] / 60, ymin=0.1, ymax=0.45, color="#9ecae1", label="Phone use (ground truth)")
    ts = [a["t"] / 60 for a in alerts if a["video"] == video]
    ax.plot(ts, [0.75] * len(ts), "v", color="#c0392b", markersize=5, label="ClassroomGuard alert")
    handles, labels = ax.get_legend_handles_labels()
    uniq = dict(zip(labels, handles))
    ax.legend(uniq.values(), uniq.keys(), fontsize=7, loc="upper right", ncol=2, frameon=False)
    ax.set_xlim(0, mins)
    ax.set_ylim(0, 1.15)
    ax.set_yticks([])
    ax.set_xlabel(f"Time in recording {video} (min)", fontsize=8)
    ax.tick_params(labelsize=7)
    fig.tight_layout()
    fig.savefig(OUT / "fig_timeline.png")
    print(f"Saved {OUT / 'fig_timeline.png'}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="results folder (default runs/event_eval)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--config", default="config_exam.yaml")
    r.add_argument("--videos", nargs="*")
    r.add_argument("--fps", type=float, default=None, help="frames analysed per second (default: config, 10)")
    r.add_argument("--limit-seconds", type=float, default=None, help="only the first N seconds (quick test)")
    r.add_argument("--shard", default=None, help="i/n: process every n-th video starting at i (run n in parallel)")
    r.add_argument("--weights", default=None, help="detector weights instead of the config's")
    rp =sub.add_parser("report")
    rp.add_argument("--timeline", default=None, help="video for the timeline figure (default: first labelled)")
    sub.add_parser("review-sheet")
    sub.add_parser("progress")
    args = ap.parse_args()
    if args.out:
        global OUT
        OUT = AI_DIR / args.out
    {"run": run, "report": report, "progress": progress,
     "review-sheet": lambda a: write_review_sheet()}[args.cmd](args)


if __name__ == "__main__":
    main()
