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

1. Put the camera on a **2.4 GHz** network with the Tapo app. Two options:
   - **Classroom Wi-Fi** (in use since 2026-12-14): it accepts the C220 (plain password network, 2.4 GHz)
     and the laptop can reach the camera on it. Others on that network can find the camera too, and the
     camera is shared with other users of the room, so ask the school before relying on it.
   - **Phone hotspot** in 2.4 GHz mode (iPhone: "Maximize Compatibility"; Android: band 2.4 GHz), if the
     school network is not allowed or blocks device-to-device traffic. Keep the hotspot name/password fixed.
2. In the Tapo app: Camera settings → Advanced → **Camera Account**, set a username and password (for RTSP).
   Use letters and digits only: `@` or `:` in the password break the `rtsp://` URL. Never commit them.
3. Connect the laptop to the **same** network and find the camera IP in the app (Device info). The IP can
   change after a restart on a school network, so check it before each session. Then, in PowerShell:
   ```powershell
   Test-NetConnection <camera-ip> -Port 554     # TcpTestSucceeded : True = the laptop can reach the stream
   ```
   and check the stream in VLC: `rtsp://user:pass@<camera-ip>:554/stream1` (full resolution; `stream2` is
   low resolution). Verified on 2026-12-14: `stream1` gives **2560×1440 at 15 fps** through OpenCV.
4. Before each session, check the aim and the IP in the Tapo app (other people use the same camera). While
   students who have not consented are in the room, keep the camera pointed away and run nothing.
   Other people with the camera login can watch the live view, so the consent form must say so.

Run the commands below in a **PowerShell window**. A `!` line in Claude Code runs Bash, which drops the
backslashes in `.\.venv\Scripts\python`; there, write `./.venv/Scripts/python` instead.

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
`start,end,frames,mean_persons`, the four shares, and four **sub-label** shares (below). The events file is
plain `t_seconds,label` lines that you type yourself, e.g. `600,exercise start`.

**Sub-labels** (columns `writing`, `resting` are parts of `head_down`; `laptop_active`, `laptop_passive` are
parts of `unknown`; reading is not separated for now):

| Sub-label | Rule (all thresholds in `ClassThresholds`, untuned defaults) |
|---|---|
| `writing` | Head down AND a **book/notebook** detected at the student (the book wins over a laptop/phone), OR, with no device, the **hand proxy**: a wrist below the shoulder line within `writing_wrist_dx`=1.0 body scales of the head. When the student is followed over time, the hand proxy also needs steady wrist motion (`writing_motion_min`=0.12 to `writing_motion_max`=0.3 body scales per sampled frame). The detector has no pen/pencil class, and pens are a few pixels wide at 5-10 m. |
| `resting` | Head down, not writing, in an episode that holds the **sleep pose** (back view: ears at/below the shoulder line, `sleep_ear_rise`=0.0; front view: `sleep_head_height`=0.3 head sizes; body activity ≤ `sleep_max_activity`=0.1) for `sleep_pose_seconds`=30, OR lasts `rest_minutes`=7 in total. Gaps up to `rest_gap_seconds`=20 do not break an episode, and the **whole episode** is relabelled. |
| `laptop_active` | Laptop time (UNKNOWN with a laptop): a wrist in the laptop's keyboard area (`keyboard_margin`=0.5), hand motion ≥ `laptop_hand_motion_min`=0.05 there within the last `active_window_seconds`=10, and not leaning back. |
| `laptop_passive` | Laptop time, not active, hands away from the keyboard or still, and not leaning in (head height ≥ `lean_back_head_height`=0.6 body scales, or unknown), for `passive_minutes`=2. |

The time-based rules follow each person **per seat** with `--seats`, otherwise with an in-memory tracker
(nearest head to the previous frame); tracker ids are never written. **Screen content is never analysed:**
`laptop_active` / `laptop_passive` mean hands-on vs hands-off, not on-task vs off-task. Games played with the
keyboard/mouse look active, and a video watched while leaning in looks active.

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
participates when they **move little** (body activity ≤ `--max-activity`, default 0.3) **and** their head
faces **either their own laptop or the front/teacher**, **or they are writing**. Resting and
`laptop_passive` never count. The per-window `participation` is the share of *judged*
frames (facing and activity both known) that meet this; it is empty when nothing could be judged.

