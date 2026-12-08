# Guide for AI Coding Agents

This file tells an AI coding agent how to help a user (a surgeon, professor, or student) install, configure, run, and use Patty Annotator. Read all of it before acting.

## 1. What the tool does

Surgeons place small white cotton patties into the surgical field (**insert**) and take them out (**remove**). This tool lets a person label those two actions in surgery videos, frame by frame, using the keyboard in a web browser. The labels are then converted into a dataset in the E2E-Spot format.

Each event has a label (`insert` or `remove`), a **key frame** (the moment of the action), and a **span**: its first and last frame, both included.

- **Labeling page** (`/`): watch each video segment. For every event, mark the key frame, the first frame, and the last frame, then save. Finish the segment when it has been watched to the end.
- **Review page** (`/refine`): go through all saved events one by one to check or adjust their spans, delete wrong events, or add missed ones.

Segments come from SDSC tool detections. Every frame where SDSC detected the tool label (default `Cotton Patty`) is padded by `pad_seconds` (default 5 s) on each side, and overlapping windows are merged into one segment.

## 2. Rules for the agent

1. **The user labels by eye.** Do not create, change, or delete labels on the user's behalf unless they ask for a specific change. Every `POST` request to the server writes a label record. Use only `GET` requests to inspect state.
2. **Never edit or delete lines in `review_log.jsonl`.** It is the only source of labels and is append-only. All other outputs are regenerated from it. If the user wants a change, they make it in the web pages, and the page appends a new record.
3. **Never publish data.** Videos, frames, SDSC CSVs, `review_log.jsonl`, and everything under `data/`, `work/`, and `output/` must not be committed, uploaded, or shared outside the research team. The `.gitignore` already excludes them, so do not force-add them. Screenshots of the pages show surgical video: delete them after use.
4. **Keep the server local.** It refuses any request whose `Host` header is not `127.0.0.1` or `localhost`. Do not change this.
5. **Do not stop a server the user started** unless they ask. To check something yourself, start a second server on another port (`--port 8770`).
6. Commands that change the review queue (`segments`, `whole-case`, `extend`, `continue`) should be run only when the user asks for them.

## 3. Key concepts

- **Case**: one surgery. It is identified by a `case_id` (for example `cotton_project_01`) and stored in a folder `data/<dir>/`. Both names are set in `config.json`.
- **Case frame**: a frame number for the whole surgery. It equals the SDSC column `Procedure Level Frame Number`. The default rate is 15 fps, so case frame `n` is at `n / 15` seconds into the surgery. A case can have several video files. The program places each file on the case timeline using the SDSC offsets (`Procedure Level Frame Number - Frame Number`).
- **Segment**: a range of case frames, named `<case_id>_<start>_<end>`, with six-digit zero-padded numbers. `end` is exclusive. Example: `cotton_project_01_001240_001423`. The pages show both the case frame and the **segment frame** (case frame minus segment start).
- **Segment status**: `pending` (To do), `in_progress`, or `complete` (Finished). Only `complete` segments are exported.
- **Source types**: `sdsc_candidate` (from detections), `random_background` (random detection-free windows; off by default because `background_ratio` is 0), and `whole_case` (one segment covering the entire surgery).

Because segment names and labels use only `case_id` and case frames, labels made on one computer line up with the same videos on another computer. This requires the same `case_id`s, the same video files, and the same SDSC CSVs.

## 4. Requirements

- Python 3.9 or newer (tested on 3.9 and 3.12)
- `ffmpeg` and `ffprobe` on `PATH`. Check with `ffmpeg -version`. On macOS, install with `brew install ffmpeg`.
- Python packages in `requirements.txt`: `numpy`, `opencv-python`, `Pillow`, `pytest`
- A recent desktop browser (Chrome, Edge, Firefox, or Safari)
- Disk space: frames are extracted at two sizes. For two cases of about 2.5 to 3 hours each, this used about 13 GB (`work/frames_review` 9.8 GB, `work/frames_train` 3.1 GB).

## 5. Install

```
git clone https://github.com/tina14722/patty-annotator.git
cd patty-annotator
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python3 -m pytest tests            # all tests should pass
```

A ZIP downloaded from GitHub unzips to `patty-annotator-main`, so use that folder name instead. All commands below are run from the repository root with the virtual environment active. In a new terminal, run `source .venv/bin/activate` again.

The short path for a new user is:

```
python3 run.py setup     # create config.json and the folders, print their full paths
# set "reviewer" in config.json, copy videos and SDSC CSVs into the printed folders
python3 run.py check     # every line should say OK; it prints the next command
python3 run.py extract
python3 run.py segments
python3 run.py review
```

