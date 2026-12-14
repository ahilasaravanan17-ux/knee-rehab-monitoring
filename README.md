# AI-Based Knee Rehabilitation Monitoring System

A web-based prototype that monitors knee rehabilitation exercises with a single webcam. It uses **YOLO11n-Pose** to track body keypoints, calculates joint angles, counts repetitions, judges each repetition as good or not good and gives instant feedback. It also guides camera placement, estimates **heart rate from facial video (rPPG)**, and keeps records for a patient dashboard and a doctor dashboard.

> **Research prototype.** It is not a medical device, gives no diagnosis and does not replace a physiotherapist. Camera heart rate is an estimate and has only been compared with a pulse oximeter in a small preliminary set.

![Block diagram](docs/block_diagram.png)

## Features
- **Exercise monitoring:** live skeleton, joint angle, repetition counter (good / total) and feedback messages for eight exercises (knee flexion heel slide, gait walking, sit to stand, mini squats, single leg stand, side leg raise, marching in place, back leg raise).
- **Form checks:** trunk lean, squat depth, knee straightness, hip level and hold-time conditions (rule based).
- **Camera positioning guide:** the patient enters height; the system suggests camera height and distance and checks six live conditions from the detected keypoints. Start is enabled after five consecutive good frames.
- **Animated exercise demonstration** with play, pause and replay.
- **Heart rate (rPPG):** pre- and post-exercise measurement, 45 s of facial video, POS and CHROM methods, band-pass filter, spectral peak, and a quality gate. A value is shown only if the quality checks pass.
- **Patient and doctor roles:** the doctor adds patients, assigns exercises, sets an optional heart-rate screening range and reviews history and session reports.

## Tech stack
Python, Flask, SQLite, Ultralytics YOLO11n-Pose, OpenCV, NumPy, SciPy, HTML / CSS / JavaScript.

## Install and run (Windows PowerShell)
```powershell
git clone https://github.com/<your-username>/knee-rehab-monitoring.git
cd knee-rehab-monitoring
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:5000 in Chrome. The YOLO11n-Pose weights (`yolo11n-pose.pt`) are downloaded automatically on the first run, so an internet connection is needed once. Allow camera access in the browser.

**Demo accounts (created on first run, for testing only):** `doctor / doctor123` and `patient / patient123`. Change or delete them before any real use, and set a secret key: `set SECRET_KEY=<long random text>`.

## How to use
1. Log in as the doctor, add a patient and assign exercises.
2. Log in as the patient, enter height, select an exercise and follow the camera set-up checks.
3. (Optional) press **Measure HR** and sit still for 45 s, then start the exercise and press **Finish & Save**.
4. The doctor reviews the history table and the session report.

## Project structure
| File / folder | Purpose |
|---|---|
| `app.py` | Flask app, login, dashboards, pose analysis API |
| `placement.py` | Camera-placement guidance and live validation |
| `exercises_new.py` | Rule-based analysis for the six added exercises |
| `hr_module.py`, `rppg.py` | rPPG heart-rate module and signal processing |
| `templates/`, `static/` | Web pages, styles, scripts, exercise animation |

## Limitations
Angles are two-dimensional and depend on camera viewpoint. The exercise thresholds were set by the authors and have not been validated by physiotherapists or against a goniometer or motion capture. The heart-rate evaluation is small and preliminary. Lighting, frame rate and head movement strongly affect rPPG.

## Privacy
Video frames are processed in memory and are not saved. The local database (`rehab.db`) holds patient records and is excluded from Git. Do not commit participant photos or videos.

## Publication
A paper on this system has been accepted at IDCIoT 2027 (manuscript IDCIoT-532). Authors: S. Ahilandeswari, J. Harshini, S. Siva Shree and Mr. G. Manikandan.

## Licence
Choose a licence when you create the repository. Note that Ultralytics YOLO is released under AGPL-3.0, which can apply to code that uses it when the code is shared.