| Signal | Definition (per processed frame) |
|---|---|
| **Facing** | `front` = the attention label is attentive (facing the teacher/board); `laptop` = head in profile or down **with a laptop detected near the student**; `other` = turned around, profile without a laptop, or head down without a device (writing on paper, sleeping); `unknown` = head keypoints not usable. Reported as `facing_front_share` / `facing_laptop_share`. |
| **Standing** | Head well above the seat's reference head position from the seat map (unknown without one). |
| **Turned around** | Back view only: the face is visible toward the back camera (turned to people behind, or away from the front). |
| **Posture** | `mean_head_height`: head height above the shoulder line, in body scales (low = slumped / leaning down). |
| **Activity** | Mean **head + shoulder** movement between consecutive processed frames of the same seat, in body scales (fidgeting / moving); restarts after the seat was empty. Wrists are excluded so typing and writing do not count as fidgeting (`body_activity`; `hand_activity` = wrist movement, both in the behaviour CSV). On a still image, detector jitter alone gave ~0.02–0.12, so the 0.3 default sits above that noise floor. |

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
the student**, or looking at it counts as `other`. Head down without a device counts as participating only
when it is recognised as **writing** (book/notebook, or the hand on the desk under the head).

**Per group:** with `--seats` the runner also writes `<out>.groups.csv`, one row per group (seat letter: A1,
A2 → A) and window: `start,end,group,frames,present,attentive,head_down,writing,resting,unknown,
laptop_active,laptop_passive,attentive_of_judged,participation` (`present` = occupied member-frames, shares
among them).

## Lesson phases, history and the daily summary

Everything here runs on the laptop from the CSVs above; nothing is uploaded.

**Per-phase report.** With an events file, the report also splits the lesson into phases: each event starts a
phase that lasts until the next one, and the time before the first event is the phase `start`. It prints a
table and writes `<lesson>.class.phases.csv` (duration-weighted shares, sub-labels and, with
`--behaviour-csv`, participation per phase).

```powershell
.\.venv\Scripts\python -m attention.classlevel.report lesson.class.csv --events lesson.class.events.csv
```

**Local history.** `run` adds every lesson to `runs/history/history.csv` (one row per lesson: date, ISO week,
coverage, overall shares, participation, attentive share per phase, seating `layout_id` from `--groups`, a
hash of the `--thresholds` file). Running the same lesson again replaces its row. Skip it with
`--no-history`; add or redo a lesson by hand with `history add`. `history trend` plots the shares per lesson
and per week, with a marker where the layout or the thresholds changed (retuned thresholds shift the
numbers, so a jump at that marker is not a change in the class).

```powershell
.\.venv\Scripts\python -m attention.classlevel.history add lesson.class.csv --date 2026-12-14 --groups groups.json
.\.venv\Scripts\python -m attention.classlevel.history trend
```

**Daily summary (Japanese).** `summary` builds a fact sheet from the lesson's CSVs (sibling `.groups.csv`,
`.behaviour.csv`, `.events.csv` and the history are picked up automatically), turns it into a one-sentence
headline plus fixed Japanese sentences in short paragraphs (the template, always faithful), and optionally
lets a **local** model reorganise it: its own headline, then 2-4 short paragraphs, merging and reordering
sentences. The rewrite is accepted only if every number and group letter comes from the template, rise/fall
words match each change, it has no causal wording (ので, ため, 原因, 影響, ...) and no evaluative words (良好,
悪い, 問題, ...), every phase label and caveat is kept, no finding is missing and the first line is a
one-sentence headline; otherwise the model gets one retry with the reasons, then the template is used. With
lesson events, the "biggest drop" is measured only inside a phase (time bins restart at each phase start),
so the expected change when, e.g., group work starts is not reported as a drop. Output:
`<lesson>.class.summary.md` (labelled "AI-written, numbers verified" or "template", the headline in bold,
the paragraphs, then a numbers table) and `<lesson>.class.summary.json` (facts, checks, model). Japanese
prints correctly in Git Bash and PowerShell (the tools switch the console to UTF-8). Only numbers, your event labels and group letters reach the model; no names or IDs.
Pass `--tuned` once the thresholds are tuned (otherwise the summary says they are untuned defaults).

```powershell
.\.venv\Scripts\python -m attention.classlevel.summary lesson.class.csv                       # template only
.\.venv\Scripts\python -m attention.classlevel.summary lesson.class.csv --backend local --model qwen3:8b
```

The template is the default and the recommended output. In a first test on a synthetic 90-minute lesson,
Qwen3 8B passed the checks only after one retry (the first try left out a number), took 122 s on the CPU,
wrote a less informative headline and repeated one phase figure; the checks catch wrong facts, not clumsy
wording. Use `--backend local` to compare models (e.g. a 14B model later), not as the everyday summary.

