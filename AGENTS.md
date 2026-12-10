# Guide for AI Coding Agents

This file tells an AI coding agent how to help a user (a surgeon, professor, or student) install, configure, run, and use Patty Annotator. Read all of it before acting.

Most users should use the **desktop app** (section 4). It needs no Python, no ffmpeg, and no terminal. Running from source and the command line (sections 5 to 8) are for developers and for building the dataset.

## 1. What the tool does

Surgeons place small white cotton patties into the surgical field (**insert**) and take them out (**remove**). This tool lets a person label those two actions in surgery videos, frame by frame, using the keyboard in a web browser. The labels are then converted into a dataset in the E2E-Spot format.

Each event has a label (`insert` or `remove`), a **key frame** (the moment of the action), and a **span**: its first and last frame, both included.

- **Home page** (`/`): the setup steps as buttons: name, data folders, importing labels, preparing videos, and links to the other pages.
- **Labeling page** (`/label`): watch each video segment. For every event, mark the key frame, the first frame, and the last frame, then save. Finish the segment when it has been watched to the end.
- **Review page** (`/refine`): go through all saved events one by one to check or adjust their spans, delete wrong events, or add missed ones.

Segments come from SDSC tool detections. Every frame where SDSC detected the tool label (default `Cotton Patty`) is padded by `pad_seconds` (default 5 s) on each side, and overlapping windows are merged into one segment.

## 2. Rules for the agent

1. **The user labels by eye.** Do not create, change, or delete labels on the user's behalf unless they ask for a specific change. Every `POST` request to the server writes a label record. Use only `GET` requests to inspect state.
2. **Never edit or delete lines in `review_log.jsonl`.** It is the only source of labels and is append-only. All other outputs are regenerated from it. If the user wants a change, they make it in the web pages, and the page appends a new record.
3. **Never publish data.** Videos, frames, SDSC CSVs, `review_log.jsonl`, and everything under `data/`, `work/`, and `output/` must not be committed, uploaded, or shared outside the research team. The `.gitignore` already excludes them, so do not force-add them. Screenshots of the pages show surgical video: delete them after use.
4. **Keep the server local.** It refuses any request whose `Host` header is not `127.0.0.1` or `localhost`. Do not change this.
5. **Do not stop a server the user started** unless they ask. Do not click **Quit** or **Prepare videos** on their home page. To check something yourself, run a separate copy with its own work folder (`python3 app_main.py --workspace <temporary folder> --no-browser`) or a separate CLI server on another port (`--port 8770`).
6. Commands that change the review queue (`segments`, `whole-case`, `extend`, `continue`) should be run only when the user asks for them.
7. Clicking an **Open … folder** button, or calling `POST /api/open`, opens a Finder or Explorer window on the user's screen.

## 3. Key concepts

- **Case**: one surgery. Cases are not configured: every SDSC export found under the data folder is one case (section 7). The `case_id` is the start of the SDSC file name, before the first `-`, in lower case: `Cotton_project_01-Procedure-ToolBoundingBoxes.csv` gives `cotton_project_01`. There can be any number of cases.
- **Case frame**: a frame number for the whole surgery. It equals the SDSC column `Procedure Level Frame Number`. The default rate is 15 fps, so case frame `n` is at `n / 15` seconds into the surgery. A case can have several video files. The program places each file on the case timeline using the SDSC offsets (`Procedure Level Frame Number - Frame Number`).
- **Segment**: a range of case frames, named `<case_id>_<start>_<end>`, with six-digit zero-padded numbers. `end` is exclusive. Example: `cotton_project_01_001240_001423`. The pages show both the case frame and the **segment frame** (case frame minus segment start).
- **Segment status**: `pending` (To do), `in_progress`, or `complete` (Finished). Only `complete` segments are exported.
- **Source types**: `sdsc_candidate` (from detections), `random_background` (random detection-free windows; off by default because `background_ratio` is 0), and `whole_case` (one segment covering the entire surgery).

Because segment names and labels use only `case_id` and case frames, labels made on one computer line up with the same videos on another computer. This requires the same video files and the same SDSC CSVs (which give the same `case_id`s).

## 4. The desktop app (recommended for users)

Downloads: https://github.com/tina14722/patty-annotator/releases/latest

