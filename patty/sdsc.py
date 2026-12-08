"""Reads SDSC exports. Results here only locate footage; they are never labels."""
import csv
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path


def _one(directory, suffix):
    found = sorted(Path(directory).glob(f"*{suffix}"))
    if len(found) != 1:
        raise FileNotFoundError(f"expected one *{suffix} in {directory}, found {len(found)}")
    return found[0]


def read_boxes(sdsc_dir):
    """Yields every box row using Procedure Level Frame Number as the frame."""
    with open(_one(sdsc_dir, "ToolBoundingBoxes.csv"), encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            yield {
                "file": r["Video File Name"],
                "local": int(float(r["Frame Number"])),
                "frame": int(float(r["Procedure Level Frame Number"])),
                "label": r["Tool Label"],
                "x": float(r["X-center"]), "y": float(r["Y-center"]),
                "w": float(r["Width"]), "h": float(r["Height"]),
                "conf": float(r["Confidence"]),
            }


def read_phases(sdsc_dir):
    """Returns merged [(name, start, end)] in procedure frames, end exclusive."""
    rows = []
    with open(_one(sdsc_dir, "Breakdown.csv"), encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["Segment Type"] != "Phase":
                continue
            a, b = re.split(r"\s*-\s*", r["Procedure Level Frame Range"].strip())
            rows.append((r["Name"], int(a), int(b) + 1))
    rows.sort(key=lambda x: x[1])
    merged = []
    for name, a, b in rows:
        if merged and merged[-1][0] == name:
            merged[-1] = (name, merged[-1][1], b)
        else:
            merged.append((name, a, b))
    return merged


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate,nb_frames:format=duration", "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    d = json.loads(out)
    s = d["streams"][0]
    num, den = s["avg_frame_rate"].split("/")
    return {"width": s["width"], "height": s["height"], "fps": int(num) / int(den),
            "nb_frames": int(s.get("nb_frames", 0)), "duration": float(d["format"]["duration"])}


def build_timeline(cfg, case_id):
    """Orders the case's video files and maps each to its procedure-frame offset.

    Offsets come from SDSC (Procedure Level Frame Number minus Frame Number).
    Every .mp4 in the case's video folder must appear in the SDSC box export.
    """
    offsets = defaultdict(set)
    for b in read_boxes(cfg.sdsc_dir(case_id)):
        offsets[b["file"]].add(b["frame"] - b["local"])
    for name, vals in offsets.items():
        if len(vals) != 1:
            raise ValueError(f"{name}: inconsistent SDSC offsets {sorted(vals)}")
    files = sorted(p for p in cfg.video_dir(case_id).iterdir() if p.suffix.lower() == ".mp4")
    missing = set(offsets) - {p.name for p in files}
    if missing:
        raise ValueError(f"{case_id}: SDSC names files not on disk: {sorted(missing)}")
    known = sorted((next(iter(offsets[p.name])), p) for p in files if p.name in offsets)
    unknown = [p for p in files if p.name not in offsets]
    if unknown:
        raise ValueError(f"{case_id}: no SDSC boxes for {[p.name for p in unknown]}; set offsets by hand")
    timeline = []
    for off, p in known:
        info = probe(p)
        timeline.append({"file": p.name, "path": str(p), "offset": off,
                         "frames": int(info["duration"] * cfg.fps), **info})
    return timeline


def total_frames(timeline):
    return timeline[-1]["offset"] + timeline[-1]["frames"]


def locate(timeline, frame, fps):
    """Returns (entry, seconds into that file) for a procedure frame."""
    entry = timeline[0]
    for t in timeline:
        if t["offset"] <= frame:
            entry = t
    return entry, (frame - entry["offset"]) / fps
