"""Reads SDSC exports. Results here only locate footage; they are never labels."""
import csv
import re
from collections import defaultdict

from . import media


def read_boxes(csv_path):
    """Yields every box row of a ToolBoundingBoxes.csv, using Procedure Level Frame Number as the frame."""
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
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


def read_phases(csv_path):
    """Returns merged [(name, start, end)] from a Breakdown.csv, in procedure frames, end exclusive."""
    rows = []
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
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


def build_timeline(cfg, case_id):
    """Orders the case's video files and maps each to its procedure-frame offset.

    Offsets come from SDSC (Procedure Level Frame Number minus Frame Number).
    Every video named in the SDSC box export must be on disk.
    """
    offsets = defaultdict(set)
    for b in read_boxes(cfg.boxes_csv(case_id)):
        offsets[b["file"]].add(b["frame"] - b["local"])
    for name, vals in offsets.items():
        if len(vals) != 1:
            raise ValueError(f"{name}: inconsistent SDSC offsets {sorted(vals)}")
    files = cfg.video_files(case_id)
    missing = set(offsets) - {p.name for p in files}
    if missing:
        raise ValueError(f"{case_id}: SDSC names files not on disk: {sorted(missing)}")
    known = sorted((next(iter(offsets[p.name])), p) for p in files if p.name in offsets)
    timeline = []
    for off, p in known:
        info = media.probe(p)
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
