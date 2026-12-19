# Guide for AI Coding Agents

This file tells an AI coding agent how to help a user (a surgeon, professor, or student) install, configure, run, and use Patty Annotator. Read all of it before acting.

Most users should use the **desktop app** (section 4). It needs no Python, no ffmpeg, and no terminal. Running from source and the command line (sections 5 to 8) are for developers and for building the dataset.

## 1. What the tool does

Surgeons place small white cotton patties into the surgical field (**insert**) and take them out (**remove**). This tool lets a person label those two actions in surgery videos, frame by frame, using the keyboard in a web browser. The labels are then converted into a dataset in the E2E-Spot format.

Each event has a label (`insert` or `remove`), a **key frame** (the moment of the action), and a **span**: its first and last frame, both included.

A third record, `exclude`, marks a messy stretch (patties moved back and forth) that must not be used for training at all. It has only a span; its `frame` is always its first frame. When the dataset is built, excluded stretches are cut out of their segment (the rest becomes `<segment>_part1`, `_part2`, …; pieces shorter than 1 s are dropped), insert/remove events touching an excluded stretch are dropped, and the stretches are listed in `output/metadata/excluded.csv`.

- **Home page** (`/`): the setup steps as buttons: name, data folders, importing labels, preparing videos, and links to the other pages.
- **Labeling page** (`/label`): watch each video segment. For every event, mark the key frame, the first frame, and the last frame, then save. Finish the segment when it has been watched to the end.
- **Review page** (`/refine`): go through all saved events one by one to check or adjust their spans, delete wrong events, or add missed ones.

Segments come from SDSC tool detections. Every frame where SDSC detected the tool label (default `Cotton Patty`) is padded by `pad_seconds` (default 5 s) on each side, and overlapping windows are merged into one segment.

## 2. Rules for the agent

1. **The user labels by eye.** Do not create, change, or delete labels on the user's behalf unless they ask for a specific change. Every `POST` request to the server writes a label record. Use only `GET` requests to inspect state.
2. **Never edit or delete lines in `review_log.jsonl`.** It is the only source of labels and is append-only. All other outputs are regenerated from it. If the user wants a change, they make it in the web pages, and the page appends a new record.
3. **Never publish data.** Videos, frames, SDSC CSVs, `review_log.jsonl`, and everything under `data/`, `work/`, and `output/` must not be committed, uploaded, or shared outside the research team. The `.gitignore` already excludes them, so do not force-add them. Screenshots of the pages show surgical video: delete them after use.
4. **Keep the server local.** It refuses any request whose `Host` header is not `127.0.0.1` or `localhost`. Do not change this.
5. **Do not stop a server the user started** unless they ask. Do not click **Quit** or **Make clips** on their home page. To check something yourself, run a separate copy with its own work folder (`python3 app_main.py --workspace <temporary folder> --no-browser`) or a separate CLI server on another port (`--port 8770`).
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
2. **Videos and SDSC files**: **Add surgery folder** (`POST /api/add_folder`, `picker.check_folder`) shows a folder dialog. The chosen folder is one surgery folder or a folder of several; every `…ToolBoundingBoxes.csv` under it is a surgery, and each video it names belongs to it when that video is in the CSV's closest folder (the same rule as `discover._owner`; with one CSV, anywhere under the chosen folder). The CSV, its `…Breakdown.csv` if present, and those videos are hard-linked or copied to `data/surgeries/<case>/`, so same-named videos of different surgeries stay apart. Other files (thumbnails, PDFs, videos the CSV does not name) are skipped. Single files: **Add videos (.mp4)**, **Add SDSC …ToolBoundingBoxes.csv** (`POST /api/add` with `kind` `video` / `boxes`) show the operating system's file dialog (`patty/picker.py`: `osascript` on macOS, PowerShell `OpenFileDialog` on Windows, `zenity` on Linux). The chosen files are hard-linked into `data/videos/` or `data/sdsc/`, or copied in the background with progress (`GET /api/add`) when on another disk. A file with a wrong ending is refused; a different file with the same name already there is refused. **Show** next to the data path opens `data/`. The page lists every case found, how many of its videos were found, and what is missing. **Show** reveals a case's SDSC folder. **🗑 Delete** (`POST /api/remove_case` `{case}`, `workspace.remove_case`) moves the case's videos and SDSC files (not videos another case uses) to `removed/<case>-<time>/` in the workspace, deletes its frames and `work/cases/<case>.json`, and drops its segments from `segments.json`; the label log is not touched. It is refused while files are being added or clips made. Videos that no SDSC file names are listed as not used. **Check again** rescans. The page also rescans when the browser window regains focus. Incomplete cases do not block the others.
3. **Load label files**: **Choose label files** shows a file dialog (several files allowed) and loads them (`POST /api/import` with `{"choose": true}`; `App.import_files`). A file whose owner (`review.owner`: the `reviewer` of most of its records) is the current reviewer replaces the current log after backing it up, like `run.py import-labels --file` (section 11). Every other file is stored as `labels_from_others/<name>.jsonl` for review (section 11a), replacing that person's earlier file; the block lists them with **Remove** (`POST /api/remove_person`). A name must be set first. The block shows the absolute path of the loaded file, the record count, the people in it, and the backup path (from `output/metadata/imported_from.json`). A file placed in `shared_labels/` by hand still shows an **Import** button.
4. **Make the clips to label** (button **Make clips**): runs `extract` for every complete case and then `segments`, in the background, with a progress bar (case, file, percent). Incomplete cases are skipped. Running it again skips files that are already extracted.
5. **Label**: **Start labeling →** (`/label`) and **Review events** (`/refine`). Both are enabled once there are segments and the name is set. It shows how many segments are finished.

