import json
import random
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent.parent))
from patty import build, report, review_log, segments, validate
from patty.config import Config


def test_merge_touching_windows():
    assert segments.merge_detections([100, 110, 300], 10, 1000) == [(90, 121), (290, 311)]


def test_merge_clamps_to_video():
    assert segments.merge_detections([2, 998], 10, 1000) == [(0, 13), (988, 1000)]


def test_background_avoids_detections_and_covers_phases():
    windows = [(100, 200), (500, 600)]
    phases = [("a", 0, 500), ("b", 500, 1000)]
    picks = segments.sample_background(windows, 1000, phases, 50, 200, random.Random(1))
    assert {name for _, _, name in picks} == {"a", "b"}
    for a, b, _ in picks:
        assert all(b <= x or a >= y for x, y in windows)
    assert all(p[1] <= q[0] for p, q in zip(picks, picks[1:]))


def test_background_is_repeatable():
    args = ([(100, 200)], 5000, [("a", 0, 5000)], 50, 500)
    assert segments.sample_background(*args, random.Random(7)) == segments.sample_background(*args, random.Random(7))


SEG = {"video": "c_000010_000030", "case_id": "c", "start": 10, "end": 30, "source_type": "sdsc_candidate", "phase": "nasal"}


@pytest.fixture
def log(tmp_path):
    return review_log.Log(tmp_path / "log.jsonl", "tester")


def test_undo_removes_latest_only(log):
    log.apply(SEG, "event", "I", "insert", 12)
    log.apply(SEG, "event", "R", "remove", 20)
    log.apply(SEG, "undo", "U")
    assert [e["label"] for e in log.state()[SEG["video"]]["events"]] == ["insert"]


def test_complete_locks_until_reopened(log):
    log.apply(SEG, "complete", "N")
    with pytest.raises(review_log.ReviewError):
        log.apply(SEG, "event", "I", "insert", 12)
    log.apply(SEG, "reopen", "O")
    log.apply(SEG, "event", "I", "insert", 12)
    assert log.state()[SEG["video"]]["status"] == "in_progress"


def test_rejects_frame_outside_segment(log):
    with pytest.raises(review_log.ReviewError):
        log.apply(SEG, "event", "I", "insert", 30)


def test_unfinished_segment_is_not_exported(log):
    log.apply(SEG, "event", "I", "insert", 15)
    assert build.exportable(log.state()) == []
    log.apply(SEG, "complete", "N")
    assert len(build.exportable(log.state())) == 1


def test_log_survives_restart(log):
    log.apply(SEG, "event", "I", "insert", 12)
    again = review_log.Log(log.path, "tester")
    assert len(again.state()[SEG["video"]]["events"]) == 1


def test_whole_case_replaces_windows(log):
    whole = {**SEG, "video": "c_000000_000100", "start": 0, "end": 100, "source_type": "whole_case"}
    log.apply(SEG, "complete", "N")
    log.apply(whole, "complete", "N")
    assert [s["video"] for s in build.exportable(log.state())] == [whole["video"]]


def make_cfg(tmp_path):
    conf = {"data_root": "data", "work_dir": "work", "output_dir": "out", "reviewer": "t", "fps": 15,
            "frame_height": 224, "review_height": 540, "label": "Cotton Patty", "pad_seconds": 5,
            "background_ratio": 1, "background_segment_seconds": 60, "seed": 1, "link_frames": "copy"}
    p = tmp_path / "config.json"
    p.write_text(json.dumps(conf))
    cfg = Config(p)
    src = cfg.frames_dir("c", "train")
    src.mkdir(parents=True)
    for i in range(40):
        Image.new("RGB", (398, 224), (i, 0, 0)).save(src / f"{i:06d}.jpg")
    case = cfg.work_dir / "cases" / "c.json"
    case.parent.mkdir(parents=True)
    case.write_text(json.dumps({"timeline": [{"file": "a.mp4", "offset": 0, "path": "a.mp4", "frames": 40}]}))
    return cfg


