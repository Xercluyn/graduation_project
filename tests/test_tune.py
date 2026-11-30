import csv

from attention.classifier import Calibration, State, Thresholds, sidecar_calibration_path
from attention.tune import grid_search, load_session, main, replay

HEADER = ["t", "state", "expected", "yaw", "pitch", "roll", "ear", "eye_closed"]


def write_session(path, rows, calibration=None):
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        w.writerows(rows)
    if calibration:
        calibration.save(sidecar_calibration_path(path))
    return path


def synthetic_rows():
    """Facing screen for 10 s, then looking up ~12 deg (should be distracted) for 10 s."""
    rows = []
    for i in range(200):
        t = i * 0.1
        if t < 10:
            rows.append([f"{t:.1f}", "", "attentive", 0, 0, 0, 0.3, 0.05])
        else:
            rows.append([f"{t:.1f}", "", "distracted", 0, -12, 0, 0.3, 0.05])
    rows.append(["20.0", "", "absent", "", "", "", "", ""])
    return rows


CAL = Calibration(front_yaw=0, front_pitch=0, down_pitch=20, open_ear=0.3)


def test_load_session_parses_rows(tmp_path):
    s = load_session(write_session(tmp_path / "s.csv", synthetic_rows(), CAL))
    assert s.calibration == CAL
    assert len(s.frames) == 201
    t, exp, f = s.frames[0]
    assert exp == State.ATTENTIVE and f.eye_closed == 0.05
    assert s.frames[-1][2] is None


def test_load_session_without_eye_closed_column(tmp_path):
    path = tmp_path / "old.csv"
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER[:-1])
        w.writerow(["0.0", "", "attentive", 0, 0, 0, 0.3])
    cal_path = tmp_path / "cal.json"
    CAL.save(cal_path)
    s = load_session(path, cal_path)
    assert s.frames[0][2].eye_closed is None


def test_grid_search_finds_tighter_pitch_tolerance(tmp_path):
    s = load_session(write_session(tmp_path / "s.csv", synthetic_rows(), CAL))
    assert replay([s], Thresholds()).accuracy < 0.6  # default 20 deg up tolerance misses 12 deg
    best_acc, best = grid_search([s])[0]
    assert best_acc == 1.0
    assert best.pitch_up_tolerance < 12


def test_main_save_and_loso(tmp_path, capsys):
    a = write_session(tmp_path / "a.csv", synthetic_rows(), CAL)
    b = write_session(tmp_path / "b.csv", synthetic_rows(), CAL)
    out = tmp_path / "th.json"
    assert main([str(a), str(b), "--save", str(out)]) == 0
    text = capsys.readouterr().out
    assert "Leave-one-session-out" in text
    assert Thresholds.load(out).pitch_up_tolerance < 12