`README.md` contains the same steps written for people who do not use an AI assistant. Keep both files consistent.

## 6. Configure

`python3 run.py setup` copies `config.example.json` to `config.json` if it does not exist yet. Then edit `config.json`, which is git-ignored. Run `setup` again after changing `cases`, so that the new folders are created. It never overwrites files.

| Key | Meaning |
|---|---|
| `data_root` | Folder that holds one subfolder per case. Relative paths are resolved from the folder of `config.json`. Default `data`. |
| `work_dir` | Extracted frames and the review queue. Default `work`. |
| `output_dir` | Label log, progress, and the built dataset. Default `output`. |
| `reviewer` | The annotator's name. It is stored in every label record. **Each person sets their own.** |
| `fps` | Frame rate for extraction and for case frame numbers. Default 15. |
| `frame_height` | Height of dataset frames. Default 224. |
| `review_height` | Height of frames shown in the browser. Default 540. |
| `label` | SDSC `Tool Label` that defines candidate segments. Default `Cotton Patty`. |
| `pad_seconds` | Padding around each detection. Default 5. |
| `background_ratio`, `background_segment_seconds`, `seed` | Random background segments. Ratio 0 disables them. |
| `link_frames` | `hardlink` (dataset frames are hard links to `work/frames_train`, which needs the same disk) or any other value to copy them. |
| `cases` | List of `{"case_id": ..., "dir": ...}`. `dir` is the folder name under `data_root`. |

To reproduce the same segments as another annotator, keep `fps`, `label`, `pad_seconds`, `background_ratio`, `background_segment_seconds`, `seed`, and the `cases` list identical to theirs. Only `reviewer` and the folder paths should differ.

## 7. Put the data in place

`python3 run.py setup` creates these folders, each with a `PUT_..._HERE.txt` note, plus a `shared_labels/` folder next to `config.json`. It prints the absolute path of every folder. For every case in `cases`:

```
data/
  <dir>/
    video/   all .mp4 files of the case (extension .mp4 or .MP4)
    sdsc/    exactly one *ToolBoundingBoxes.csv and one *Breakdown.csv
```

`python3 run.py check` reports, for each case, `OK`, `MISSING`, or `PROBLEM` for the videos, both SDSC CSVs, and the match between video file names and the CSV. It also reports whether `ffmpeg` and `ffprobe` are installed. It exits with code 1 if there is a problem. When everything is in place, it prints the next command (`extract`, `segments`, or `review`, depending on what has been done). If `shared_labels/` holds a `.jsonl` file that has not been imported, it says so.

Requirements checked by the program:

- Every `.mp4` in `video/` must appear in the `Video File Name` column of the bounding-box CSV, and every file named there must exist in `video/`. The file names must match exactly.
- Columns that are used. Bounding boxes: `Video File Name`, `Frame Number`, `Procedure Level Frame Number`, `Tool Label`, `X-center`, `Y-center`, `Width`, `Height`, `Confidence`. Breakdown: `Segment Type`, `Name`, `Procedure Level Frame Range`. Other columns and other CSV files (such as `*ToolDetection.csv`) are ignored.

## 8. Run

```
python3 run.py extract                 # all cases; or --case <case_id>
python3 run.py segments                # build work/segments.json
python3 run.py review                  # http://127.0.0.1:8765 ; --port N to change
```

- `extract` decodes every video at `fps` and writes `work/frames_review/<case_id>/<case frame>.jpg` and `work/frames_train/<case_id>/<case frame>.jpg`. It prints each file's offset and a summary with `gap_count`, which should be 0. It takes a long time for full surgeries. Files already extracted are skipped (markers in `work/extract_done/`).
- `segments` rewrites the review queue and prints the number of segments and minutes per case. Existing labels are not affected, because they live in the log.
- `review` starts the local server. It prints the two URLs. Stop it with `Ctrl+C`. Every action is saved to disk immediately.
- The server reads the queue when it starts. After `segments`, `whole-case`, `extend`, or `continue`, restart it.

## 9. Page `/`: labeling

Layout: the segment list with progress and a filter is on the left. The video, timeline, and status message are in the middle. The records of the current segment and the key list are on the right, under a **Review events →** link to `/refine`. The `/refine` page links back with **← Back to labeling**.

Workflow:

1. Press `Space` to play. Pause when an insert or remove happens.
2. Press `I` (insert) or `R` (remove) at the moment of the action. This frame is the key frame. The status line shows "About to record" with the key frame, first frame, and last frame.
3. Move to the first frame of the action (`←` / `→`, or play) and press `S`. Move to the last frame and press `E`. `S` and `E` only work after `I` or `R`. The key frame must stay between the first and the last frame: `S` is refused after the key frame, `E` is refused before it, and pressing `I` or `R` again (which moves the key frame to the current frame) is refused outside the marked range. Pressing `S` or `E` again replaces the mark.
4. Press `Enter` to save. **An event cannot be saved without both `S` and `E`.** A second `Enter` is required when the span is longer than 10 s or shorter than 3 frames, or it overlaps another event in the segment.
5. When the whole segment has been watched, press `N` twice. The next unfinished segment opens. **Segments without any event must also be finished with `N`**, or they will not enter the dataset.

| Key | Action |
|---|---|
| `Space` | Play / pause |
| `←` `→` | One frame back / forward. With `Shift`: one second |
| `[` `]` | Slower / faster (0.25× to 10×) |
| `1` to `9` | Set speed. The defaults are 1× to 9×. They can be changed in the right panel and are stored in the browser. |
| `B` | Back to the start of the segment |
| `D` | Show / hide SDSC boxes (yellow, with confidence) |
| `I` / `R` | Start an insert / remove. The current frame is the key frame. |
| `S` / `E` | Current frame is the first / last frame of the pending event |
| `C` | Add a note to the pending event |
| `Enter` | Save the pending event (requires `S` and `E`) |
| `Esc` | Cancel the pending event |
| `U` | Undo the last record in this segment (an event is undone together with its span) |
| `N` | Finish the segment (press twice) |
| `O` | Reopen a finished segment. Finished segments cannot be changed until reopened. |

Filters: All segments, Not finished, Finished, and No events (finished segments with zero events, useful to look for missed labels).

Timeline colors: small dark-yellow ticks are SDSC detections. Green / red bars are insert / remove key frames, and translucent blocks are their first-to-last spans. The event being marked is drawn with a dashed key frame. The white line is the current frame.

The last opened segment and frame are restored on the next visit (`output/metadata/review_progress.json`).

## 10. Page `/refine`: review events

Use this page to check events after labeling, and to mark spans for events that have none (for example, events from older logs). Each event is shown as a clip from 75 frames (5 s) before to 75 frames after its key frame. The white diamond on the timeline is the key frame. When the current frame is inside the marked span, the video gets a border in the event's color.

| Key | Action |
|---|---|
| `S` / `E` | Current frame is the first / last frame |
| `Enter` | Save and go to the next unmarked event |
| `Esc` | Discard unsaved marks |
| `P` | Loop only the marked span |
| `Space` | Play / pause the clip |
| `←` `→` | One frame. With `Shift`: one second |
| `A` / `D` | Jump to the first / last frame |
| `K` | Jump to the key frame |
| `B` | Back to the start of the clip |
| `W` | Show 5 more seconds on each side |
| `[` `]`, `1` to `9` | Speed (0.1× to 3×, starts at 0.5×) |
| `↑` / `↓` | Previous / next event |
| `I` / `R` twice | Add a new insert / remove at the current frame |
| `X` twice | Delete this event (it can be restored) |
| `Z` | Restore a deleted event |

The key frame must be inside the span: `S` is refused after the key frame, `E` is refused before it, and a span that does not contain the key frame cannot be saved. Saving asks for a second `Enter` when the span is longer than 10 s or shorter than 3 frames, or it overlaps another marked event in the same segment. There is no "change label" action. To fix a wrong label, delete the event with `X` `X`, add the correct one with `I` `I` or `R` `R`, then mark its span.

## 11. Sharing labels between annotators

The labels are a single file: `<output_dir>/metadata/review_log.jsonl` (by default `output/metadata/review_log.jsonl`). Videos are never shared through this repository.

**To send labels**, send these through a private channel (for example email within the team), not through GitHub:

1. `output/metadata/review_log.jsonl`
2. The `sdsc/` CSVs of each case, if the receiver does not already have them
3. `config.json`, or at least its `cases` list and the settings listed at the end of section 6

**To load received labels:**

1. Install and configure as in sections 5 and 6, using the sender's `cases` and settings. Set `reviewer` to your own name.
2. Put your own copy of the videos in `data/<dir>/video/` and the received CSVs in `data/<dir>/sdsc/`.
3. Put the received `review_log.jsonl` in `shared_labels/` and run `python3 run.py import-labels`. Alternatively, use `--file <path>` to import a file from somewhere else. The command checks that the file is a valid log whose cases are all in `config.json`. Then it copies the file to `output/metadata/review_log.jsonl`. An existing, different log is first moved to `output/metadata/review_log.backup-<date>-<time>.jsonl`. Importing the same file twice changes nothing.
4. Run `python3 run.py check`, then `extract`, `segments`, and `review` as it suggests.