def test_build_exports_only_finished_and_is_repeatable(tmp_path):
    cfg = make_cfg(tmp_path)
    log = review_log.Log(cfg.log_path, "t")
    log.apply(SEG, "event", "I", "insert", 12)
    log.apply(SEG, "complete", "N")
    other = {**SEG, "video": "c_000030_000040", "start": 30, "end": 40}
    log.apply(other, "event", "R", "remove", 31)
    build.build(cfg)
    all_json = cfg.output_dir / "data" / "patty" / "all.json"
    first = all_json.read_bytes()
    videos = json.loads(first)
    assert [v["video"] for v in videos] == [SEG["video"]]
    assert videos[0]["events"] == [{"frame": 2, "label": "insert", "comment": ""}]
    assert videos[0]["num_frames"] == 20 and videos[0]["width"] == 398
    assert validate.validate(cfg) == []
    build.build(cfg)
    assert all_json.read_bytes() == first


def test_validate_catches_missing_frame(tmp_path):
    cfg = make_cfg(tmp_path)
    log = review_log.Log(cfg.log_path, "t")
    log.apply(SEG, "complete", "N")
    build.build(cfg)
    (cfg.output_dir / "frames" / SEG["video"] / "000005.jpg").unlink()
    assert any("num_frames" in p for p in validate.validate(cfg))


def test_continue_absorbs_unlabelled_and_stops_at_labelled(tmp_path):
    cfg = make_cfg(tmp_path)
    mk = lambda a, b: segments.make_segment("c", a, b, "sdsc_candidate")
    segments.save(cfg, [mk(0, 10), mk(12, 14), mk(14, 20), mk(25, 30)])
    entries = [{"video": "c_000000_000010"}, {"video": "c_000025_000030"}]
    new, gone = segments.continue_after(cfg, "c_000000_000010", 1, entries, total=40)  # 15 frames -> 25
    assert (new["start"], new["end"]) == (10, 25)
    assert gone == ["c_000012_000014", "c_000014_000020"]
    assert {s["video"] for s in segments.load(cfg)} == {"c_000000_000010", "c_000025_000030", new["video"]}
    with pytest.raises(ValueError):
        segments.continue_after(cfg, "c_000010_000025", 1, entries + [{"video": new["video"]}], total=40)


def test_span_is_kept_on_a_finished_segment_and_latest_wins(log):
    eid = log.apply(SEG, "event", "I", "insert", 15)["id"]
    log.apply(SEG, "complete", "N")
    log.edit_event(SEG, "span", eid, 12, 18)
    log.edit_event(SEG, "span", eid, 13, 20)
    s = log.state()[SEG["video"]]
    assert s["status"] == "complete"
    assert (s["events"][0]["first"], s["events"][0]["last"]) == (13, 20)
    assert s["events"][0]["frame"] == 15


def test_span_rejects_bad_ranges(log):
    eid = log.apply(SEG, "event", "I", "insert", 15)["id"]
    for first, last in ((18, 12), (9, 15), (15, 30), (None, 15), (16, 18), (12, 14)):
        with pytest.raises(review_log.ReviewError):
            log.edit_event(SEG, "span", eid, first, last)
    with pytest.raises(review_log.ReviewError):
        log.edit_event(SEG, "span", 999, 12, 18)


def test_drop_and_restore(log):
    eid = log.apply(SEG, "event", "I", "insert", 15)["id"]
    log.edit_event(SEG, "span", eid, 12, 18)
    log.edit_event(SEG, "drop", eid)
    assert log.state()[SEG["video"]]["events"] == []
    with pytest.raises(review_log.ReviewError):
        log.edit_event(SEG, "span", eid, 12, 18)
    log.edit_event(SEG, "restore", eid)
    assert log.state()[SEG["video"]]["events"][0]["last"] == 18


def test_undo_still_removes_the_event_behind_a_span(log):
    eid = log.apply(SEG, "event", "I", "insert", 15)["id"]
    log.edit_event(SEG, "span", eid, 12, 18)
    log.apply(SEG, "undo", "U")
    assert SEG["video"] not in log.state()


def test_build_exports_spans(tmp_path):
    cfg = make_cfg(tmp_path)
    log = review_log.Log(cfg.log_path, "t")
    eid = log.apply(SEG, "event", "I", "insert", 15)["id"]
    log.apply(SEG, "complete", "N")
    log.edit_event(SEG, "span", eid, 12, 18)
    videos = build.build(cfg)
    assert videos[0]["events"] == [{"frame": 5, "label": "insert", "comment": "", "first": 2, "last": 8}]
    assert validate.validate(cfg) == []