| Computer | File |
|---|---|
| Mac with Apple Silicon (M1 or later) | `PattyAnnotator-Mac-AppleSilicon.zip` |
| Mac with Intel | `PattyAnnotator-Mac-Intel.zip` |
| Windows 10 / 11 | `PattyAnnotator-Windows.zip` (contains `Patty Annotator.exe`) |

Each build contains Python, all packages, and ffmpeg. The apps are not signed:

- **macOS 15 and later**: the first launch is blocked. Click **Done**, then go to **System Settings → Privacy & Security**, click **Open Anyway**, and confirm. On macOS 14 and older, right-click the app and choose **Open**.
- **Windows**: SmartScreen shows "Windows protected your PC". Click **More info**, then **Run anyway**.

What the app does when launched:

1. It uses the work folder `~/Patty Annotator` (macOS: `/Users/<name>/Patty Annotator`; Windows: `C:\Users\<name>\Patty Annotator`). This location is outside synced Documents folders on purpose. It creates `config.json` from `config.example.json` if missing, and creates `data/videos/`, `data/sdsc/`, and `shared_labels/`, each with a `PUT_..._HERE.txt` note.
2. It starts the server on the first free port from 8765 to 8785 and opens `http://127.0.0.1:<port>/` in the default browser. If the app is already running for the same work folder, it only opens the browser again.
3. It has no window. The browser page is the interface. **Quit Patty Annotator** at the bottom of the home page stops it. In a packaged build, output goes to `app.log` in the work folder.
4. On macOS the packaged app runs a Cocoa event loop (`patty/macapp.py`, PyObjC). It has a Dock icon and an app menu. macOS does not start a second copy of a running app; it sends a reopen event instead, so opening the app again or clicking the Dock icon opens the page again. Dock → Quit, `⌘Q`, and the page's Quit button all stop the server and exit. Running from source (`app_main.py`) does not use this loop.

The home page (`/`) has these steps. Each step's border turns green when it is done:

1. **Your name**: saved to `reviewer` in `config.json` (`POST /api/reviewer`). Labeling is disabled until it is set to something other than `your-name`.
2. **Videos and SDSC files**: **Open videos folder** / **Open SDSC folder** open `data/videos/` and `data/sdsc/` in Finder / Explorer. The page lists every case found, how many of its videos were found, and what is missing. **Show** reveals a case's SDSC folder. Videos that no SDSC file names are listed as not used. **Check again** rescans. The page also rescans when the browser window regains focus. Incomplete cases do not block the others.
3. **Labels from a colleague**: **Open shared labels folder** and **Import** (enabled when `shared_labels/` holds a `.jsonl` file that differs from the current log). It does the same as `run.py import-labels` (section 11).
4. **Prepare the videos**: runs `extract` for every case and then `segments`, in the background, with a progress bar (case, file, percent). It is disabled while step 2 has problems. Running it again skips files that are already extracted.
5. **Label**: **Start labeling →** (`/label`) and **Review events** (`/refine`). Both are enabled once the videos are prepared and the name is set. It shows how many segments are finished.

The home page also has **Show my label file**, which reveals `output/metadata/review_log.jsonl` in Finder / Explorer for emailing. **Open** next to the work folder path opens the work folder.

To add cases, put their videos and SDSC files in the folders and click **Prepare videos** again. Only new cases are prepared.

## 5. Running from source

Requirements: Python 3.9 or newer (tested on 3.9 and 3.12) and the packages in `requirements.txt` (`imageio-ffmpeg`, `numpy`, `opencv-python-headless`, `Pillow`, `pytest`). `imageio-ffmpeg` provides an ffmpeg binary, so no separate ffmpeg install is needed. If it is unavailable, an `ffmpeg` on `PATH` is used.

```
git clone https://github.com/tina14722/patty-annotator.git
cd patty-annotator
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python3 -m pytest tests            # all tests should pass
```

Then either:

- `python3 app_main.py`: the same behavior as the desktop app. Options: `--workspace <folder>` (default `~/Patty Annotator`, or the `PATTY_WORKSPACE` environment variable), `--no-browser`, and `--smoke-test` (start, request every page, and exit; used to check builds).
- The command line, `run.py`. It uses `config.json` in the repository folder, or `--config <file>`. The steps are:

```
python3 run.py setup     # create config.json and the folders, print their full paths
# set "reviewer" in config.json, copy videos and SDSC CSVs into the printed folders
python3 run.py check     # every line should say OK; it prints the next command
python3 run.py extract
python3 run.py segments
python3 run.py review    # http://127.0.0.1:8765 ; --port N to change
```

The `run.py review` server serves the same pages as the app, including the home page, but without the Quit button. Stop it with `Ctrl+C`.

Disk space: frames are extracted at two sizes. For two cases of about 2.5 to 3 hours each, this used about 13 GB (`work/frames_review` 9.8 GB, `work/frames_train` 3.1 GB).

## 6. Configure

`config.json` lives in the work folder (app) or the repository folder (CLI). The app and `python3 run.py setup` create it from `config.example.json` if it does not exist. Existing files are never overwritten. Cases are not listed here (a `cases` key from older versions is ignored).

| Key | Meaning |
|---|---|
| `data_root` | Folder that is searched for videos and SDSC files, including all subfolders. Relative paths are resolved from the folder of `config.json`. Default `data`. |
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

To reproduce the same segments as another annotator, keep `fps`, `label`, `pad_seconds`, `background_ratio`, `background_segment_seconds`, and `seed` identical to theirs, and use the same SDSC files. Only `reviewer` and the folder paths should differ. The defaults in `config.example.json` are the settings the shared labels were made with.

## 7. Put the data in place

Put the files anywhere under `data_root`. Subfolders are fine. The simplest layout, created by `setup` and the app:

```
data/
  videos/   the .mp4 files of every surgery (extension .mp4 or .MP4)
  sdsc/     two CSVs per surgery: <name>-...-ToolBoundingBoxes.csv and <name>-...-Breakdown.csv
```

How cases are found (`patty/discover.py`), on every check:

- Every file ending in `ToolBoundingBoxes.csv` is one case. Its `Breakdown.csv` must be in the same folder with the same beginning (the name with `ToolBoundingBoxes.csv` replaced by `Breakdown.csv`).
- The case's videos are the files named in the CSV's `Video File Name` column, looked up by exact file name anywhere under `data_root`. Files and folders starting with `.` are ignored.
- If two surgeries have videos with the same file name, put each surgery's videos and SDSC files together in a folder of its own (for example the older layout `data/<surgery>/video/` + `data/<surgery>/sdsc/`, which still works). A video belongs to the SDSC file whose folder it shares the deepest folder with. Videos in `data/videos/` are shared and can be used by any case that names them. If a name still matches several equally close files, the case reports it.
- A case with a missing video, a missing `Breakdown.csv`, or the same `case_id` as another case is incomplete. It is skipped when preparing; the other cases are prepared.
- `.mp4` files not named by any CSV are listed as not used.

The home page (step 2) and `python3 run.py check` show each case found, how many of its videos were found, and the problems. `check` also prints where the folders are, exits with code 1 if no case is ready or any case is incomplete, and otherwise prints the next command (`extract`, `segments`, or `review`).

Requirements checked by the program:

- Columns that are used. Bounding boxes: `Video File Name`, `Frame Number`, `Procedure Level Frame Number`, `Tool Label`, `X-center`, `Y-center`, `Width`, `Height`, `Confidence`. Breakdown: `Segment Type`, `Name`, `Procedure Level Frame Range`. Other columns and other CSV files (such as `*ToolDetection.csv`) are ignored.

## 8. Preparing the videos

The app's **Prepare videos** button, or `python3 run.py extract` followed by `python3 run.py segments`:

- `extract` decodes every video at `fps` and writes `work/frames_review/<case_id>/<case frame>.jpg` and `work/frames_train/<case_id>/<case frame>.jpg`. Video duration is read with ffmpeg; frame counts match those from `ffprobe`. When a case is finished, it writes `work/cases/<case_id>.json`, which marks the case as prepared, with a frame summary whose `gap_count` should be 0. It takes a long time for full surgeries. Files already extracted are skipped (markers in `work/extract_done/`).
- `segments` rewrites the review queue (`work/segments.json`). Existing labels are not affected, because they live in the log.
- The app reloads the queue after preparing. A `run.py review` server reads the queue when it starts, so restart it after `segments`, `whole-case`, `extend`, or `continue`.

## 9. Page `/label`: labeling

