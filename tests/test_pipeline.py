"""End-to-end run on a generated video: folders, checks, preparation, labeling, build and the desktop launcher."""
import csv
import json

from patty import build, desktop, media, review_log, validate, workspace
from patty.server import App

HEADER = ["Clip Id", "Video File Name", "Frame Number", "Procedure Level Time", "Procedure Level Frame Number",
          "Tool Id", "Tool Label", "X-center", "Y-center", "Width", "Height", "Confidence"]


def make_case(folder, prefix, video):
    folder.mkdir(parents=True, exist_ok=True)
    media.run(["-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15", "-t", "20",
               "-pix_fmt", "yuv420p", str(folder / video)], check=True)
    with open(folder / f"{prefix}-Demo-ToolBoundingBoxes.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerow(["x", video, 150, "", 150, 5, "Cotton Patty", 0.5, 0.5, 0.2, 0.2, 0.9])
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

    # A third surgery added later is prepared on its own; the queue keeps the first two.
    make_case(cfg.data_root / "third", "Demo_03", "other.mp4")
    assert app.home()["next"] == "extract"
    app.start_prepare()
    app_thread_wait(app)
    assert app.home()["next"] == "review" and app.home()["queued_segments"] == 3

    seg = app.queue[0]
    assert (seg["start"], seg["end"]) == (75, 226)
    app.log.apply(seg, "event", "I", "insert", 150, first=148, last=152)
    app.log.apply(seg, "complete", "N")
    assert app.log.entries[0]["reviewer"] == "Test Person"
    videos = build.build(cfg)
    assert validate.validate(cfg) == []
    assert videos[0]["events"] == [{"frame": 75, "label": "insert", "comment": "", "first": 73, "last": 77}]

    shared = workspace.shared_dir(cfg) / "review_log.jsonl"
    other = review_log.Log(shared, "Colleague")
    other.apply(seg, "complete", "N")
    assert app.home()["received"] == ["review_log.jsonl"]
    workspace.import_labels(cfg)
    app.reload()
    assert app.home()["received"] == [] and app.log.state()[seg["video"]]["events"] == []


def app_thread_wait(app, seconds=120):
    import time
    end = time.time() + seconds
    while app.prepare_state["running"] and time.time() < end:
        time.sleep(0.2)
    assert not app.prepare_state["running"]


def test_desktop_smoke_test(tmp_path):
    desktop.main(["--workspace", str(tmp_path), "--smoke-test"])
    assert (tmp_path / "config.json").exists() and (tmp_path / "shared_labels").is_dir()
