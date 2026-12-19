# Patty Annotator

An app for labeling, in surgery videos, the moments when a cotton patty is **inserted** into or **removed** from the surgical field. You label with the keyboard in your web browser. Everything stays on your own computer: no videos or labels are uploaded anywhere.

There is nothing to install besides the app itself.

---

## 1. Download

Go to the **[download page](https://github.com/tina14722/patty-annotator/releases/latest)**. No GitHub account is needed. Download the file for your computer:

| Your computer | File |
|---|---|
| Mac with an Apple chip (M1, M2, M3, M4, ...) | `PattyAnnotator-Mac-AppleSilicon.zip` |
| Mac with an Intel processor | `PattyAnnotator-Mac-Intel.zip` |
| Windows 10 or 11 | `PattyAnnotator-Windows.zip` |

Not sure which Mac you have? Click the Apple menu → **About This Mac**. If it says **Chip: Apple M…**, choose Apple Silicon. If it says **Processor: Intel**, choose Intel.

## 2. Open the app for the first time

The app is not registered with Apple or Microsoft, so your computer asks you to confirm the first time. This is only needed once.

**Mac**

1. Double-click the downloaded `.zip` file to unzip it, then drag **Patty Annotator** into your **Applications** folder.
2. Double-click **Patty Annotator**. A message says it cannot be verified. Click **Done** (or **Cancel**).

   <img src="docs/images/mac-not-opened.png" alt="Patty Annotator Not Opened message with Move to Trash and Done buttons" width="260">

   Do not click **Move to Trash**.

3. Open **System Settings → Privacy & Security**. Scroll down to the **Security** section, find the message about "Patty Annotator" and click **Open Anyway**. Confirm with your password, then click **Open Anyway** again.

   <img src="docs/images/mac-open-anyway.png" alt="Security section of Privacy &amp; Security settings with the Open Anyway button" width="500">

   After this, the app opens normally with a double-click.

   On macOS 14 or older, you can instead right-click the app, choose **Open**, then click **Open**.

**Windows**

1. Right-click the downloaded `.zip` file, choose **Extract All…**, and open the extracted folder.
2. Double-click **Patty Annotator.exe**. If a blue window says "Windows protected your PC", click **More info**, then **Run anyway**.

The app opens a page in your web browser. That page is the app. There is no separate window. If you close the browser tab, double-click the app again to bring the page back. On a Mac you can also click the Patty Annotator icon in the Dock.

## 3. Follow the steps on the home page

The home page shows five numbered steps. Each turns green when it is done.

1. **Your name.** Type your name and click **Save**. It is stored with every label you make.
2. **Videos and SDSC files.** Each surgery needs its video file(s) and its SDSC `…ToolBoundingBoxes.csv`. The easiest way: click **Add surgery folder** and choose the surgery's folder as you downloaded it (for example from Box), with its videos and its `…ToolBoundingBoxes.csv` inside. You can also choose a folder that holds several surgery folders. Only the videos the CSV names are used; other files (thumbnails, PDFs, videos that cannot be read) are skipped, and videos with the same name in different surgeries are kept apart. You can also add single files: click **Add videos (.mp4)**, **Add SDSC …ToolBoundingBoxes.csv** and choose the files in the window that opens. You can choose several files at once, for example all twelve videos of one surgery with ⌘A / Ctrl+A. Keep the original file names. Your files are not moved or changed; large videos are linked rather than copied when they are on the same disk. There can be any number of surgeries. The page lists every surgery it found. A green check mark means it is complete. A red line tells you exactly what is missing. **🗑 Delete** next to a surgery takes it out of the app: its videos and SDSC files are moved to the `removed` folder in `Patty Annotator`, its clips are deleted, and its labels are kept. (`ToolDetection.csv` is not needed.)

   To add more surgeries later, add their files and click **Make clips** again. Only the new ones are processed.
3. **Load label files** (reviewers only). Labelers skip this step. A reviewer clicks **Choose label files** and chooses the exported files of all labelers at once. See "Review" below. (A file with your own name, for example from your other computer, replaces your own labels instead; your previous labels are kept as a backup file.)
4. **Make the clips to label.** Click **Make clips**. Wherever SDSC detected a cotton patty, the app cuts a short clip of the video around that moment, so you only watch those parts instead of the whole surgery. Only the clips are saved, about 1 to 2 GB per surgery. Every video is still read once, which takes several minutes per surgery, longer on slower computers. A progress bar shows how far it is. Keep the app open until it finishes.
5. **Label.** Click **Start labeling**.

## 4. Label

For each insert or remove:

1. Press `Space` to play, and pause when the action happens.
2. Press `I` (insert) or `R` (remove). This frame is the **key frame**.
3. Move to the first frame of the action with `←` / `→` and press `S`. Move to the last frame and press `E`. The key frame must be between them.
4. Press `Enter` to save.

**Exclude a messy part.** When patties are moved back and forth so much that a stretch of video should not be used for training at all, press `M` (or click **⊘ Exclude**) at its first frame, move to its last frame, press `E`, then `Enter`. The part is drawn as a striped grey bar. When the dataset is built, it is cut out of the clip, and any insert or remove that touches it is not used either.

You can also use the mouse: the buttons under the timeline show **▲ Insert**, **▼ Remove** and **⊘ Exclude**; after you click one they change to **Start**, **End**, **Save**, and **Cancel**. Each button does the same as its key.

When you have watched a segment to the end, press `N` twice (the next segment opens automatically), or click **Mark as finished** at the top right (you stay on the segment). Do this even if the segment has no events. To change a finished segment, click **Reopen to edit** (or press `O`).

All keys are listed on the right side of the page. The number keys `1`–`9` set the playback speed, and you can change what each number means at the bottom right. To check, adjust, or delete saved events, click **Review events →**. Click **← Home** to go back to the home page.

Everything is saved as you go.

The timeline under the video shows every event on one track: ▲ is an insert, ▼ a remove, and the shaded bar its first-to-last frames. Each event has the color of the person who made it. The list on the right says who made each event and, if someone else changed it later, who did. Anyone can change any event: every event there has **Add note** (type, then `Enter`; an empty note removes it) and **🗑 Delete** to delete a wrong one quickly. A deleted event disappears from the timeline but stays in the list, struck through, with **↩ Recover** to put it back. Every change is saved with your name.

**Review events** has the same kind of buttons under its timeline: **Start**, **End**, **Save**, **Cancel**, **Add note**, **Delete** (with **Bring back**), and **New insert here** / **New remove here**.

## 5. Send your labels

Click **⤓ Export labels** (on the home page, and at the top right of the labeling pages). The first time, choose a folder, for example your Desktop. One file, `review_log_export.jsonl`, is saved there and its full path is shown. After that, each click replaces that file with the latest labels, without asking again; **Change folder…** on the home page picks another folder. It holds every label in the app, by everyone, with who made and who changed each one and the full history of changes. Send it to the reviewer (who loads it with **Choose label files**). Do not post it publicly.

Labelers work at the same time, each on their own computer. Each one exports their file and sends it to the reviewer.

## Review (for the reviewer)

Every video is labeled by at least two people; a third person reviews.

1. Load all labelers' files in step 3 of the home page. Each person's labels appear on their own track on the label page, under yours, with their name. Labelers who loaded no files see only their own labels.
2. On the right, **Other people's labels** groups the events: events of different people that overlap (any label) form one group. Click **Keep** on the one to keep; the others in the group are rejected. An event that nobody else marked still needs **Keep** or **Reject**. **Undo** removes a decision.
3. Events you add yourself (to fix a missed one) are always kept. If one overlaps a kept event, keep only one.
4. The box at the top left says how many groups still need a decision; **Next to resolve** opens the next one. The list on the left marks those segments with ⚠. The right side also warns when fewer than two people finished a segment.
5. When nothing is left, click **⤓ Export final labels** (label page or home page). It saves `final_labels.json`: the final events of every segment, and the full history of everyone's labels and your decisions. It cannot be exported while a group is undecided; the message says how many are left.

## 6. Quit

Click **Quit Patty Annotator** at the bottom of the home page. On a Mac you can also right-click the Patty Annotator icon in the Dock and choose **Quit**, or press `⌘Q` while the app is active. Closing the browser tab does not quit the app.

To continue later, open the app again. It returns to where you stopped. Your labels are saved as you go.

---

## Where your files are

The app keeps everything in a folder called **Patty Annotator** in your home folder:

- Mac: `/Users/<your name>/Patty Annotator`
- Windows: `C:\Users\<your name>\Patty Annotator`

Click **Open** next to "Your work folder" on the home page to see it. Making the clips needs free disk space: about 3.4 GB for two surgeries of 2.5 to 3 hours each.

## Problems

| What you see | What to do |
|---|---|
| A red line in step 2 | Read it: it names the folder and the file that is missing, or the video names that do not match the SDSC file. Fix it and click **Check again**. |
| "Failed" in step 4 | Check that the videos play normally on your computer, then click **Make clips** again. Work already done is skipped. |
| The page does not open | Open the app again, or on a Mac click its icon in the Dock. If it is already running, this reopens the page. |
| Keys do nothing on the labeling page | Click on the video once, or press `Esc`. |

---

## For developers

The app is a small Python web server (`patty/`) with plain HTML pages (`review_ui/`). To run it from source:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 app_main.py                # same as the app: opens the home page
python3 -m pytest tests
```

A command-line interface (`run.py`) and the dataset build steps are described in [AGENTS.md](AGENTS.md). Apps are built by GitHub Actions (`.github/workflows/build.yml`) for every tag starting with `v`, using `patty_annotator.spec`.