**Ollama setup (free, offline after the download):**

```powershell
winget install Ollama.Ollama
ollama pull qwen3:8b
ollama run qwen3:8b "こんにちは"   # quick test; then check where it runs:
ollama ps                          # PROCESSOR column: GPU (Intel Arc via Vulkan) or CPU
```

Use only local model tags: tags ending in `-cloud` run on Ollama's servers. The server listens on
`127.0.0.1:11434` only. Design and evaluation plan: [docs/ai-daily-summary.md](docs/ai-daily-summary.md).

## Seating experiment (Big Five / TIPI-J)

Purpose: test whether a personality-based seat change improves the class atmosphere, using this system as the
measuring tool. Personality is **self-reported** on the free Big Five questionnaire **TIPI-J** (Japanese Ten
Item Personality Inventory, 小塩・阿部・カトローニ 2012; 10 items, 1–7); it is **never inferred from video**.
Only consenting students take part, and analysis files use a pseudonymous `student_id` (no real names).
TIPI-J is free for research use (cite 小塩ほか 2012; terms in [docs/grouping-evidence.md](docs/grouping-evidence.md)).
Students never see each other's scores, and no type names or labels are shown.

Roster `students.csv`: `student_id,consent` plus **either** the five trait scores
`extraversion,agreeableness,conscientiousness,neuroticism,openness` (each 2–14) **or** the ten raw answers
`tipi1..tipi10` (each 1–7), which the tool scores itself (each trait = positive item + (8 − reversed item):
E = 1 + (8−6), A = 7 + (8−2), C = 3 + (8−8), N = 4 + (8−9), O = 5 + (8−10)). Use the official TIPI-J item
wording and answer labels verbatim from the official form
(https://oshio.w.waseda.jp/wp-content/uploads/2024/04/TIPI-J.pdf). Only rows with consent are kept. "High" on a trait means above the median of the
consenting students (class-relative). Neuroticism is stored but not used.

Protocol:

1. **Baseline (2-3 lessons):** record with the current seating and `--seats`; for each lesson write a
   seating file `seat_id,student_id` (e.g. `A3,s017`).
   **Groups:** a "table" in the analysis is one group of **4-6 students** who sit together (one seat-id
   letter in `seatmap.py`; press `n` to start the next group, ctrl+click to move a seat into the current
   group). A long table of 10 becomes two groups; with ~40 students that is about 8 groups (A-H). The
   seating tool warns about groups outside 4-6.
2. **Seat change:** split the groups into a treatment section (trait-based seating) and a control section
   (random seating). `--mode traits` applies an evidence-graded grouping rubric per table (sources and
   evidence grades: [docs/grouping-evidence.md](docs/grouping-evidence.md)):
   1. `e_mix`: high-extraversion members are 1/3 to 2/3 of the table (too many extraverts hurts task focus;
      Barry & Stewart 1997)
   2. `has_high_A`: at least one high-agreeableness member (team minimum agreeableness; Bell 2007)
   3. `has_high_C`: at least one high-conscientiousness member (team conscientiousness; Bell 2007)
   4. `o_mix`: openness mixed (soft term, weak evidence)

   These are the traits the underlying studies measured. There is no "compatible pair" table: no evidence supports one. The tool prints `ok`/`FAIL` per rule
   and a tier for every table (standard v1.0: **1** all rules pass, **2** rules 1-3 pass, **3** rule 1, 2 or 3
   fails = avoid); a layout meets the standard when every table is tier 1 or 2. It also prints a **standard
   score in %** per table and for the whole layout (tier 1 > 88.9%, tier 2 = 88.9%, tier 3 ≤ 77.8%), next to
   the mean for random seating. The % is agreement with the standard, not a predicted success rate. After the seat change, give the groups **structured cooperative tasks** (shared goal,
   individual roles): cooperative structure has far stronger evidence than any personality mix. Generate the
   next layout:

   ```powershell
   .\.venv\Scripts\python -m attention.classlevel.seating --roster students.csv --seats runs/seats.json --section A,B,C,D --mode traits --seed 0 --out runs/seating_next.csv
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

**Measurement uncertainty:** a 2-item scale is noisy, so each student gets a probability of being high on
each trait, P(high) = Φ((score − class median) / SEM_trait), where SEM_trait = SD × √(1 − test-retest r)
from the official TIPI-J paper (0.99–1.45 points; `NORMS` / `SEM` in `roster.py`); a student exactly at the
median gets 0.5. Each table also shows `expected~xx%` (expected standard score) and
`risk(tier3)=yy%` (chance the table really fails a main rule), computed with a Poisson-binomial model that
assumes independence, and the seat search minimises that risk.

Limitations to state in the thesis: changing seats needs the **teacher's OK**; TIPI-J has only two items per
trait, so its reliability is low and students near the class median are effectively unknown on that trait;
"high" is relative to the class median, so it depends on who is in the class; the probabilities assume
independence; there is **no evidence for pairwise personality compatibility**, and personality-composition effects on team outcomes are **small** in meta-analyses; with only a few lessons per phase the CI is wide (the tool prints a caution with fewer than 2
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
   Record from the C220's `stream1` (2560×1440); a phone recording at 1x (at least 1080p) from the same spot
   is the fallback. The session video **is saved**, so only you may be in view.
   **Quick back-view check (5 min):** sit in a middle seat and a front seat; in each, spend ~10 s each on:
   looking at the board/teacher, looking at the laptop, head down, using the phone, **standing up, turning
   around** toward the back, and **sitting still vs fidgeting** (for the activity threshold). For the
   sub-labels add: **writing on paper** (10 s, notebook on the desk), **head on the arms** (60 s, the sleep
   pose), **typing** on the laptop (20 s), and **hands off the keyboard, leaning back, watching the screen**
   (2+ min, for `laptop_passive`). Note the order, then run
   `.\.venv\Scripts\python -m attention.sideview.demo <video>` to see the keypoints.
2. Sit at a seat, and run one session per seat (2–3 seats: near, middle, far/back):

   ```powershell
   # the C220 (camera login and IP from the Tapo app)
   .\.venv\Scripts\python -m attention.live --record-only --protocol --source rtsp://user:pass@<camera-ip>:554/stream1 --start-delay 15
   # fallback: a USB/phone camera as device 1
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
- `attention/classlevel/episodes.py`: time-based sub-labels per person (writing motion check, resting,
  laptop active/passive)
- `attention/classlevel/aggregate.py`: per-frame counts and per-window shares (class, per seat, per group,
  per-seat behaviour), CSV read/write
- `attention/classlevel/run.py`: class-level runner (video file, webcam or `rtsp://` stream)
- `attention/classlevel/report.py`: class-level plot with lesson events, per-phase table; per-student heatmap and table
- `attention/classlevel/history.py`: local lesson history (one row per lesson) and trend plot
- `attention/classlevel/summary.py`: fact sheet, Japanese template, local Ollama rewrite with checks and fallback
- `attention/classlevel/seats.py`: seat map (JSON), one-to-one head→seat matching, consenting names CSV
- `attention/classlevel/seatmap.py`: click tool to make the seat map (`--auto` pre-fill)
- `attention/classlevel/roster.py`, `seating.py`: consenting TIPI-J (Big Five) roster and trait-balanced / random seating
- `attention/classlevel/compare.py`: seating experiment, before/after per group and student, DiD + bootstrap CI

## Roadmap

1. **Stage 1** (done): one person, webcam, head pose + eyes, scripted self-test.
2. **Stage 2** (current): class-level atmosphere AND per-student attention (by seat, consenting students
   only) with 1 camera (Tapo C220 on the back cabinet, `--view back`): calibration-free labels from body keypoints,
   per-window shares, per-seat heatmap, per-seat participation (low movement + facing laptop or
   front), standing, turned around, posture, activity, lesson-event report.
3. **Stage 3** (next; the C220 is set up and its stream verified, 2026-12-14): tune the class-level thresholds on self-recorded sessions from the back-cabinet view
   (sit in near/far seats, follow a known schedule), and evaluate on public datasets (SCB-Dataset).
4. **Stage 4**: classroom trial (after teacher/school approval and student consent, with opt-out).
   Align with lesson events, post-lesson report, validate against quizzes or self-reports.
5. **Stage 5**: improve per-student accuracy for volunteers (per-seat calibration from
   `attention/sideview/classify.py`, more cameras if back-row seats are too small), if approved.
6. **Seating experiment**: Big Five (TIPI-J, self-reported) seat change in treatment tables vs random in control
   tables, measured before/after with `attention.classlevel.compare` (needs the teacher's OK).
7. **AI daily summary** (implemented, local only): a trustworthy Japanese summary of each lesson from the
   computed numbers (never the video), checked automatically, with a template fallback. See
   `docs/ai-daily-summary.md`; the model comparison for the thesis is still to do.
