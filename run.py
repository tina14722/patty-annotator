#!/usr/bin/env python3
"""Command line entry point. See README.md for the workflow."""
import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from patty.config import Config


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(Path(__file__).parent / "config.json"))
    ap.add_argument("--output", default=None, help="use another output folder, e.g. for a demo run")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup", help="create config.json and the folders for videos, SDSC CSVs and received labels")
    sub.add_parser("check", help="check that videos and SDSC CSVs are in place")
    il = sub.add_parser("import-labels", help="use a review_log.jsonl received from another annotator")
    il.add_argument("--file", default=None, help="label file to import (default: the one in shared_labels/)")
    a = sub.add_parser("align-check")
    a.add_argument("--case", required=True)
    a.add_argument("--n", type=int, default=6)
    e = sub.add_parser("extract")
    e.add_argument("--case", default=None)
    sub.add_parser("segments")
    w = sub.add_parser("whole-case")
    w.add_argument("--case", required=True)
    x = sub.add_parser("extend")
    x.add_argument("--video", required=True)
    x.add_argument("--left", type=float, required=True, help="seconds to add before the start")
    xr = sub.add_parser("continue")
    xr.add_argument("--video", required=True)
    xr.add_argument("--right", type=float, required=True, help="seconds to add after the end, as a new segment")
    r = sub.add_parser("review")
    r.add_argument("--port", type=int, default=8765)
    sub.add_parser("build")
    sc = sub.add_parser("spotcheck")
    sc.add_argument("--n", type=int, default=20)
    args = ap.parse_args()
    if not Path(args.config).exists():
        if args.cmd != "setup":
            sys.exit(f"Config file not found: {args.config}\nRun `python3 run.py setup` first.")
        Path(args.config).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(__file__).parent / "config.example.json", args.config)
        print(f"Created {Path(args.config).resolve()} from config.example.json.")
    cfg = Config(args.config, args.output)
    if args.cmd == "setup":
        from patty import workspace
        made = workspace.setup(cfg)
        print("\nThese folders are ready (subfolders inside them are fine):")
        print(f"\n  Videos (.mp4) of every surgery    ->  {made[0]}")
        print(f"  SDSC CSVs of every surgery        ->  {made[1]}")
        print(f"  Received labels (optional)        ->  {made[2]}")
        print(f"\nOpen {Path(args.config).resolve()} and set \"reviewer\" to your name.")
        print("Then copy the files into the folders above and run: python3 run.py check")
        return
    if args.cmd == "check":
        from patty import workspace
        lines, problems = workspace.check(cfg)
        print("\n".join(lines))
        sys.exit(1 if problems else 0)
    if args.cmd == "import-labels":
        from patty import workspace
        try:
            print(workspace.import_labels(cfg, args.file))
        except ValueError as err:
            sys.exit(str(err))
        print("Next: python3 run.py check")
        return
    if args.cmd == "align-check":
        from patty import align
        out = cfg.work_dir / "align" / f"{args.case}.jpg"
        print(align.sheet(cfg, args.case, out, args.n), out)
    elif args.cmd == "extract":
        from patty import frames, segments
        added = segments.add_new_cases(cfg)
        if added:
            print("Added to the review queue:", ", ".join(added), flush=True)
        for c in (cfg.ready_cases if args.case is None else [cfg.case(args.case)]):
            print(c["case_id"], frames.extract_case(cfg, c["case_id"]), flush=True)
    elif args.cmd == "segments":
        from patty import segments
        segs = segments.write_all(cfg)
        for c in cfg.ready_cases:
            for kind in ("sdsc_candidate", "random_background"):
                mine = [x for x in segs if x["case_id"] == c["case_id"] and x["source_type"] == kind]
                print(c["case_id"], kind, len(mine), "segments", round(sum(x["end"] - x["start"] for x in mine) / cfg.fps / 60, 1), "minutes")
    elif args.cmd == "whole-case":
        from patty import segments
        print(segments.add_whole_case(cfg, args.case))
    elif args.cmd == "extend":
        from patty import review_log, segments
        print(segments.extend(cfg, args.video, args.left, review_log.read(cfg.log_path)))
    elif args.cmd == "continue":
        from patty import review_log, segments
        new, gone = segments.continue_after(cfg, args.video, args.right, review_log.read(cfg.log_path))
        print(new)
        print("absorbed:", gone)
    elif args.cmd == "review":
        from patty import server
        server.serve(cfg, args.port)
    elif args.cmd == "build":
        from patty import build, report, validate
        videos = build.build(cfg)
        problems = validate.validate(cfg)
        rows = report.build_report(cfg)
        print(f"Exported {len(videos)} segments")
        for r in rows:
            print(r)
        for p in problems:
            print("Problem:", p)
        print("Validation passed" if not problems else f"Validation failed: {len(problems)} problem(s)")
        sys.exit(1 if problems else 0)
    elif args.cmd == "spotcheck":
        from patty import spotcheck
        results = spotcheck.spotcheck(cfg, args.n)
        for r in results:
            print(r["video"], r["frame"], r["label"], r["corr"], "pass" if r["ok"] else "FAIL")
        print(f"{sum(r['ok'] for r in results)}/{len(results)} passed")


if __name__ == "__main__":
    main()
