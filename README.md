# Classroom Attention & Atmosphere Analysis

Graduation project: estimate student attention from cameras and summarize the class atmosphere,
then use it to improve teaching. The main path is **class-level** (one camera, aggregates only, see below).
The **Stage 1** single-person webcam tool works with one person and a laptop webcam (or a recorded video),
on CPU only, so it can be tested without the class.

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

## Class-level atmosphere (main path)

The main output is **class-level**: per time window, the share of detected students who are facing the
front (`attentive`), have their head down (`head_down`), or can't be judged (`unknown`, e.g. looking at their own laptop or
phone; phones are not counted as distraction because students also use them for learning). The
`distracted` column is kept in the CSVs but is always 0 for now. No identities and no per-student calibration.

**Camera:** one TP-Link **Tapo C220** (2560×1440, ~75° horizontal view, pan/tilt, RTSP) at the **back of the
room**, standing on its own base on top of the back cabinet (~1.8 m), aimed at the front. The teacher's
table was too busy. It is in plain view, and students are informed. The Tapo C210 (3MP, wider view) works
the same way as a fallback.

- **Mounting:** no tripod or magnet needed. Put a non-slip pad (滑り止めシート) or removable double-sided tape
  under the base, place it near the front edge of the cabinet top so the cabinet doesn't block the view,
  and optionally raise it on a small solid block. Aim it with pan/tilt in the Tapo app.
- **Power:** the camera has no battery. It needs its **9 V / 0.6 A DC adapter** (5.5×2.1 mm plug, 3 m
  cable) to a wall socket or extension cord, or a USB-PD power bank with a **PD → 9 V DC trigger cable**
  (a normal 5 V USB power bank does not work). It uses about 1.8 W, so a 10,000 mAh bank lasts a school day.
- **View from the back:** students sit sideways along long tables running front to back, so they are seen in
  profile. Looking at the front turns the **back of the head** toward the camera, and looking at a laptop
  stays in profile with the head tilted down. Near rows are close and partly outside the narrow view at the
  edges; front rows are ~10 m away (~33 px per head at 2560 px wide).
- **Privacy:** laptop screens are visible from behind. Only keypoints and window shares are stored, never
  frames (unless `--debug-video` is used on your own test recordings).

