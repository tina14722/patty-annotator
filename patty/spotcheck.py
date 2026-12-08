"""Compares dataset frames for labelled events with frames pulled fresh from the source video."""
import csv
import random

import cv2
import numpy as np

from . import align
from .build import load_timeline


def _corr(a, b):
    a = a.astype(np.float32).ravel() - a.mean()
    b = b.astype(np.float32).ravel() - b.mean()
    return float((a @ b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-6))


def spotcheck(cfg, n=20):
    with open(cfg.output_dir / "metadata" / "events.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    rng = random.Random(cfg.seed)
    picks = rows if len(rows) <= n else rng.sample(rows, n)
    results = []
    for r in picks:
        tl = {t["file"]: t for t in load_timeline(cfg, r["case_id"])}
        src = align.grab(tl[r["source_file"]]["path"], float(r["source_seconds"]), cfg.frame_height)
        path = cfg.output_dir / "frames" / r["video"] / f"{int(r['frame']):06d}.jpg"
        got = cv2.imread(str(path))
        if got.shape != src.shape:
            src = cv2.resize(src, (got.shape[1], got.shape[0]))
        score = _corr(cv2.cvtColor(got, cv2.COLOR_BGR2GRAY), cv2.cvtColor(src, cv2.COLOR_BGR2GRAY))
        results.append({**r, "corr": round(score, 4), "ok": score >= 0.95})
    return results