def test_logged_segments_replace_overlapping_queue_entries(log):
    extended = {**SEG, "video": "c_000005_000030", "start": 5}
    log.apply(extended, "complete", "N")
    queue = [segments.make_segment("c", 10, 30, "sdsc_candidate"), segments.make_segment("c", 50, 60, "sdsc_candidate")]
    merged = segments.with_log(queue, log.state())
    assert [s["video"] for s in merged] == ["c_000005_000030", "c_000050_000060"]


def test_continue_and_extend_ignore_whole_case_segments(tmp_path):
    cfg = make_cfg(tmp_path)
    mk = segments.make_segment
    segments.save(cfg, [mk("c", 0, 40, "whole_case"), mk("c", 10, 20, "sdsc_candidate")])
    new, gone = segments.continue_after(cfg, "c_000010_000020", 0.5, [], total=40)
    assert gone == [] and "c_000000_000040" in {s["video"] for s in segments.load(cfg)}
    assert segments.extend(cfg, new["video"], 0, [])["start"] == 20
    with pytest.raises(ValueError):
        segments.extend(cfg, "c_999999_999999", 1, [])


def test_event_saved_with_its_span(log):
    log.apply(SEG, "event", "I", "insert", 15, first=12, last=18)
    e = log.state()[SEG["video"]]["events"][0]
    assert (e["frame"], e["first"], e["last"]) == (15, 12, 18)
    with pytest.raises(review_log.ReviewError):
        log.apply(SEG, "event", "I", "insert", 15, first=12)
    with pytest.raises(review_log.ReviewError):
        log.apply(SEG, "event", "I", "insert", 15, first=20, last=12)
    for first, last in ((16, 18), (12, 14)):
        with pytest.raises(review_log.ReviewError):
            log.apply(SEG, "event", "I", "insert", 15, first=first, last=last)
    assert len(log.entries) == 2
    log.apply(SEG, "undo", "U")
    assert SEG["video"] not in log.state()


def test_only_known_actions_are_recorded(log):
    for action in ("not_event", "unclear"):
        with pytest.raises(review_log.ReviewError):
            log.apply(SEG, action, frame=15)


def _csvs(folder, prefix, videos):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{prefix}-Surgery-Breakdown.csv").write_text("x\n")
    rows = "".join(f"{v},1\n" for v in videos)
    (folder / f"{prefix}-Surgery-ToolBoundingBoxes.csv").write_text("Video File Name,Frame Number\n" + rows)


def test_cases_are_found_from_sdsc_files_in_any_number(tmp_path):
    from patty import workspace
    cfg = make_cfg(tmp_path)
    workspace.setup(cfg)
    assert (cfg.videos_dir / workspace.VIDEO_NOTE).exists() and (tmp_path / "shared_labels").is_dir()
    lines, bad = workspace.check(cfg)
    assert bad and any("No SDSC files" in l for l in lines)
    for i in range(1, 21):
        _csvs(cfg.sdsc_dir, f"Cotton_project_{i:02d}", [f"v{i}.mp4"])
        if i != 7:
            (cfg.videos_dir / f"v{i}.mp4").write_bytes(b"")
    (cfg.videos_dir / "extra.mp4").write_bytes(b"")
    st = workspace.status(cfg)
    assert len(st["cases"]) == 20 and st["ready"] == 19 and st["next"] == "extract"
    assert st["cases"][0]["case_id"] == "cotton_project_01"
    assert st["cases"][6]["problems"] == ["Missing video: v7.mp4"]
    assert st["unused_videos"] == ["videos/extra.mp4"]
    assert [c["case_id"] for c in cfg.ready_cases][-1] == "cotton_project_20"


