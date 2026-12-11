"""End-to-end run on a generated video: folders, checks, preparation, labeling, build and the desktop launcher."""
import csv
import json

from patty import build, desktop, media, review_log, validate, workspace
from patty.server import App

HEADER = ["Clip Id", "Video File Name", "Frame Number", "Procedure Level Time", "Procedure Level Frame Number",
          "Tool Id", "Tool Label", "X-center", "Y-center", "Width", "Height", "Confidence"]


def make_case(folder, prefix, video, breakdown=True):
    folder.mkdir(parents=True, exist_ok=True)
    media.run(["-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15", "-t", "20",
               "-pix_fmt", "yuv420p", str(folder / video)], check=True)
    with open(folder / f"{prefix}-Demo-ToolBoundingBoxes.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerow(["x", video, 150, "", 150, 5, "Cotton Patty", 0.5, 0.5, 0.2, 0.2, 0.9])
    if not breakdown:
        return
    with open(folder / f"{prefix}-Demo-Breakdown.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Clip Id", "Video File Name", "Segment Type", "Name", "Starting On", "Ending At",
                    "Procedure Level Time Range", "Procedure Level Frame Range"])
        w.writerow(["x", video, "Phase", "only", "", "", "", "0 - 299"])


def test_full_workflow(tmp_path):
    cfg = desktop.prepare_workspace(tmp_path)
    app = App(cfg)
    assert app.home()["cases"] == [] and app.home()["next"] is None
    # One surgery with its videos and CSVs in the two shared folders, one in a subfolder of its own.
    make_case(cfg.videos_dir, "Demo_01", "clip.mp4")
    for p in cfg.videos_dir.glob("*.csv"):
        p.replace(cfg.sdsc_dir / p.name)
    make_case(cfg.data_root / "second surgery", "Demo_02", "clip.mp4")
    home = app.home()
    assert [c["case_id"] for c in home["cases"]] == ["demo_01", "demo_02"]
    assert home["ready"] == 2 and home["next"] == "extract"

    app.set_reviewer("Test Person")
    assert json.loads(cfg.path.read_text())["reviewer"] == "Test Person"
    app.start_prepare()
    app_thread_wait(app)
    home = app.home()
    assert home["prepare"]["error"] is None and home["next"] == "review" and home["queued_segments"] == 2

    # A third surgery added later, without the optional Breakdown.csv, is prepared on its own;
    # the queue keeps the first two.
    make_case(cfg.data_root / "third", "Demo_03", "other.mp4", breakdown=False)
    third = app.home()["cases"][2]
    assert third["problems"] == [] and third["breakdown"] is False and app.home()["next"] == "extract"
    app.start_prepare()
    app_thread_wait(app)
    assert app.home()["next"] == "review" and app.home()["queued_segments"] == 3
    assert [s["phase"] for s in app.queue if s["case_id"] == "demo_03"] == [""]

    seg = app.queue[0]
    assert (seg["start"], seg["end"]) == (75, 226)
    app.log.apply(seg, "event", "I", "insert", 150, first=148, last=152)
    app.log.apply(seg, "complete", "N")
    assert app.log.entries[0]["reviewer"] == "Test Person"
    videos = build.build(cfg)
    assert validate.validate(cfg) == []
    assert videos[0]["events"] == [{"frame": 75, "label": "insert", "comment": "", "first": 73, "last": 77}]

    # An excluded part is cut out of the clip; the insert before it stays in the first piece.
    app.log.apply(app.queue[1], "event", "M", "exclude", 0, first=app.queue[1]["start"] + 60,
                  last=app.queue[1]["start"] + 89)
    app.log.apply(app.queue[1], "complete", "N")
    videos = build.build(cfg)
    assert validate.validate(cfg) == []
    names = [v["video"] for v in videos]
    assert f"{app.queue[1]['video']}_part1" in names and app.queue[1]["video"] not in names
    assert (cfg.output_dir / "metadata" / "excluded.csv").read_text().count("\n") == 2

    shared = workspace.shared_dir(cfg) / "review_log.jsonl"
    other = review_log.Log(shared, "Colleague")
    other.apply(seg, "complete", "N")
    assert app.home()["received"] == ["review_log.jsonl"]
    workspace.import_labels(cfg)
    app.reload()
    # The received file replaced yours; its events show who made them and you can change them.
    assert app.home()["received"] == [] and app.log.state()[seg["video"]]["status"] == "complete"
    other.apply(seg, "reopen", "O")
    other.apply(seg, "event", "R", "remove", 160, first=158, last=162)
    workspace.import_labels(cfg, shared)
    app.reload()
    [ev] = app.segment(seg["video"])["events"]
    assert ev["by"] == "Colleague" and app.state()["people"] == ["Test Person", "Colleague"]
    app.log.edit_event(seg, "note", ev["id"], note="checked")
    [ev] = app.segment(seg["video"])["events"]
    assert (ev["note"], ev["edited_by"]) == ("checked", "Test Person")


