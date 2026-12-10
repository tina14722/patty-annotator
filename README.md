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
2. **Videos and SDSC files.** Click **Open videos folder** and drag in the `.mp4` files of all your surgeries. Click **Open SDSC folder** and drag in their SDSC files (each surgery has one file ending in `ToolBoundingBoxes.csv` and one ending in `Breakdown.csv`). Keep the original file names. There can be any number of surgeries. Click **Check again**. The page lists every surgery it found. A green check mark means it is complete. A red line tells you exactly what is missing.

   To add more surgeries later, drag in their files and click **Prepare videos** again. Only the new ones are prepared.
3. **Labels from a colleague** (optional). If someone emailed you their `review_log.jsonl`, click **Open shared labels folder**, drag the file in, and click **Import**.
4. **Prepare the videos.** Click **Prepare videos**. This turns the videos into images and can take a long time for full surgeries. A progress bar shows how far it is. Keep the app open until it says **Ready**.
5. **Label.** Click **Start labeling**.

## 4. Label

For each insert or remove:

1. Press `Space` to play, and pause when the action happens.
2. Press `I` (insert) or `R` (remove). This frame is the **key frame**.
3. Move to the first frame of the action with `←` / `→` and press `S`. Move to the last frame and press `E`. The key frame must be between them.
4. Press `Enter` to save.

When you have watched a segment to the end, press `N` twice. The next segment opens automatically. Press `N` twice even if the segment has no events.

All keys are listed on the right side of the page. The number keys `1`–`9` set the playback speed, and you can change what each number means at the bottom right. To check, adjust, or delete saved events, click **Review events →**. Click **← Home** to go back to the home page.

Everything is saved as you go.

## 5. Send your labels

All your labels are in one file, `review_log.jsonl`. On the home page, click **Show my label file**, then attach that file to an email to your team. Do not post it publicly.

## 6. Quit

Click **Quit Patty Annotator** at the bottom of the home page. On a Mac you can also right-click the Patty Annotator icon in the Dock and choose **Quit**, or press `⌘Q` while the app is active. Closing the browser tab does not quit the app.

To continue later, open the app again. It returns to where you stopped. Your labels are saved as you go.

---

## Where your files are

The app keeps everything in a folder called **Patty Annotator** in your home folder:

- Mac: `/Users/<your name>/Patty Annotator`
- Windows: `C:\Users\<your name>\Patty Annotator`

Click **Open** next to "Your work folder" on the home page to see it. Preparing the videos needs free disk space: about 13 GB for two surgeries of 2.5 to 3 hours each.

## Problems

| What you see | What to do |
|---|---|
| A red line in step 2 | Read it: it names the folder and the file that is missing, or the video names that do not match the SDSC file. Fix it and click **Check again**. |
| "Failed" in step 4 | Check that the videos play normally on your computer, then click **Prepare videos** again. Already prepared files are skipped. |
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
