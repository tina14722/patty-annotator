"""Draws SDSC boxes on frames pulled straight from the source video, under competing clocks."""
import random
import subprocess
from pathlib import Path

import cv2
import numpy as np

from . import sdsc


def grab(path, seconds, height=360):
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{seconds:.3f}", "-i", str(path), "-frames:v", "1",
           "-vf", f"scale=-2:{height}", "-f", "image2pipe", "-vcodec", "png", "-"]
    data = subprocess.run(cmd, check=True, capture_output=True).stdout
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)


def sheet(cfg, case_id, out_path, n=6):
    timeline = sdsc.build_timeline(cfg, case_id)
    boxes = [b for b in sdsc.read_boxes(cfg.sdsc_dir(case_id))
             if b["label"] == cfg.label and b["conf"] >= 0.8]
    boxes.sort(key=lambda b: b["frame"])
    rng = random.Random(cfg.seed)
    # Late frames expose clock drift best, so sample the last two thirds.
    picks = sorted(rng.sample(boxes[len(boxes) // 3:], n), key=lambda b: b["frame"])
    rows = []
    for b in picks:
        entry = next(t for t in timeline if t["file"] == b["file"])
        cells = []
        for name, rate in (("t=n/15", 15.0), ("t=n/14.985", 15000 / 1001)):
            img = grab(entry["path"], b["local"] / rate)
            h, w = img.shape[:2]
            x0, y0 = int((b["x"] - b["w"] / 2) * w), int((b["y"] - b["h"] / 2) * h)
            x1, y1 = int((b["x"] + b["w"] / 2) * w), int((b["y"] + b["h"] / 2) * h)
            cv2.rectangle(img, (x0, y0), (x1, y1), (0, 255, 0), 2)
            cv2.putText(img, f"{name} frame {b['frame']}", (8, 24), cv2.FONT_HERSHEY_SIMPLEX,
                        0.7, (0, 255, 255), 2)
            cells.append(img)
        rows.append(np.hstack(cells))
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), np.vstack(rows))
    return [b["frame"] for b in picks]
