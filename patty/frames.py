"""Extracts every case once at 15 fps so a JPG's number equals its SDSC procedure frame."""
import json
import subprocess
from pathlib import Path

from . import sdsc


def _name(n):
    return f"{n:06d}.jpg"


def extract_case(cfg, case_id):
    timeline = sdsc.build_timeline(cfg, case_id)
    train = cfg.frames_dir(case_id, "train")
    review = cfg.frames_dir(case_id, "review")
    train.mkdir(parents=True, exist_ok=True)
    review.mkdir(parents=True, exist_ok=True)
    marks = cfg.work_dir / "extract_done"
    marks.mkdir(parents=True, exist_ok=True)
    for t in timeline:
        mark = marks / f"{case_id}__{t['offset']:06d}.done"
        if mark.exists():
            continue
        graph = (f"[0:v]fps={cfg.fps},split=2[a][b];"
                 f"[a]scale=-2:{cfg.frame_height}[t];[b]scale=-2:{cfg.review_height}[r]")
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", t["path"], "-filter_complex", graph,
               "-map", "[t]", "-q:v", "3", "-start_number", str(t["offset"]), str(train / "%06d.jpg"),
               "-map", "[r]", "-q:v", "4", "-start_number", str(t["offset"]), str(review / "%06d.jpg")]
        print(f"{case_id}: {t['file']} -> frame {t['offset']}", flush=True)
        subprocess.run(cmd, check=True)
        mark.write_text("done\n")
    return verify_case(cfg, case_id, timeline)


def verify_case(cfg, case_id, timeline=None):
    """Confirms frames are contiguous from 0 and writes the case's frame count."""
    timeline = timeline or sdsc.build_timeline(cfg, case_id)
    result = {}
    for kind in ("train", "review"):
        d = cfg.frames_dir(case_id, kind)
        nums = sorted(int(p.stem) for p in d.glob("*.jpg"))
        gaps = sorted(set(range(nums[-1] + 1)) - set(nums)) if nums else []
        result[kind] = {"count": len(nums), "last": nums[-1] if nums else None, "gaps": gaps[:20], "gap_count": len(gaps)}
    info = {"case_id": case_id, "timeline": timeline, "frames": result}
    path = cfg.work_dir / "cases" / f"{case_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    return result