Layout: the segment list with progress and a filter is on the left. The video, timeline, and status message are in the middle. The records of the current segment and the key list are on the right, under links **← Home** and **Review events →**. The `/refine` page links to **← Home** and **Back to labeling**. If nothing is prepared yet, the page says so and links to the home page.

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

**To send labels** (the home page's **Show my label file** reveals the file), send these through a private channel (for example email within the team), not through GitHub:

1. `output/metadata/review_log.jsonl`
2. The SDSC CSVs of each case, if the receiver does not already have them
3. `config.json`, only if you changed the settings listed at the end of section 6

**To load received labels:**

1. Install the app (or set up from source). The default settings already match. Set your own name.
2. Put your own copy of the videos in `data/videos/` and the received CSVs in `data/sdsc/`.
3. Put the received `review_log.jsonl` in `shared_labels/` and click **Import** on the home page, or run `python3 run.py import-labels`. Alternatively, use `--file <path>` to import a file from somewhere else. The command checks that the file is a valid log. Labels for cases whose files are not here yet are kept and appear once those files are added; the message names them. Then it copies the file to `output/metadata/review_log.jsonl`. An existing, different log is first moved to `output/metadata/review_log.backup-<date>-<time>.jsonl`. Importing the same file twice changes nothing.
4. Click **Prepare videos**, or run `python3 run.py check`, then `extract`, `segments`, and `review` as it suggests.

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
| GET | `/api/hello` | `{"app": "patty-annotator", "workspace": ...}`, used to find a running instance |
| GET | `/api/home` | Everything the home page shows: per-case file status, `next` step, reviewer, preparation state |
| GET | `/api/prepare` | Preparation progress: `running`, `done`, `error`, `case`, `file`, `fraction` |
| GET | `/api/state` | All segments with status and event counts, last position, `fps`, `reviewer` |
| GET | `/api/segment?video=<segment>` | One segment: status, `events`, SDSC `boxes` |
| GET | `/api/events` | All events (deleted ones have `"dropped": true`) |
| GET | `/frame/<case_id>/<case frame>.jpg` | One review frame |
| POST | `/api/progress`, `/api/action`, `/api/edit_event` | Used by the pages. They write to the user's files. Do not call them. |
| POST | `/api/reviewer`, `/api/open`, `/api/import`, `/api/prepare`, `/api/quit` | Home page buttons. They change files, open windows, or stop the app. Do not call them unless the user asks. |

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
| macOS: "cannot be opened" / "Apple could not verify" | First launch of an unsigned app: **System Settings → Privacy & Security → Open Anyway** (section 4) |
| Windows: "Windows protected your PC" | Click **More info**, then **Run anyway** |
| The app starts but no page opens | Launch it again (it reopens the page), or check `app.log` in the work folder for the port |
| Step 4 shows "Failed: ..." | The message comes from ffmpeg or the SDSC check. Fix the cause and click **Prepare videos** again. |
| `Config file not found` (CLI) | Run `python3 run.py setup` |
| `check` shows `MISSING` or `PROBLEM` | Follow the message: it names the folder or file to fix |
| Labeling page says "No segments yet" | Prepare the videos on the home page, or run `extract`, then `segments` |
| `Missing video: ...` | No file with that exact name under `data/`. Copy it in, or fix the file name to match the CSV's `Video File Name` |
| `... exists in several folders` | Two surgeries use the same video file name. Put each surgery's videos and SDSC files in a folder of its own |
| `... give the same case name` | Two SDSC exports start with the same name before the first `-`. Keep one |
| `ffmpeg not found` (from source) | Run `pip install -r requirements.txt` (installs `imageio-ffmpeg`) |
| Black or frozen video | Frames are still loading, or `work/frames_review/<case_id>/` is incomplete. Rerun `extract`. |
| 403 `Local access only` | Open `http://127.0.0.1:<port>` or `http://localhost:<port>`, not another host name |
| "This segment is finished. Press O ..." | Reopen with `O` before changing it |
| Keys do nothing | Focus is in a text or number box. Click the video or press `Esc`. |
| `build` reports `num_frames` mismatches | Frames are missing in `work/frames_train`. Rerun `extract`. |
| `OSError` about links during `build` | `output/` and `work/` are on different disks. Set `link_frames` to `copy`. |
