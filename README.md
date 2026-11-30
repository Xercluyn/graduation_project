# Classroom Attention & Atmosphere Analysis

Graduation project: estimate student attention from cameras and summarize the class atmosphere,
then use it to improve teaching. **Stage 1** (this code) works with one person and a laptop
webcam (or a recorded video), on CPU only, so it can be tested without the class.

"Attentive" means looking at the **screen or the teacher** (a calibrated front-of-room zone).
Other states: `distracted`, `head_down` (writing or sleeping, separated in Stage 2),
`eyes_closed`, `absent`.

## Setup (Windows, PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
mkdir models
curl.exe -L -o models/face_landmarker.task https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
```

## Usage

**Calibrate and track live** (webcam 0):

```powershell
.\.venv\Scripts\python -m attention.live
```

Two calibration steps: look at the screen and press SPACE (3 s), then look down at the desk and press SPACE
(3 s). The calibration is saved to `runs/calibration.json`. Press `q` to stop. Each frame is logged to
`runs/session_<time>.csv` (`t,state,expected,yaw,pitch,roll,ear`).

**Scripted self-test** (ground truth without other people): this follows on-screen instructions
(look at the screen, look at the teacher position, look to the side, look down, close your eyes, leave),
beeps on each step change, and prints accuracy and a confusion matrix at the end:

```powershell
.\.venv\Scripts\python -m attention.live --protocol
.\.venv\Scripts\python -m attention.live --protocol --calibration runs/calibration.json   # reuse calibration
```

**Record while tracking**: add `--record` to save the raw video (no overlay) as `runs/session_<time>.mp4`
next to the CSV, plus `runs/session_<time>.protocol.json` (frame times, calibration windows, protocol steps
and start time). `--resolution 1920x1080` asks the camera for that size and prints what it actually gives.

**Offline replay of a recording**: the matching `.protocol.json` is picked up automatically. It fills the
`expected` column from the protocol timing, and if `--calibration` is not given, it recalibrates from the
recorded screen/desk poses. The output is `<video>.replay.csv`.

```powershell
.\.venv\Scripts\python -m attention.live --source runs/session_xxx.mp4 --no-display
.\.venv\Scripts\python -m attention.live --source runs/session_xxx.mp4 --no-display --thresholds runs/thresholds.json
```

**Any other video** (no timing JSON): pass a calibration made with the webcam:

```powershell
.\.venv\Scripts\python -m attention.live --source recording.mp4 --calibration runs/calibration.json --no-display
```

## Recording side-view samples in the classroom

The classroom cameras sit at the **front** of the room, so students are seen from the side. The close-up
webcam results do not transfer to that view, so record realistic footage of yourself first. Do it alone,
in the empty classroom:

1. Mount the USB camera where a real camera will go: a front corner, about 2 m high, angled down at the
   desks. Use 1080p so the back rows still have enough pixels.
2. Sit at a seat, and run one session per seat (2–3 seats: near, middle, far/back):

   ```powershell
   .\.venv\Scripts\python -m attention.live --record-only --protocol --source 1 --resolution 1920x1080 --start-delay 15
   ```

   `--record-only` skips the face model (it often fails from the side). It just shows the calibration and
   protocol prompts and records. Press SPACE **once** at the laptop, then you have 15 s (`--start-delay`) to
   sit down. After that everything runs by itself: a beep starts the "look at the screen" hold (3 s), a beep
   switches to "look down at the desk" (3 s after a 3 s pause), and the protocol then starts, beeping on each
   step. Keep the laptop's screen visible from the seat so you can read the instructions, or learn the
   step order (README "Scripted self-test") and follow the beeps.
3. You get `runs/session_<time>.mp4` + `.protocol.json` per seat. Write down which seat each one was.
   These files can later be replayed through any model (face model, body pose, head pose) with ground truth.

**Report plot** (state timeline + rolling attention %):

```powershell
.\.venv\Scripts\python -m attention.report runs/session_xxx.csv --window 10
```

**Tests:** `.\.venv\Scripts\python -m pytest`

## Layout

- `attention/features.py`: head pose (from the MediaPipe transform matrix) and eye aspect ratio
- `attention/classifier.py`: two-pose calibration and rule-based state classifier
- `attention/evaluation.py`: scripted protocol, time-weighted state shares, accuracy and confusion matrix
- `attention/live.py`: webcam/video runner with overlay, CSV logging, recording and replay
- `attention/recording.py`: recording metadata (frame times, calibration windows, protocol timing)
- `attention/report.py`: matplotlib report

## Roadmap

1. **Stage 1** (done): one person, webcam, head pose + eyes, scripted self-test.
2. **Stage 2**: add body pose (MediaPipe Pose) to separate writing from sleeping, plus a labeling tool.
3. **Stage 3**: multiple people (YOLO + ByteTrack) evaluated on public datasets (DAiSEE, SCB-Dataset).
4. **Stage 4**: pilot with 2–4 volunteers, seat map + face-recognition identity, per-seat calibration.
5. **Stage 5**: full class with 3 cameras (after ethics approval and consent). Lesson-event alignment,
   teacher report, and validation against quizzes.