def test_same_video_names_in_two_surgeries_use_the_nearest_folder(tmp_path):
    from patty import discover
    root = tmp_path / "data"
    for name in ("A", "B"):
        _csvs(root / name, name, ["clip.mp4"])
        (root / name / "clip.mp4").write_bytes(b"")
    (root / "C").mkdir()
    (root / "C" / "C-Surgery-ToolBoundingBoxes.csv").write_text("Video File Name\nclip.mp4\ndup.mp4\n")
    for sub in ("one", "two"):
        (root / "videos" / sub).mkdir(parents=True)
        (root / "videos" / sub / "dup.mp4").write_bytes(b"")
    found = {c["case_id"]: c for c in discover.scan(root)["cases"]}
    assert found["a"]["videos"][0]["path"] == str(root / "A" / "clip.mp4") and not found["a"]["problems"]
    assert found["b"]["videos"][0]["path"] == str(root / "B" / "clip.mp4")
    # C may not take a video from another surgery's folder, and dup.mp4 cannot be told apart.
    problems = found["c"]["problems"]
    assert "Missing video: clip.mp4" in problems and not any("Breakdown" in p for p in problems)
    assert found["c"]["breakdown_csv"] is None and found["a"]["breakdown_csv"]
    assert any(p.startswith("dup.mp4 exists in several folders") for p in problems)


def test_importing_replaces_the_labels_and_keeps_a_backup(tmp_path):
    from patty import workspace
    cfg = make_cfg(tmp_path)
    workspace.setup(cfg)
    mine = review_log.Log(cfg.log_path, "me")
    mine.apply(SEG, "complete", "N")
    old = cfg.log_path.read_bytes()
    theirs = review_log.Log(tmp_path / "shared_labels" / "review_log.jsonl", "Ann Lee")
    theirs.apply(SEG, "event", "I", "insert", 15, first=12, last=18)
    assert "Loaded 2 records by Ann Lee" in workspace.import_labels(cfg)
    assert cfg.log_path.read_bytes() == theirs.path.read_bytes()
    backups = list(cfg.log_path.parent.glob("review_log.backup-*.jsonl"))
    assert len(backups) == 1 and backups[0].read_bytes() == old
    info = workspace.last_import(cfg)
    assert info["source"] == str(theirs.path.resolve()) and info["people"] == ["Ann Lee"]
    assert "Nothing changed" in workspace.import_labels(cfg)
    later = review_log.Log(tmp_path / "other.jsonl", "x")
    later.apply({**SEG, "case_id": "zz"}, "complete", "N")
    assert "Labels for zz will appear" in workspace.import_labels(cfg, later.path)
    (tmp_path / "bad.jsonl").write_text("not json\n")
    with pytest.raises(ValueError):
        workspace.import_labels(cfg, tmp_path / "bad.jsonl")


def test_events_show_who_made_and_who_changed_them(tmp_path):
    path = tmp_path / "log.jsonl"
    review_log.Log(path, "Ann").apply(SEG, "event", "I", "insert", 15, first=12, last=18)
    bob = review_log.Log(path, "Bob")
    eid = bob.state()[SEG["video"]]["events"][0]["id"]
    assert bob.state()[SEG["video"]]["events"][0]["by"] == "Ann"
    bob.edit_event(SEG, "span", eid, first=13, last=17)
    event = bob.state()[SEG["video"]]["events"][0]
    assert (event["by"], event["edited_by"], event["first"]) == ("Ann", "Bob", 13)
    assert [e["reviewer"] for e in review_log.read(path)] == ["Ann", "Ann", "Bob"]


def test_export_copies_every_record_with_its_history(tmp_path):
    from patty import workspace
    cfg = make_cfg(tmp_path)
    with pytest.raises(ValueError):
        workspace.export_labels(cfg, tmp_path)
    review_log.Log(cfg.log_path, "Ann").apply(SEG, "event", "I", "insert", 15, first=12, last=18)
    review_log.Log(cfg.log_path, "Jo").apply(SEG, "complete", "N")
    out = tmp_path / "exports"
    out.mkdir()
    info = workspace.export_labels(cfg, out)
    exported = Path(info["path"])
    assert exported.parent == out.resolve() and exported.name.startswith("review_log_")
    assert exported.read_bytes() == cfg.log_path.read_bytes()
    assert info["records"] == 3 and info["people"] == ["Ann", "Jo"]
    assert workspace.last_export(cfg)["path"] == info["path"] and workspace.export_folder(cfg) == out.resolve()
    # Exporting again replaces the same file with the latest labels.
    review_log.Log(cfg.log_path, "Jo").apply(SEG, "reopen", "O")
    again = workspace.export_labels(cfg, out)
    assert again["path"] == info["path"] and again["records"] == 4 and len(list(out.iterdir())) == 1