> **Status:** pass **`--view back`** to the runner for this camera. In back view, "back of the head toward
> the camera" (nose and eyes hidden, ears and shoulders visible) = attentive; a face visible toward the
> camera means the student turned around. The default is `--view front` (camera at the teacher's end). The
> back-view thresholds are **untuned defaults** until the self-test from the back cabinet is recorded (see
> "Recording side-view samples" below); tune them and save them with `--thresholds`.

1. Turn on your phone hotspot in **2.4 GHz** mode (iPhone: "Maximize Compatibility"; Android: band 2.4 GHz)
   and set the camera up on it with the Tapo app. Keep the hotspot name/password fixed.
2. In the Tapo app: Camera settings → Advanced → **Camera Account**, set a username and password (for RTSP).
3. Connect the laptop to the same hotspot, find the camera IP in the app (Device info), and check the stream
   in VLC: `rtsp://user:pass@<camera-ip>:554/stream1` (full resolution; `stream2` is low resolution).

```powershell
# live from the camera (stops after 90 min or Ctrl+C; results are still written)
.\.venv\Scripts\python -m attention.classlevel.run --source rtsp://user:pass@192.168.x.x:554/stream1 --max-seconds 5400
# a recorded video, 30 s windows, with lesson markers
.\.venv\Scripts\python -m attention.classlevel.run --source lesson.mp4 --window 30 --events events.csv
# plot: stacked shares over time + facing-front line + event markers
.\.venv\Scripts\python -m attention.classlevel.report lesson.class.csv --events lesson.class.events.csv
```

Options: `--fps 2` (frames analysed per second, CPU-only), `--window 10` (seconds per row),
`--thresholds file.json` (tuned `ClassThresholds`), `--imgsz 1280`. The output CSV has one row per window:
`start,end,frames,mean_persons` and the four shares. The events file is plain `t_seconds,label` lines that you
type yourself, e.g. `600,exercise start`.

**Privacy rules**

- Only per-window aggregates are stored: no frames, keypoints, identities or track ids. Raw video is not
  recorded by this tool. `--debug-video` writes an annotated video and is only for tuning on your **own**
  recordings, never class footage.
- Per-student results (below) cover only students who consented; everyone else stays an anonymous seat
  id and is only part of the class-level numbers.
- Students are informed beforehand (the camera is visible, not hidden) and can opt out; the camera is not
  used without the teacher's and school's approval.

## Per-student attention (by seat)

Alongside the class atmosphere, attention is tracked **per seat**: seats on the long tables are fixed, so each
detected head is matched to the nearest seat (no face recognition). The teacher gets a per-student heatmap and
table, but **only for students who consented**: names come from a separate CSV and are joined at report time;
the per-seat results CSV holds anonymous seat ids only.

1. **Seat map (once per camera position):** grab a frame from the fixed camera (ideally with students seated,
   or the empty room) and click where each seated head appears. `--auto` pre-fills from detected heads.

   ```powershell
   .\.venv\Scripts\python -m attention.classlevel.seatmap runs/reference.jpg --out runs/seats.json --auto
   ```

   Left click adds a seat (A1, A2, ...; `n` starts the next table B1, ...), right click removes the nearest,
   `+`/`-` change the match radius, `s` saves, `q` quits. Move the camera = redo the seat map.
2. **Names (consenting students only):** `runs/names.csv` with lines `seat_id,name`, e.g. `A3,Taro Yamada`.
   Seats not listed stay anonymous. Students change seats? Edit this file per lesson.
3. **Run and report:**

   ```powershell
   .\.venv\Scripts\python -m attention.classlevel.run --source lesson.mp4 --seats runs/seats.json
   .\.venv\Scripts\python -m attention.classlevel.report lesson.class.csv --seats-csv lesson.class.seats.csv --names runs/names.csv
   ```

   The report adds `lesson.class.seats.png` (seat × time heatmap of attentive share, grey = absent) and prints
   per student: attentive %, `attentive_of_judged` (UNKNOWN, e.g. own laptop, excluded from the denominator),
   head down %, distracted %, unknown %, present %.

Per-student results describe behaviour seen by one camera with simple rules; they are a conversation starter
for the teacher, not a grade.

## Behaviour / participation (per seat)

With `--seats`, the runner also writes `<out>.behaviour.csv`: per seat and window, body-language signals from
the same keypoints (no extra model). People not matched to a seat in the section are left out of all
per-student outputs (they still count in the class-level shares).

**Participation** (hand raising is not used — it is rare in this class): in a processed frame, a student
participates when they **move little** (activity ≤ `--max-activity`, default 0.3) **and** their head faces
**either their own laptop or the front/teacher**. The per-window `participation` is the share of *judged*
frames (facing and activity both known) that meet this; it is empty when nothing could be judged.

| Signal | Definition (per processed frame) |
|---|---|
| **Facing** | `front` = the attention label is attentive (facing the teacher/board); `laptop` = head in profile or down **with a laptop detected near the student**; `other` = turned around, profile without a laptop, or head down without a device (writing on paper, sleeping); `unknown` = head keypoints not usable. Reported as `facing_front_share` / `facing_laptop_share`. |
| **Standing** | Head well above the seat's reference head position from the seat map (unknown without one). |
| **Turned around** | Back view only: the face is visible toward the back camera (turned to people behind, or away from the front). |
| **Posture** | `mean_head_height`: head height above the shoulder line, in body scales (low = slumped / leaning down). |
| **Activity** | Mean keypoint movement between consecutive processed frames of the same seat, in body scales (fidgeting / moving); restarts after the seat was empty. On a still image, detector jitter alone gave ~0.02–0.12, so the 0.3 default sits above that noise floor. |

```powershell
.\.venv\Scripts\python -m attention.classlevel.run --source lesson.mp4 --seats runs/seats.json --view back
.\.venv\Scripts\python -m attention.classlevel.report lesson.class.csv --seats-csv lesson.class.seats.csv `
    --behaviour-csv lesson.class.behaviour.csv --names runs/names.csv
```

The report adds participation %, facing front %, facing laptop %, standing %, turned % and mean activity to
the per-student table, and writes `lesson.class.behaviour.png` (class participation % per window, mean activity
on a second axis with the `--max-activity` threshold drawn). `--debug-video` (own recordings only) shows `F`
(front) / `L` (laptop) / `S` (standing) / `T` (turned) next to each label.

**Limits:** all thresholds are untuned defaults until checked on the self-test. Students sit facing each other
across the tables, so **talking to the person opposite cannot be reliably told apart from looking at one's own
laptop screen** in profile; with a laptop detected both count as `laptop`. The laptop must be **detected near
the student**, or looking at it counts as `other`. **Head down without a device counts as not participating**,
so writing on paper is a known limitation.

## Seating experiment (MBTI)

Purpose: test whether an MBTI-based seat change improves the class atmosphere, using this system as the
measuring tool. **MBTI is self-reported** by students through a friend's MBTI web system; it is **never
inferred from video**. Only consenting students take part, and analysis files use a pseudonymous
`student_id` (no real names).

Protocol:

1. **Baseline (2-3 lessons):** record with the current seating and `--seats`; for each lesson write a
   seating file `seat_id,student_id` (e.g. `A3,s017`).
   **Groups:** a "table" in the analysis is one group of **4-6 students** who sit together (one seat-id
   letter in `seatmap.py`; press `n` to start the next group, ctrl+click to move a seat into the current
   group). A long table of 10 becomes two groups; with ~40 students that is about 8 groups (A-H). The
   seating tool warns about groups outside 4-6.
2. **Seat change:** split the groups into a treatment section (MBTI-based seating) and a control section
   (random seating). `--mode mbti` applies an evidence-graded grouping rubric per table (sources and
   evidence grades: [docs/mbti-grouping-evidence.md](docs/mbti-grouping-evidence.md)):
   1. E/I mix: extraverts are 1/3 to 2/3 of the table (too many extraverts brings more conflict)
   2. at least one F per table (proxy for the team's minimum agreeableness)
   3. at least one J per table (proxy for the team's conscientiousness)
   4. S/N mixed (soft term, weak evidence)

   There is no "compatible type pair" table: no evidence supports one. The tool prints `ok`/`FAIL` per rule
   and a tier for every table (standard v1.0: **1** all rules pass, **2** rules 1-3 pass, **3** rule 1, 2 or 3
   fails = avoid); a layout meets the standard when every table is tier 1 or 2. It also prints a **standard
   score in %** per table and for the whole layout (tier 1 > 88.9%, tier 2 = 88.9%, tier 3 ≤ 77.8%), next to
   the mean for random seating. The % is agreement with the standard, not a predicted success rate. After the seat change, give the groups **structured cooperative tasks** (shared goal,
   individual roles): cooperative structure has far stronger evidence than any personality mix. Generate the
   next layout:

   ```powershell
   .\.venv\Scripts\python -m attention.classlevel.seating --roster students.csv --seats runs/seats.json --section A,B,C,D --mode mbti
   .\.venv\Scripts\python -m attention.classlevel.seating --roster students.csv --seats runs/seats.json --section E,F,G,H --mode random --seed 1
   ```

3. **After (2-3 lessons):** record again the same way.
4. **Compare:** list the lessons in `experiment.json` (paths relative to it):

   ```json
   {"treatment": ["A", "B", "C", "D"], "control": ["E", "F", "G", "H"],
    "sessions": [
      {"seats_csv": "l1.class.seats.csv", "seating_csv": "l1.seating.csv", "phase": "before"},
      {"seats_csv": "l2.class.seats.csv", "seating_csv": "l2.seating.csv", "phase": "before"},
      {"seats_csv": "l3.class.seats.csv", "seating_csv": "l3.seating.csv", "phase": "after"},
      {"seats_csv": "l4.class.seats.csv", "seating_csv": "l4.seating.csv", "phase": "after"}]}
   ```

   ```powershell
   .\.venv\Scripts\python -m attention.classlevel.compare runs/experiment/experiment.json
   ```

   Output: `compare_groups.csv` (per group and phase), `compare_students.csv` (per student, before/after,
   paired difference), `compare.png`, and a printed difference-in-differences on `attentive_of_judged`
   ((treatment after - before) - (control after - before)) with a bootstrap 95% CI over lessons.
5. **Check the standard in this class:** does a higher standard score go with higher attention?

   ```powershell
   .\.venv\Scripts\python -m attention.classlevel.validate runs/experiment/experiment.json --roster students.csv
   .\.venv\Scripts\python -m attention.classlevel.validate runs/experiment/experiment.json --roster students.csv --fit
   ```

   Prints the Spearman correlation between table score and `attentive_of_judged`, a permutation p-value
   (tables compared within the same lesson), and `validate.csv`. Under 15 table-lessons it warns that the
   standard can't be confirmed or rejected; `--fit` (weight tuning, suggestion only) needs at least 30.
   Rotating small work groups (4–6) over lessons, if the teacher allows, gives far more data.

**Preference strength (optional, more accurate):** add `e_pct,s_pct,t_pct,j_pct` to `students.csv`
(0–100 = % preference for E/S/T/J from the MBTI web system, all four or none). Borderline students then
count as uncertain: each table also shows `expected~xx%` and `risk(tier3)=yy%` (chance the table really
fails a main rule), and the seat search minimises that risk. Without the columns the results are unchanged.

Limitations to state in the thesis: changing seats needs the **teacher's OK**; MBTI has limited test-retest
reliability (Pittenger reports about half of people change at least one letter on a 5-week retest), so
students near a cut-off are effectively unknown on that axis; there is **no evidence for pairwise type
compatibility**, and personality-composition effects on team outcomes are **small** in meta-analyses; with only a few lessons per phase the CI is wide (the tool prints a caution with fewer than 2
lessons per phase), and lesson content differs between lessons (the control section is there to absorb that).

## Usage (Stage 1: single-person webcam self-test)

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

The classroom camera sits at the **back** of the room on the back cabinet, so students are seen from the
side and from behind. The close-up webcam results do not transfer to that view, so record realistic footage
of yourself first. Do it alone, in the empty classroom:

1. Put the camera where the real one will go: on top of the back cabinet (~1.8 m), aimed at the front.
   Until the C220 arrives, a phone recording at 1x from the same spot works too. Use at least 1080p so the
   front rows still have enough pixels.
   **Quick back-view check (5 min):** sit in a middle seat and a front seat; in each, spend ~10 s each on:
   looking at the board/teacher, looking at the laptop, head down, using the phone, **standing up, turning
   around** toward the back, and **sitting still vs fidgeting** (for the activity threshold). Note the order, then run
   `.\.venv\Scripts\python -m attention.sideview.demo <video>` to see the keypoints.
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
- `attention/sideview/`: YOLO11 pose keypoints + desk objects (`detect.py`), head features that work in
  profile (`features.py`), per-seat calibrated classifier (`classify.py`), visual check (`demo.py`)
- `attention/classlevel/label.py`: calibration-free per-person label (`ClassThresholds`, `label_person`),
  front or back camera view
- `attention/classlevel/behaviour.py`: per-person behaviour flags (standing, turned around, head
  height), facing target (front / laptop / other) and activity from keypoints
- `attention/classlevel/aggregate.py`: per-frame counts and per-window shares (class, per seat, per-seat
  behaviour), CSV read/write
- `attention/classlevel/run.py`: class-level runner (video file, webcam or `rtsp://` stream)
- `attention/classlevel/report.py`: class-level plot with lesson events; per-student heatmap and table
- `attention/classlevel/seats.py`: seat map (JSON), one-to-one head→seat matching, consenting names CSV
- `attention/classlevel/seatmap.py`: click tool to make the seat map (`--auto` pre-fill)
- `attention/classlevel/roster.py`, `seating.py`: consenting MBTI roster and MBTI-balanced / random seating
- `attention/classlevel/compare.py`: seating experiment, before/after per group and student, DiD + bootstrap CI

## Roadmap

1. **Stage 1** (done): one person, webcam, head pose + eyes, scripted self-test.
2. **Stage 2** (current): class-level atmosphere AND per-student attention (by seat, consenting students
   only) with 1 camera (Tapo C220 on the back cabinet, `--view back`): calibration-free labels from body keypoints,
   per-window shares, per-seat heatmap, per-seat participation (low movement + facing laptop or
   front), standing, turned around, posture, activity, lesson-event report.
3. **Stage 3**: tune the class-level thresholds on self-recorded sessions from the back-cabinet view
   (sit in near/far seats, follow a known schedule), and evaluate on public datasets (SCB-Dataset).
4. **Stage 4**: classroom trial (after teacher/school approval and student consent, with opt-out).
   Align with lesson events, post-lesson report, validate against quizzes or self-reports.
5. **Stage 5**: improve per-student accuracy for volunteers (per-seat calibration from
   `attention/sideview/classify.py`, more cameras if back-row seats are too small), if approved.
6. **Seating experiment**: MBTI-based (self-reported) seat change in treatment tables vs random in control
   tables, measured before/after with `attention.classlevel.compare` (needs the teacher's OK).
7. **Later phase - AI daily summary** (design only): a trustworthy Japanese summary of each lesson from the
   computed numbers (never the video), checked automatically. See `docs/ai-daily-summary.md`.