The home page, `/label`, and `/refine` have **⤓ Export labels** (`POST /api/export`): it copies the whole log (every person's records and all edits) as `review_log_export.jsonl` into the folder of the previous export, replacing it; the first time, or with `{"choose": true}` (**Change folder…** on the home page), a folder dialog is shown. The home page shows the absolute path and the people in it (from `output/metadata/exported_to.json`). **Show label file** reveals `output/metadata/review_log.jsonl` in Finder / Explorer. **Open** next to the work folder path opens the work folder.

To add cases, put their videos and SDSC files in the folders and click **Make clips** again. Only new cases are prepared.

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

Disk space: only frames inside segments are extracted, at two sizes. For two cases of about 2.5 to 3 hours each (segments cover 30% and 18% of them), this used 3.4 GB (`work/frames_review` 2.6 GB, `work/frames_train` 0.8 GB) and took about 9 minutes on an Apple M-series Mac. Extracting every frame, as older versions did, used about 13 GB.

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
  sdsc/     per surgery: <name>-...-ToolBoundingBoxes.csv, and optionally <name>-...-Breakdown.csv
```

How cases are found (`patty/discover.py`), on every check:

- Every file ending in `ToolBoundingBoxes.csv` is one case. Its `Breakdown.csv`, if any, is the file in the same folder with the same beginning (the name with `ToolBoundingBoxes.csv` replaced by `Breakdown.csv`). It is optional: without it, segments have an empty `phase` and background windows are drawn from the whole case as one phase.
- The case's videos are the files named in the CSV's `Video File Name` column, looked up by exact file name anywhere under `data_root`. Files and folders starting with `.` are ignored.
- If two surgeries have videos with the same file name, put each surgery's videos and SDSC files together in a folder of its own (for example the older layout `data/<surgery>/video/` + `data/<surgery>/sdsc/`, which still works). A video belongs to the SDSC file whose folder it shares the deepest folder with. Videos in `data/videos/` are shared and can be used by any case that names them. If a name still matches several equally close files, the case reports it.
- A case with a missing video or the same `case_id` as another case is incomplete. It is skipped when preparing; the other cases are prepared.
- `.mp4` files not named by any CSV are listed as not used.

The home page (step 2) and `python3 run.py check` show each case found, how many of its videos were found, and the problems. `check` also prints where the folders are, exits with code 1 if no case is ready or any case is incomplete, and otherwise prints the next command (`extract`, `segments`, or `review`).

Requirements checked by the program:

- Columns that are used. Bounding boxes: `Video File Name`, `Frame Number`, `Procedure Level Frame Number`, `Tool Label`, `X-center`, `Y-center`, `Width`, `Height`, `Confidence`. Breakdown: `Segment Type`, `Name`, `Procedure Level Frame Range`. Other columns and other CSV files (such as `*ToolDetection.csv`) are ignored.

## 8. Preparing the videos

The app's **Make clips** button, or `python3 run.py extract` (`patty/frames.py`):

1. Complete cases that are not in the review queue (`work/segments.json`) yet get their segments from SDSC: every `Cotton Patty` detection, padded by `pad_seconds` and merged. Segments already in the queue are kept, including ones changed by `extend`, `continue`, or `whole-case`.
2. For each complete case, the frames that its segments need (queue segments plus segments in the label log) and that are not on disk yet are extracted to `work/frames_review/<case_id>/<case frame>.jpg` and `work/frames_train/<case_id>/<case frame>.jpg`. **Only frames inside segments are written.** Each video file is decoded once, and ffmpeg's `select` filter drops other frames before they are scaled or saved. The numbering is the same as extracting every frame (`fps` filter index + the file's SDSC offset); a test checks this byte for byte.
3. `work/cases/<case_id>.json` records the timeline and the frame ranges on disk (`ranges`). A case is prepared when its segments are covered by those ranges. Files written by older versions, which extracted every frame, are treated as covering the whole case.

After `whole-case`, `extend`, or `continue`, run `extract` (or **Make clips**) again: only the newly needed frames are extracted. `python3 run.py segments` rebuilds the whole queue from SDSC and drops such changes to unlabelled segments; labels are not affected, because they live in the log.

The app reloads the queue after preparing. A `run.py review` server reads the queue when it starts, so restart it after `segments`, `whole-case`, `extend`, `continue`, or `extract`.

## 9. Page `/label`: labeling

Layout: the segment list with progress and a filter is on the left. The video, timeline, and status message are in the middle. The records of the current segment and the key list are on the right, under links **← Home** and **Review events →**. The `/refine` page links to **← Home** and **Back to labeling**. If nothing is prepared yet, the page says so and links to the home page.

Workflow:

1. Press `Space` to play. Pause when an insert or remove happens.
2. Press `I` (insert) or `R` (remove) at the moment of the action. This frame is the key frame. The status line shows "About to record" with the key frame, first frame, and last frame.
3. Move to the first frame of the action (`←` / `→`, or play) and press `S`. Move to the last frame and press `E`. `S` and `E` only work after `I` or `R`. The key frame must stay between the first and the last frame: `S` is refused after the key frame, `E` is refused before it, and pressing `I` or `R` again (which moves the key frame to the current frame) is refused outside the marked range. Pressing `S` or `E` again replaces the mark.
4. Press `Enter` to save. **An event cannot be saved without both `S` and `E`.** The buttons under the timeline (`#actions`) do the same as the keys by dispatching them: **▲ Insert** / **▼ Remove** (`I` / `R`), then **Start** / **End** (`S` / `E`, showing the marked frame), **Save** (`Enter`, disabled until both are set), and **Cancel** (`Esc`). On a finished segment they are replaced by a hint to reopen it. One `Enter` saves. When the span is longer than 10 s or shorter than 3 frames, or it overlaps another event in the segment, it is still saved and the message says what to check.
5. When the whole segment has been watched, press `N` twice (the next unfinished segment opens), or click **Mark as finished** once at the top of the record list (the segment stays open). A finished segment shows **Reopen to edit** there instead (same as `O`). **Segments without any event must also be finished with `N`**, or they will not enter the dataset.

| Key | Action |
|---|---|
| `Space` | Play / pause |
| `←` `→` | One frame back / forward. With `Shift`: one second |
| `[` `]` | Slower / faster (0.25× to 10×) |
| `1` to `9` | Set speed. The defaults are 1× to 9×. They can be changed in the right panel and are stored in the browser. |
| `B` | Back to the start of the segment |
| `D` | Show / hide SDSC boxes (yellow, with confidence) |
| `I` / `R` | Start an insert / remove. The current frame is the key frame. |
| `M` | Start an exclude at the current frame (its first frame); then `E` at its last frame and `Enter`. `S` moves the first frame. Button **⊘ Exclude**. |
| `S` / `E` | Current frame is the first / last frame of the pending event |
| `Enter` | Save the pending event (requires `S` and `E`) |
| `Esc` | Cancel the pending event |
| `U` | Undo the last record in this segment (an event is undone together with its span) |
| `N` | Finish the segment (press twice) |
| `O` | Reopen a finished segment. Finished segments cannot be changed until reopened. |

Filters: All segments, Not finished, Finished, and No events (finished segments with zero events, useful to look for missed labels).

Timeline colors: small dark-yellow ticks are SDSC detections. Grey diagonal stripes are excluded parts. Green / red bars are insert / remove key frames, and translucent blocks are their first-to-last spans. The event being marked is drawn with a dashed key frame. The white line is the current frame.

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

The key frame must be inside the span: `S` is refused after the key frame, `E` is refused before it, and a span that does not contain the key frame cannot be saved. One `Enter` saves. When the span is longer than 10 s or shorter than 3 frames, or it overlaps another marked event in the same segment, it is still saved, the page stays on the event, and the message says what to check. There is no "change label" action. To fix a wrong label, delete the event with `X` `X`, add the correct one with `I` `I` or `R` `R`, then mark its span.

## 11. Sharing labels between annotators

There is one label file, `<output_dir>/metadata/review_log.jsonl` (by default `output/metadata/review_log.jsonl`). Every record in it carries the `reviewer` who made it, so one file holds the work of several people and its full history. Labeling is passed from person to person with this file. Videos and labels are never shared through this repository.

**To send labels:** click **⤓ Export labels** (or copy `review_log.jsonl`) and send `review_log_export.jsonl` through a private channel, for example email within the team. If the receiver does not have them yet, also send the SDSC CSVs of each case, and `config.json` only if you changed the settings listed at the end of section 6.

**To continue from received labels:**

1. Install the app (or set up from source). The default settings already match. Set your own name.
2. Add your own copy of the videos and the received CSVs (step 2 of the home page).
3. Click **Choose label file** on the home page and choose the received file, or run `python3 run.py import-labels --file <path>` (without `--file`, the single `.jsonl` in `shared_labels/` is used). The file must be a valid log. It **replaces** the current log; an existing, different log is first moved to `output/metadata/review_log.backup-<date>-<time>.jsonl`. Loading the same file twice changes nothing. Labels for cases whose files are not here yet are kept and appear once those files are added; the message names them.
4. Click **Make clips**, or run `python3 run.py extract`.

Work in turn: the next person starts from the latest export. Two logs edited separately are not merged; loading one replaces the other (which stays in the backup).

How people are shown:

- Each event has `by` (the `reviewer` of its `event` record) and `edited_by` (the `reviewer` of its latest `span`, `note`, `drop`, or `restore` record). New records, including edits of someone else's event, are written under the current `reviewer`.
- `/api/state`, `/api/events`, and `/api/home` return `people`: the current reviewer first, then everyone else in the log by name. Pages give each person one color in that order.
- `/label`: one track; each event's marker and span are drawn in its maker's color. The record list shows "by …" and "edited by …" when they differ. Every event has **Add note** / **Edit note** (`POST /api/edit_event` with `action: "note"` and `note`; an empty note clears it; at most 500 characters) and **🗑 Delete** (one click; `drop`). Deleted events (`dropped` in `/api/segment`) are not drawn on the timeline but stay in the list, struck through, with **↩ Recover** (`restore`).
- `/refine`: the list and the title show who made each event. Buttons under the timeline send the same keys: **Start** / **End** / **Save** / **Cancel** (`S` `E` `Enter` `Esc`), **Add note** / **Edit note**, **Delete** (sends `X` twice) and **Bring back** (`Z`), **New insert here** / **New remove here** (sends `I` / `R` twice). Notes are shown under the buttons and in the event list. Any event can be changed. An exclude record has no key frame (no diamond); only its first and last frame are checked.

## 12. Build the dataset

```
python3 run.py build             # exits with code 1 if validation fails
python3 run.py spotcheck --n 20  # needs build first
```

`build` reads the log and writes:

- `output/data/patty/all.json`: one entry per finished segment. Fields are `video`, `num_frames`, `num_events`, `events`, `fps`, `width`, `height`. Each event has `frame`, `label`, `comment`, and, when its span is marked, `first` and `last`. Frame numbers inside events are segment frames.
- `output/data/patty/class.txt`: `insert` and `remove`
- `output/frames/<segment>/000000.jpg ...`: frames at `frame_height`
- `output/metadata/manifest.csv` (with `segment`, the labeled segment a clip comes from), `events.csv`, `excluded.csv`, `dataset_report.json`, `dataset_report.md`. The CSVs contain original video file names. Keep them private.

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
| GET | `/api/add` | Progress of files being copied in by the Add buttons: `running`, `file`, `fraction`, `error`, `message` |
| GET | `/api/state` | All segments with status and event counts, last position, `fps`, `reviewer` |
| GET | `/api/segment?video=<segment>` | One segment: status, `events`, SDSC `boxes` |
| GET | `/api/events` | All events (deleted ones have `"dropped": true`) |
| GET | `/frame/<case_id>/<case frame>.jpg` | One review frame |
| POST | `/api/progress`, `/api/action`, `/api/edit_event` | Used by the pages. They write to the user's files. Do not call them. |
| POST | `/api/reviewer`, `/api/open`, `/api/add`, `/api/add_folder`, `/api/import`, `/api/export`, `/api/prepare`, `/api/quit` | Home page buttons. They change files, open windows, or stop the app. Do not call them unless the user asks. |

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

## 11a. Review of several labelers

Each video is labeled independently by two or more people; a reviewer decides. Code: `patty/review.py`.

- Loaded files live in `<workspace>/labels_from_others/` with `index.json` (name → file, source path, records, time). `App.others` holds each person's entries and replayed state. Labelers without loaded files see only their own labels.
- `/label` draws one track per person (`S.reviewing`, `S.others`): yours on top, then the others by name. Their events: kept = solid with a white edge, rejected = faint, undecided = dashed yellow edge.
- Groups (`review.segment_view`): every live event of everyone in the segment, keyed `<person>#<event id>`; events of different people whose first-to-last frames overlap are joined (transitively), regardless of label. Your own events are always kept. A group is unresolved when any event of another person has no decision, or when more than one event is kept.
- Decisions are `decide` records in the reviewer's own log (`target` = key, `decision` = `keep` / `reject` / `clear`; the last one wins). `POST /api/decide {video, key, decision}`: Keep also rejects the group's other events of other people.
- `/api/state` adds per segment `unresolved` and `finished_by`, and `unresolved` in total; `/api/segment` adds `review` (`events`, `groups`, `unresolved`) and `others_status`.
- `POST /api/export_final` writes `final_labels.json` to the export folder and is refused while anything is unresolved. Content: `format`, `version`, `exported_at`, `reviewer`, `labelers`, `fps`, `segments` (each with `video`, `case_id`, `start`, `end`, `source_type`, `phase`, `finished_by`, `reviewer_status`, and `events`: kept events and the reviewer's own, with `frame`, `label`, `note`, `by`, `source`, `kept_by`, and `first`/`last`; procedure frames), and `history` (`reviewer`: the reviewer's log; `labelers`: each person's log). The message notes segments finished by fewer than two labelers.
- `frames.needed_ranges` includes the segments of loaded files, so **Make clips** extracts them too.

## 15. Log format

One JSON object per line. Common fields: `id` (increasing), `ts`, `reviewer`, `video`, `case_id`, `start`, `end`, `source_type`, `phase`, `action`. `action` is one of:

- `event` (`frame`, `label`, `key`, `note`)
- `complete`, `reopen`, and `undo` (`target`: the id that was undone)
- `span` (`target`, `first`, `last`; the latest span of an event wins), `drop`, and `restore` (`target`)
- `note` (`target`, `note`; the latest note of an event replaces the note it was created with)
- `decide` (`target`: `<person>#<event id>` of another person's event, `decision`: `keep` / `reject` / `clear`; a reviewer's decision, section 11a)

## 16. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| macOS: "cannot be opened" / "Apple could not verify" | First launch of an unsigned app: **System Settings → Privacy & Security → Open Anyway** (section 4) |
| Windows: "Windows protected your PC" | Click **More info**, then **Run anyway** |
| The app starts but no page opens | Launch it again (it reopens the page), or check `app.log` in the work folder for the port |
| Step 4 shows "Failed: ..." | The message comes from ffmpeg or the SDSC check. Fix the cause and click **Make clips** again. |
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
