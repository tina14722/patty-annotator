# Patty Annotator

A local, keyboard-driven tool for labeling when cotton patties are inserted into or removed from the surgical field in surgery videos. It turns the labels into an [E2E-Spot](https://github.com/jhong93/spot)-style dataset.

Everything runs on your own computer. The server only accepts connections from `127.0.0.1` / `localhost`. This repository holds code only: no videos, SDSC exports, or labels.

## Requirements

- Python 3.9 or newer
- `ffmpeg` and `ffprobe` on your `PATH`
- For each case: the surgery video files (`.mp4`) and the SDSC export CSVs (`*ToolBoundingBoxes.csv` and `*Breakdown.csv`)

## Quick start

```
git clone https://github.com/tina14722/patty-annotator.git
cd patty-annotator
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp config.example.json config.json   # then set "reviewer" and the cases
```

Put each case's files under `data/<case dir>/video/` and `data/<case dir>/sdsc/`, then run:

```
python3 run.py extract     # extract frames (slow, done once)
python3 run.py segments    # build the review queue
python3 run.py review      # open http://127.0.0.1:8765
```

The full guide, including how to load labels shared by another annotator, is in [AGENTS.md](AGENTS.md). It is written so that an AI coding agent can walk you through setup and use.

## Tests

```
python3 -m pytest tests
```