def test_add_files_links_or_copies_into_the_data_folder(tmp_path, monkeypatch):
    from patty import picker, workspace
    cfg = make_cfg(tmp_path)
    workspace.setup(cfg)
    outside = tmp_path / "elsewhere"
    _csvs(outside, "Case_9", ["v9.mp4"])
    (outside / "v9.mp4").write_bytes(b"video")
    with pytest.raises(ValueError, match="ending in .mp4"):
        picker.check(cfg, "video", [outside / "Case_9-Surgery-Breakdown.csv"])
    for kind, name in (("video", "v9.mp4"), ("boxes", "Case_9-Surgery-ToolBoundingBoxes.csv")):
        for src, dest in picker.check(cfg, kind, [outside / name]):
            assert picker.place(src, dest) in ("linked", "copied")
    assert (cfg.videos_dir / "v9.mp4").read_bytes() == b"video"
    assert picker.check(cfg, "video", [outside / "v9.mp4"]) == []
    (outside / "other").mkdir()
    (outside / "other" / "v9.mp4").write_bytes(b"different")
    with pytest.raises(ValueError, match="already in"):
        picker.check(cfg, "video", [outside / "other" / "v9.mp4"])
    assert workspace.status(cfg)["ready"] == 1
    dest = tmp_path / "copy.mp4"
    seen = []

    def no_link(a, b):
        raise OSError("another disk")
    monkeypatch.setattr(picker.os, "link", no_link)
    assert picker.place(outside / "v9.mp4", dest, seen.append) == "copied"
    assert dest.read_bytes() == b"video" and seen[-1] == 1.0


def test_whole_surgery_folders_are_added_and_same_video_names_stay_apart(tmp_path):
    from patty import picker, workspace
    cfg = make_cfg(tmp_path)
    workspace.setup(cfg)
    box = tmp_path / "download"
    for i in (1, 2):  # two surgeries, as downloaded from Box: same video names, plus files the app does not need
        surgery = box / f"Patient {i} long description"
        _csvs(surgery, f"COTTON_{i}", ["Ch1_001_CH000_V.MP4", "Ch1_001_CH001_V.MP4"])
        for v in ("Ch1_001_CH000_V.MP4", "Ch1_001_CH001_V.MP4", "Ch1_001_CH002_V.MP4"):  # CH002: broken, not in CSV
            (surgery / v).write_bytes(f"video {i} {v}".encode())
        (surgery / "Ch1_001_CH000_V_thumb.JPG").write_bytes(b"jpg")
        (surgery / "TreatmentInfo.pdf").write_bytes(b"pdf")
    plan, cases = picker.check_folder(cfg, box / "Patient 1 long description")
    assert cases == ["cotton_1"] and len(plan) == 4  # CSV, Breakdown, 2 videos
    plan, cases = picker.check_folder(cfg, box)
    assert cases == ["cotton_1", "cotton_2"] and len(plan) == 8
    assert all(dest.parent == picker.surgeries_dir(cfg) / dest.parent.name for _, dest in plan)
    assert not any(src.suffix.lower() in (".jpg", ".pdf") or "CH002" in src.name for src, _ in plan)
    for src, dest in plan:
        picker.place(src, dest)
    st = workspace.status(cfg)
    assert st["ready"] == 2 and not st["unused_videos"]
    for i in (1, 2):
        video = cfg.case(f"cotton_{i}")["videos"][0]["path"]
        assert Path(video).read_bytes().startswith(f"video {i}".encode())
    assert picker.check_folder(cfg, box)[0] == []  # adding again changes nothing
    one = tmp_path / "one"  # one surgery, CSV and videos in subfolders of their own
    _csvs(one / "sdsc", "COTTON_3", ["v3.mp4"])
    (one / "video").mkdir()
    (one / "video" / "v3.mp4").write_bytes(b"v3")
    assert [src.name for src, _ in picker.check_folder(cfg, one)[0]][-1] == "v3.mp4"
    with pytest.raises(ValueError, match="no SDSC file"):
        picker.check_folder(cfg, one / "video")


