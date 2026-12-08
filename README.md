# Patty Annotator

A tool for labeling, in surgery videos, the moments when a cotton patty is **inserted** into or **removed** from the surgical field. You label with the keyboard in your web browser. Everything stays on your own computer.

This repository contains only the program. Videos, SDSC results, and labels are never stored here.

The steps below use the Terminal app on macOS. A more detailed guide, also written for AI assistants, is in [AGENTS.md](AGENTS.md).

---

## Step 1. Install Python and ffmpeg (once)

1. **Python 3.9 or newer.** Check by typing `python3 --version` in Terminal. If it is missing, install it from https://www.python.org/downloads/.
2. **ffmpeg.** Check with `ffmpeg -version`. If it is missing and you have Homebrew, run `brew install ffmpeg`. Otherwise, download it from https://ffmpeg.org/download.html.

## Step 2. Download this project (once)

Either click **Code → Download ZIP** on the GitHub page and unzip it, or run:

```
git clone https://github.com/tina14722/patty-annotator.git
```

Then go to the project folder in Terminal (a downloaded ZIP unzips to `patty-annotator-main`; use that name instead):

```
cd patty-annotator
```

## Step 3. Install the Python packages (once)

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Every time you open a new Terminal window later, run `cd patty-annotator` and then `source .venv/bin/activate` again before using the tool.

## Step 4. Create the folders

```
python3 run.py setup
```

This creates `config.json` and the folders below. It prints the full path of each folder, so you can find them in Finder:

```
patty-annotator/
  config.json              <- open it and set "reviewer" to your name
  data/
    Cotton_project_01/
      video/               <- put this case's .mp4 video files here
      sdsc/                <- put this case's SDSC CSV files here
    Cotton_project_02/
      video/
      sdsc/
  shared_labels/           <- put a review_log.jsonl you received here (optional)
```

Each folder contains a short `PUT_..._HERE.txt` note that says what belongs in it.

## Step 5. Put the files in the folders

- **video/**: every `.mp4` file of that case. Keep the original file names.
- **sdsc/**: the SDSC export of that case: one file ending in `ToolBoundingBoxes.csv` and one ending in `Breakdown.csv`.
- **shared_labels/** (optional): if someone emailed you their labels, put their `review_log.jsonl` here, then run `python3 run.py import-labels`.

## Step 6. Check

```
python3 run.py check
```

Every line should say `OK`. If something says `MISSING` or `PROBLEM`, the line tells you which folder or file to fix. When everything is OK, `check` tells you the next command to run.

## Step 7. Prepare the videos (once per case, slow)

```
python3 run.py extract     # turns the videos into images; can take a long time
python3 run.py segments    # finds the parts of the videos to label
```

## Step 8. Label

```
python3 run.py review
```

Open http://127.0.0.1:8765 in your browser. For each insert or remove:

1. Press `Space` to play and pause when the action happens.
2. Press `I` (insert) or `R` (remove). This frame is the key frame.
3. Move to the first frame of the action and press `S`, then to the last frame and press `E`.
4. Press `Enter` to save.

When a segment has been watched to the end, press `N` twice. The next segment opens automatically. All keys are listed on the right side of the page. Click **Review events →** to check, change, or delete saved events.

Everything is saved as you go. To stop, press `Ctrl+C` in Terminal.

## Sharing your labels

Your labels are in one file: `output/metadata/review_log.jsonl`. Send it to others by email or another private channel. Never upload it, or any video or CSV, to GitHub.

## For developers

```
python3 -m pytest tests
```