def app_thread_wait(app, seconds=120):
    import time
    end = time.time() + seconds
    while app.prepare_state["running"] and time.time() < end:
        time.sleep(0.2)
    assert not app.prepare_state["running"]


def test_desktop_smoke_test(tmp_path):
    desktop.main(["--workspace", str(tmp_path), "--smoke-test"])
    assert (tmp_path / "config.json").exists() and (tmp_path / "shared_labels").is_dir()


def test_only_segment_frames_are_extracted_and_numbered_like_a_full_extraction(tmp_path):
    from patty import frames, segments
    cfg = desktop.prepare_workspace(tmp_path)
    folder = cfg.data_root / "s"
    make_case(folder, "Demo_01", "a.mp4")
    make_case(folder, "Demo_01", "b.mp4")
    # One case of two files: b.mp4 starts at case frame 300.
    with open(folder / "Demo_01-Demo-ToolBoundingBoxes.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerow(["x", "a.mp4", 150, "", 150, 5, "Cotton Patty", 0.5, 0.5, 0.2, 0.2, 0.9])
        w.writerow(["x", "b.mp4", 40, "", 340, 5, "Cotton Patty", 0.5, 0.5, 0.2, 0.2, 0.9])
    case = cfg.cases[0]["case_id"]
    segments.add_new_cases(cfg)
    frames.extract_case(cfg, case)
    want = sorted(f for a, b in frames.needed_ranges(cfg, case) for f in range(a, b))
    got = sorted(int(p.stem) for p in cfg.frames_dir(case, "review").glob("*.jpg"))
    assert got == want and len(got) < 600
    # The same frames, extracted the old way (every frame of each file, numbered from its offset).
    full = tmp_path / "full"
    full.mkdir()
    for name, offset in (("a.mp4", 0), ("b.mp4", 300)):
        media.run(["-v", "error", "-y", "-i", str(folder / name), "-vf", f"fps={cfg.fps},scale=-2:{cfg.review_height}",
                   "-q:v", "4", "-start_number", str(offset), str(full / "%06d.jpg")], check=True)
    for f in want:
        assert (cfg.frames_dir(case, "review") / f"{f:06d}.jpg").read_bytes() == (full / f"{f:06d}.jpg").read_bytes(), f
    assert frames.missing_ranges(cfg, case) == []
    # A longer segment later only extracts what is missing.
    segments.save(cfg, segments.load(cfg) + [segments.make_segment(case, 0, 40, "whole_case")])
    assert frames.missing_ranges(cfg, case) == [[0, 40]]
    assert frames.extract_case(cfg, case)["written_now"] == 40


def test_export_asks_for_a_folder_once_then_replaces_the_file_there(tmp_path, monkeypatch):
    from patty import picker
    cfg = desktop.prepare_workspace(tmp_path / "ws")
    app = App(cfg)
    out = tmp_path / "exports"
    out.mkdir()
    asked = []
    monkeypatch.setattr(picker, "choose_folder", lambda title: asked.append(title) or out)
    seg = {"video": "c_000000_000100", "case_id": "c", "start": 0, "end": 100, "source_type": "sdsc_candidate", "phase": ""}
    app.log.apply(seg, "complete", "N")
    assert "review_log_export.jsonl" in app.export_chosen() and len(asked) == 1
    app.log.apply(seg, "reopen", "O")
    assert "Exported 2 records" in app.export_chosen() and len(asked) == 1
    app.export_chosen(choose=True)
    assert len(asked) == 2 and [p.name for p in out.iterdir()] == ["review_log_export.jsonl"]