def test_the_add_surgery_folder_button_works_through_the_server(tmp_path, monkeypatch):
    import threading
    import time
    import urllib.request
    from patty import picker, server, workspace
    cfg = make_cfg(tmp_path)
    workspace.setup(cfg)
    surgery = tmp_path / "download" / "COTTON_5 folder"
    _csvs(surgery, "COTTON_5", ["v5.mp4"])
    (surgery / "v5.mp4").write_bytes(b"v5")
    monkeypatch.setattr(picker, "choose_folder", lambda title: surgery)
    app = server.App(cfg)
    httpd = server.Server(("127.0.0.1", 0), server.make_handler(app))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}"
        req = urllib.request.Request(url + "/api/add_folder", data=b"{}", headers={"Content-Type": "application/json"})
        json.loads(urllib.request.urlopen(req).read())
        for _ in range(50):
            state = json.loads(urllib.request.urlopen(url + "/api/add").read())
            if not state["running"]:
                break
            time.sleep(0.1)
        assert state["message"] == "Added 1 surgery (cotton_5)." and not state["error"]
        assert workspace.status(cfg)["ready"] == 1
    finally:
        httpd.shutdown()


def test_a_saved_event_can_get_a_note_later(log):
    log.apply(SEG, "event", "I", "insert", 15, first=12, last=18, note="first")
    eid = log.state()[SEG["video"]]["events"][0]["id"]
    log.edit_event(SEG, "note", eid, note="  patty   half hidden ")
    assert log.state()[SEG["video"]]["events"][0]["note"] == "patty half hidden"
    log.edit_event(SEG, "note", eid, note="")
    assert log.state()[SEG["video"]]["events"][0]["note"] == ""
    with pytest.raises(review_log.ReviewError):
        log.edit_event(SEG, "note", eid, note="x" * 501)


def test_deleting_a_surgery_moves_its_files_out_and_keeps_labels(tmp_path):
    from patty import workspace
    cfg = make_cfg(tmp_path)
    workspace.setup(cfg)
    for i in (1, 2):
        _csvs(cfg.sdsc_dir / f"s{i}", f"Case_{i}", [f"v{i}.mp4"])
        (cfg.sdsc_dir / f"s{i}" / f"v{i}.mp4").write_bytes(b"x")
    (cfg.frames_dir("case_1", "review")).mkdir(parents=True)
    cfg.segments_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.segments_path.write_text(json.dumps([{"case_id": "case_1"}, {"case_id": "case_2"}]))
    cfg.log_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.log_path.write_text("kept\n")
    dest = workspace.remove_case(cfg, "case_1")
    assert sorted(p.name for p in dest.rglob("*") if p.is_file()) == [
        "Case_1-Surgery-Breakdown.csv", "Case_1-Surgery-ToolBoundingBoxes.csv", "v1.mp4"]
    assert not dest.is_relative_to(cfg.data_root)
    assert [c["case_id"] for c in cfg.cases] == ["case_2"]
    assert not cfg.frames_dir("case_1", "review").exists()
    assert json.loads(cfg.segments_path.read_text()) == [{"case_id": "case_2"}]
    assert cfg.log_path.read_text() == "kept\n"


