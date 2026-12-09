# Architecture: TIPI-J web system and the classroom program

Two separate systems with one small, one-way hand-over.

```
Friend's web system (Python, server)                 Classroom laptop (this program, offline)
- TIPI-J form (official wording), consent/opt-out     - camera -> keypoints -> labels (no frames stored)
- real school ID -> pseudonym; real IDs stay here     - class / group / phase results, AI summary
- one-time grouping: imports attention.classlevel     - before/after experiment analysis
  .roster + .seating (no rewrite)                     - lesson history and reports, kept locally
        |  groups.json (once, by file: USB/download)
        +--------------------------------------------> laptop
```

## Roles

| Web system (friend, Python back end) | Classroom laptop (this program) |
|---|---|
| TIPI-J questionnaire (official 小塩研究室 wording) and consent / opt-out | Camera capture over RTSP, keypoints, attention labels |
| Student types their real school ID; the server maps it to a pseudonym (`s017`) | Works only with pseudonyms and group letters |
| Stores trait scores; they never leave the server | Never receives trait scores or probabilities |
| Runs the **one-time** grouping with our library (`roster.py`, `seating.py`) | Seat map (`seatmap.py`): group letters = physical tables |
| Exports `groups.json` once | Class, group and phase results, local history, AI summary (local model) |
| — | Experiment analysis: `compare.py`, `validate.py --groups` |

## Data flow

- **One way, once:** web → laptop, as a file (download, then copy by USB). The laptop never connects to the
  server and the server cannot reach the laptop (it sits on a phone hotspot).
- **Results stay on the laptop.** No lesson result, summary or video is uploaded. Frames are never stored.
- The layout is made **once** (treatment section by the Big Five rules, control section random). There is
  no repeated re-sorting of students by personality.

## `groups.json` contract

```json
{
  "standard": "v1.0",
  "layout_id": "layout-20261215-090000",
  "created": "2026-12-15T09:00:00+00:00",
  "groups": {
    "A": {"section": "treatment", "size": 5, "score": 0.93, "tier": 1, "expected": 0.88, "risk_tier3": 0.12,
          "members": [{"seat": "A1", "student_id": "s017"}, {"seat": "A2", "student_id": "s004"}]},
    "E": {"section": "control", "size": 5, "score": 0.78, "tier": 3, "expected": 0.74, "risk_tier3": 0.41,
          "members": [{"seat": "E1", "student_id": "s022"}]}
  }
}
```

| Field | Meaning |
|---|---|
| `standard` | Grouping standard version (`seating.STANDARD_VERSION`) |
| `layout_id`, `created` | Identify this layout; the history marks where the layout changed |
| group key | Group letter = the seat-map letter of that table group (`seatmap.py`, one letter per group) |
| `section` | `treatment` (Big Five rules) or `control` (random) |
| `size` | Number of members |
| `score` | Agreement with the standard, 0..1 (not a success probability) |
| `tier` | 1 all rules pass, 2 rules 1-3 pass, 3 avoid |
| `expected` | Expected score 0..1, taking TIPI-J measurement error into account |
| `risk_tier3` | Probability the group really fails rule 1, 2 or 3 |
| `members` | Exactly `{seat, student_id}` per member; `student_id` is the pseudonym |

Rules checked by `seating.validate_groups` (used by `write_groups_json` / `load_groups_json`):
every seat's letter equals its group key, no seat or student listed twice, `size` = number of members,
numbers in range, and **no other keys** (so trait data cannot slip in).

**Pseudonyms:** students type their real school ID in the web form. The server replaces it with a
pseudonym before export. The real ID ↔ pseudonym list stays **only on the server**.

## Using the library from the web back end

The grouping code uses only the Python standard library, so the back end installs the repo without the CV
stack (the `cv` extra is for the classroom laptop):

```
pip install "attention @ git+<repo-url>"          # web back end: no dependencies
pip install -e ".[cv,dev]"                         # classroom laptop
```

```python
from attention.classlevel.roster import load_roster
from attention.classlevel.seating import assign, export_groups, write_groups_json

students = load_roster("students.csv")          # student_id (pseudonym), consent, tipi1..tipi10
treat = [s for s in students if s.student_id in treatment_ids]
ctrl = [s for s in students if s.student_id in control_ids]
seats_t = ["A1", "A2", "A3", "A4", "A5", "B1", ...]   # seat ids of groups A-D (from the seat map)
seats_c = ["E1", "E2", ...]                           # seat ids of groups E-H

assignment = {**assign(treat, seats_t, "traits", seed=0), **assign(ctrl, seats_c, "random", seed=1)}
sections = {**{g: "treatment" for g in "ABCD"}, **{g: "control" for g in "EFGH"}}
write_groups_json(export_groups(assignment, students, sections), "groups.json")
```

Load the whole class with one `load_roster` call: "high" on a trait is relative to the class median.
The same is available from the command line (`--groups-out` extends an existing file, so run it once per
section):

```
python -m attention.classlevel.seating --roster students.csv --seats seats.json --section A,B,C,D --mode traits --out t.csv --groups-out groups.json
python -m attention.classlevel.seating --roster students.csv --seats seats.json --section E,F,G,H --mode random --seed 1 --out c.csv --groups-out groups.json
```

## On the laptop

- `experiment.json` can point at the layout instead of listing tables and seating files:
  `{"groups": "groups.json", "sessions": [{"seats_csv": "l1.class.seats.csv", "phase": "before"}, ...]}`.
  Treatment/control come from `section`; seating from `members` (a session's own `seating_csv` wins,
  e.g. for "before" lessons when students sat elsewhere).
- `python -m attention.classlevel.compare experiment.json`: difference-in-differences per section;
  the per-student table is skipped when no seating is known.
- `python -m attention.classlevel.validate experiment.json --groups groups.json`: correlates each group's
  `expected` score with its camera attention. No roster or trait data needed (`--fit` needs `--roster`).
