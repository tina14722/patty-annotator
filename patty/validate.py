"""Checks the built dataset against the spec. Returns a list of problems, empty when clean."""
import json

from . import review_log
from .build import CLASSES

FIELDS = {"video", "num_frames", "num_events", "events", "fps", "width", "height"}


def validate(cfg):
    problems = []
    data = cfg.output_dir / "data" / "patty"
    classes = (data / "class.txt").read_text(encoding="utf-8").split()
    if classes != CLASSES:
        problems.append(f"class.txt has unexpected classes: {classes}")
    videos = json.loads((data / "all.json").read_text(encoding="utf-8"))
    state = review_log.replay(review_log.read(cfg.log_path))
    seen = set()
    for v in videos:
        name = v.get("video", "?")
        if set(v) != FIELDS:
            problems.append(f"{name}: unexpected fields {sorted(set(v) ^ FIELDS)}")
            continue
        if name in seen:
            problems.append(f"{name}: duplicate video")
        seen.add(name)
        if v["fps"] != cfg.fps:
            problems.append(f"{name}: fps={v['fps']}")
        if v["height"] != cfg.frame_height:
            problems.append(f"{name}: height={v['height']}")
        d = cfg.output_dir / "frames" / name
        got = sorted(p.name for p in d.glob("*.jpg")) if d.is_dir() else []
        if len(got) != v["num_frames"]:
            problems.append(f"{name}: num_frames={v['num_frames']} but {len(got)} frame files")
        if got != [f"{i:06d}.jpg" for i in range(len(got))]:
            problems.append(f"{name}: frame file names are not contiguous")
        if v["num_events"] != len(v["events"]):
            problems.append(f"{name}: num_events does not match the number of events")
        for e in v["events"]:
            if set(e) not in ({"frame", "label", "comment"}, {"frame", "label", "comment", "first", "last"}):
                problems.append(f"{name}: unexpected event fields {e}")
            elif "first" in e and not 0 <= e["first"] <= e["last"] < v["num_frames"]:
                problems.append(f"{name}: event span out of range {e}")
            elif e["label"] not in CLASSES:
                problems.append(f"{name}: unknown label {e['label']}")
            elif not 0 <= e["frame"] < v["num_frames"]:
                problems.append(f"{name}: event frame out of range {e['frame']}")
        parent = name.rsplit("_part", 1)[0] if name not in state else name
        if state.get(parent, {}).get("status") != "complete":
            problems.append(f"{name}: exported but not finished")
    extra = {p.name for p in (cfg.output_dir / "frames").iterdir() if p.is_dir()} - seen
    if extra:
        problems.append(f"extra folders in frames/: {sorted(extra)[:5]}")
    return problems