def test_exclude_cuts_a_messy_part_out_of_training(tmp_path):
    from patty.build import split_excluded
    log = review_log.Log(tmp_path / "log.jsonl", "me")
    seg = {"video": "c_000000_000300", "case_id": "c", "start": 0, "end": 300, "source_type": "sdsc_candidate", "phase": ""}
    with pytest.raises(review_log.ReviewError):
        log.apply(seg, "event", "M", "exclude", 100)          # needs first and last
    log.apply(seg, "event", "I", "insert", 50, first=45, last=55)
    log.apply(seg, "event", "R", "remove", 125, first=120, last=130)   # inside the excluded part
    log.apply(seg, "event", "M", "exclude", 999, first=100, last=199)  # frame becomes the first frame
    s = log.state()[seg["video"]]
    ex = [e for e in s["events"] if e["label"] == "exclude"][0]
    assert ex["frame"] == 100
    # The span of an exclude record can move freely: it has no key frame.
    log.edit_event(seg, "span", ex["id"], first=110, last=209)
    s = log.state()[seg["video"]]
    assert [e["frame"] for e in s["events"] if e["label"] == "exclude"] == [110]
    pieces, cut = split_excluded(s, 15)
    assert [(p["video"], p["start"], p["end"]) for p in pieces] == [
        ("c_000000_000300_part1", 0, 110), ("c_000000_000300_part2", 210, 300)]
    assert [e["label"] for e in pieces[0]["events"]] == ["insert"] and pieces[1]["events"] == []
    assert cut == [("c_000000_000300", "c", 110, 210)]
    # A segment without exclusions is unchanged; short leftovers are dropped.
    plain = {**s, "events": [e for e in s["events"] if e["label"] != "exclude"]}
    assert split_excluded(plain, 15)[0][0]["video"] == "c_000000_000300"
    whole = {**s, "events": [{**ex, "first": 5, "last": 290}]}
    assert split_excluded(whole, 15)[0] == []


def test_reviewer_resolves_overlaps_before_final_export(tmp_path):
    from patty import review, workspace
    from patty.server import App
    cfg = make_cfg(tmp_path)
    workspace.setup(cfg)
    raw = json.loads(cfg.path.read_text()); raw["reviewer"] = "Rev"; cfg.path.write_text(json.dumps(raw))
    cfg = Config(cfg.path)
    seg = {"video": "c_000000_000300", "case_id": "c", "start": 0, "end": 300, "source_type": "sdsc_candidate", "phase": ""}
    files = []
    for name, spans in (("Ann", [(40, 50, "insert"), (200, 210, "remove")]), ("Bo", [(45, 55, "insert"), (100, 120, "exclude")])):
        log = review_log.Log(tmp_path / f"{name}.jsonl", name)
        for a, b, label in spans:
            log.apply(seg, "event", "K", label, a, first=a, last=b)
        log.apply(seg, "complete", "N")
        files.append(tmp_path / f"{name}.jsonl")
    app = App(cfg)
    assert "Ann, Bo" in app.import_files(files)
    app.by_id[seg["video"]] = seg       # no frames or SDSC boxes in this test
    app.boxes["c"] = {}
    v = app.view(seg["video"])
    # Ann's and Bo's inserts overlap: one group. Ann's remove and Bo's exclude stand alone but need a decision.
    assert [g["people"] for g in v["groups"]] == [["Ann", "Bo"], ["Bo"], ["Ann"]] and v["unresolved"] == 3
    with pytest.raises(ValueError, match="3 overlapping or undecided"):
        review.export_final(cfg, tmp_path, "Rev", app.log.entries, app.others)
    app.decide(seg["video"], "Bo#1", "keep")            # Bo's insert; Ann's insert is rejected with it
    app.decide(seg["video"], "Bo#3", "keep")
    app.decide(seg["video"], "Ann#3", "reject")
    # The reviewer adds a missed event; their own events are always kept.
    app.log.apply(seg, "event", "I", "insert", 250, first=248, last=252)
    assert app.view(seg["video"])["unresolved"] == 0
    info = review.export_final(cfg, tmp_path, "Rev", app.log.entries, app.others)
    doc = json.loads(Path(info["path"]).read_text())
    events = doc["segments"][0]["events"]
    assert [(e["by"], e["label"], e["first"]) for e in events] == [("Bo", "insert", 45), ("Bo", "exclude", 100), ("Rev", "insert", 248)]
    assert doc["segments"][0]["finished_by"] == ["Ann", "Bo"] and info["few"] == 0
    assert set(doc["history"]["labelers"]) == {"Ann", "Bo"}
    assert any(e["action"] == "decide" for e in doc["history"]["reviewer"])
    # Keeping a second event of a group makes it a problem again.
    app.decide(seg["video"], "Ann#1", "clear")
    app.log.decide(seg, [("Ann#1", "keep")])
    assert app.view(seg["video"])["groups"][0]["problem"].startswith("2 kept")
    # A second file of the same person replaces the first.
    app.import_files([files[0]])
    assert sorted(app.others) == ["Ann", "Bo"]
