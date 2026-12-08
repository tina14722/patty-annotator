"""Regenerates the dataset from review_log.jsonl. Sources are never modified."""
import csv
import json
import os
import shutil
from pathlib import Path

from PIL import Image

from . import review_log, sdsc

CLASSES = ["insert", "remove"]


def load_timeline(cfg, case_id):
    path = cfg.work_dir / "cases" / f"{case_id}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["timeline"]
    return sdsc.build_timeline(cfg, case_id)


def exportable(state):
    """Complete segments only. A completed whole-case review replaces that case's windows."""
    done = [s for s in state.values() if s["status"] == "complete"]
    whole = {s["case_id"] for s in done if s["source_type"] == "whole_case"}
    return sorted((s for s in done if s["source_type"] == "whole_case" or s["case_id"] not in whole),
                  key=lambda s: s["video"])


def _materialize(cfg, seg):
    src = cfg.frames_dir(seg["case_id"], "train")
    dst = cfg.output_dir / "frames" / seg["video"]
    n = seg["end"] - seg["start"]
    if dst.exists() and sum(1 for _ in dst.glob("*.jpg")) == n:
        return dst
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for i in range(n):
        a = src / f"{seg['start'] + i:06d}.jpg"
        b = dst / f"{i:06d}.jpg"
        if cfg.link_frames == "hardlink":
            os.link(a, b)
        else:
            shutil.copyfile(a, b)
    return dst


def _source_files(timeline, start, end):
    return [t["file"] for i, t in enumerate(timeline)
            if t["offset"] < end and (i + 1 == len(timeline) or timeline[i + 1]["offset"] > start)]


def build(cfg):
    entries = review_log.read(cfg.log_path)
    state = review_log.replay(entries)
    segs = exportable(state)
    data = cfg.output_dir / "data" / "patty"
    meta = cfg.output_dir / "metadata"
    frames_root = cfg.output_dir / "frames"
    data.mkdir(parents=True, exist_ok=True)
    meta.mkdir(parents=True, exist_ok=True)
    frames_root.mkdir(parents=True, exist_ok=True)
    keep = {s["video"] for s in segs}
    for d in frames_root.iterdir():
        if d.is_dir() and d.name not in keep:
            shutil.rmtree(d)

    videos, manifest, events_rows = [], [], []
    timelines = {}
    for seg in segs:
        d = _materialize(cfg, seg)
        with Image.open(d / "000000.jpg") as im:
            width, height = im.size
        events = []
        for e in seg["events"]:
            event = {"frame": e["frame"] - seg["start"], "label": e["label"], "comment": e["note"]}
            if "first" in e:    # both ends are included
                event["first"], event["last"] = e["first"] - seg["start"], e["last"] - seg["start"]
            events.append(event)
        videos.append({"video": seg["video"], "num_frames": seg["end"] - seg["start"],
                       "num_events": len(events), "events": events, "fps": cfg.fps,
                       "width": width, "height": height})
        tl = timelines.setdefault(seg["case_id"], load_timeline(cfg, seg["case_id"]))
        manifest.append({"video": seg["video"], "case_id": seg["case_id"], "source_type": seg["source_type"],
                         "phase": seg["phase"], "source_files": ";".join(_source_files(tl, seg["start"], seg["end"])),
                         "start_frame": seg["start"], "end_frame": seg["end"], "review_status": seg["status"]})
        for e in seg["events"]:
            entry, seconds = sdsc.locate(tl, e["frame"], cfg.fps)
            events_rows.append({"video": seg["video"], "frame": e["frame"] - seg["start"], "label": e["label"],
                                "case_id": seg["case_id"], "procedure_frame": e["frame"],
                                "source_file": entry["file"], "source_seconds": f"{seconds:.3f}"})

    (data / "class.txt").write_text("\n".join(CLASSES) + "\n", encoding="utf-8")
    (data / "all.json").write_text(json.dumps(videos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _csv(meta / "manifest.csv", manifest, ["video", "case_id", "source_type", "phase", "source_files",
                                           "start_frame", "end_frame", "review_status"])
    _csv(meta / "events.csv", events_rows, ["video", "frame", "label", "case_id", "procedure_frame",
                                            "source_file", "source_seconds"])
    return videos


def _csv(path, rows, fields):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