The server merges the log into the queue. Segments that exist in the log (including ones the sender extended) are shown with their labels. Unlabelled queue segments that overlap them are hidden, so the receiver sees the same segment list as the sender.

New labels are appended to the same file under the receiver's `reviewer` name. Merging two separately edited logs into one is not supported. To label independently, start with no `review_log.jsonl`.

## 12. Build the dataset

```
python3 run.py build             # exits with code 1 if validation fails
python3 run.py spotcheck --n 20  # needs build first
```

`build` reads the log and writes:

- `output/data/patty/all.json`: one entry per finished segment. Fields are `video`, `num_frames`, `num_events`, `events`, `fps`, `width`, `height`. Each event has `frame`, `label`, `comment`, and, when its span is marked, `first` and `last`. Frame numbers inside events are segment frames.
- `output/data/patty/class.txt`: `insert` and `remove`
- `output/frames/<segment>/000000.jpg ...`: frames at `frame_height`
- `output/metadata/manifest.csv`, `events.csv`, `dataset_report.json`, `dataset_report.md`. The CSVs contain original video file names. Keep them private.

If a case has a finished `whole_case` segment, it replaces that case's other segments in the export. `build` then checks the output and prints any problems. `spotcheck` compares random dataset frames with frames decoded directly from the source video. A correlation of at least 0.95 counts as a pass.

`--output <folder>` (before the command, as in `python3 run.py --output demo_out build`) writes to another output folder. `--config <file>` uses another config.

## 13. Other commands

| Command | Effect |
|---|---|
| `python3 run.py whole-case --case <case_id>` | Add one segment covering the whole case |
| `python3 run.py extend --video <segment> --left <seconds>` | Move the start of an **unlabelled** segment earlier |
| `python3 run.py continue --video <segment> --right <seconds>` | Add a new segment right after `<segment>`. Unlabelled segments it overlaps are absorbed. It stops at a labelled one. |
| `python3 run.py align-check --case <case_id> [--n 6]` | Draw SDSC boxes on frames decoded at 15 and 14.985 fps to `work/align/<case_id>.jpg`, to check that boxes line up with the video |

## 14. HTTP API (read-only use for agents)

| Method | Path | Returns |
|---|---|---|
| GET | `/api/state` | All segments with status and event counts, last position, `fps`, `reviewer` |
| GET | `/api/segment?video=<segment>` | One segment: status, `events`, SDSC `boxes` |
| GET | `/api/events` | All events (deleted ones have `"dropped": true`) |
| GET | `/frame/<case_id>/<case frame>.jpg` | One review frame |
| POST | `/api/progress`, `/api/action`, `/api/edit_event` | Used by the pages. They write to the user's files. Do not call them. |

To read labels without a server:

```python
import sys
from pathlib import Path
sys.path.insert(0, ".")
from patty.review_log import read, replay
state = replay(read(Path("output/metadata/review_log.jsonl")))
# state[segment] = {"status", "events": [{"id", "frame", "label", "note", "first"?, "last"?}],
#                   "dropped", "case_id", "start", "end", ...}
```

## 15. Log format

One JSON object per line. Common fields: `id` (increasing), `ts`, `reviewer`, `video`, `case_id`, `start`, `end`, `source_type`, `phase`, `action`. `action` is one of:

- `event` (`frame`, `label`, `key`, `note`)
- `complete`, `reopen`, and `undo` (`target`: the id that was undone)
- `span` (`target`, `first`, `last`; the latest span of an event wins), `drop`, and `restore` (`target`)

## 16. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `Config file not found` | Run `python3 run.py setup` |
| `check` shows `MISSING` or `PROBLEM` | Follow the message: it names the folder or file to fix |
| `No review queue yet` | Run `extract`, then `segments` |
| `expected one *ToolBoundingBoxes.csv ...` | The case's `sdsc/` folder is missing a CSV or has more than one |
| `SDSC names files not on disk` / `no SDSC boxes for ...` | The video file names in `video/` differ from the CSV's `Video File Name` |
| `FileNotFoundError: 'ffprobe'` or `'ffmpeg'` | Install ffmpeg and make sure it is on `PATH` |
| Black or frozen video | Frames are still loading, or `work/frames_review/<case_id>/` is incomplete. Rerun `extract`. |
| 403 `Local access only` | Open `http://127.0.0.1:<port>` or `http://localhost:<port>`, not another host name |
| "This segment is finished. Press O ..." | Reopen with `O` before changing it |
| Keys do nothing | Focus is in a text or number box. Click the video or press `Esc`. |
| `build` reports `num_frames` mismatches | Frames are missing in `work/frames_train`. Rerun `extract`. |
| `OSError` about links during `build` | `output/` and `work/` are on different disks. Set `link_frames` to `copy`. |
