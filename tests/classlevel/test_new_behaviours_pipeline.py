"""New behaviours (2026-12-21) in the pipeline: leaning back, peer, chin on hand, out of seat."""

import pytest

from attention.classifier import State
from attention.classlevel.aggregate import (
    BEHAVIOUR_FIELDS, CSV_FIELDS, FLAGS, SeatBehaviourObs, aggregate_behaviour_windows,
    aggregate_windows, frame_counts, is_judged, participates, read_behaviour_csv, read_csv,
    write_behaviour_csv, write_csv,
)
from attention.classlevel.behaviour import Facing
from attention.classlevel.episodes import (
    LAPTOP_PASSIVE, RESTING, WRITING, PersonFrame, apply_leaning_back, assign_subs,
)
from attention.classlevel.label import ClassThresholds
from attention.classlevel.run import behaviour_marks, format_shares, person_flags, resolve_states

MAX = 0.3
U, A, H = State.UNKNOWN, State.ATTENTIVE, State.HEAD_DOWN


def lean(**kw):
    base = dict(t=0.0, state=U, leaning_back=True, body_activity=0.1)
    base.update(kw)
    return PersonFrame(**base)


# ---------- apply_leaning_back ----------

def test_leaning_back_unknown_becomes_attentive():
    assert apply_leaning_back([lean()], [""], MAX) == [A]
    assert apply_leaning_back([lean(body_activity=None)], [""], MAX) == [A]


@pytest.mark.parametrize("frame,sub", [
    (lean(), RESTING),
    (lean(), LAPTOP_PASSIVE),
    (lean(laptop=True), "laptop_active"),  # on the laptop is neutral (2026-12-24)
    (lean(laptop=True), ""),
    (lean(turned_back=True), ""),
    (lean(out_of_seat=True), ""),
    (lean(body_activity=0.5), ""),  # fidgeting
    (lean(leaning_back=False), ""),
    (lean(leaning_back=None), ""),
])
def test_disengagement_signs_block_leaning_back(frame, sub):
    assert apply_leaning_back([frame], [sub], MAX) == [U]


def test_leaning_back_never_changes_other_states():
    assert apply_leaning_back([lean(state=H)], [""], MAX) == [H]
    assert apply_leaning_back([lean(state=H)], [WRITING], MAX) == [H]
    assert apply_leaning_back([lean(state=State.DISTRACTED)], [""], MAX) == [State.DISTRACTED]


def test_resolve_states_per_key_and_untracked():
    records = [[("A1", lean(t=0.0)), (None, lean(t=0.0, turned_back=True))],
               [("A1", lean(t=0.5, body_activity=0.9)), (None, lean(t=0.5))]]
    subs = [["", ""], ["", ""]]
    assert resolve_states(records, subs, MAX) == [[A, U], [U, A]]


def test_laptop_active_while_leaning_back():
    frames = [PersonFrame(t=i * 0.5, state=U, laptop=True, wrist_on_keyboard=True,
                          hand_activity=0.1, leaning_back=True) for i in range(40)]
    assert set(assign_subs(frames, ClassThresholds())) == {"laptop_active"}


# ---------- participation ----------

def obs(facing=Facing.OTHER, act=0.1, **kw):
    return SeatBehaviourObs(facing, False, kw.pop("turned_back", False), 0.5, act, **kw)


def test_peer_participates_even_when_moving():
    o = obs(act=2.0, peer=True)
    assert is_judged(o) and participates(o, MAX)
    o = obs(Facing.UNKNOWN, act=None, peer=True)  # head not usable, still judged by the flag
    assert is_judged(o) and participates(o, MAX)
    assert not participates(obs(peer=True, sub=RESTING), MAX)


def test_chin_and_leaning_back_participate_when_still():
    assert participates(obs(chin_on_hand=True), MAX)
    assert participates(obs(leaning_back=True), MAX)
    assert not participates(obs(chin_on_hand=True, act=0.5), MAX)
    assert not participates(obs(leaning_back=True, act=0.5), MAX)
    assert not participates(obs(leaning_back=True, turned_back=True), MAX)
    assert not participates(obs(leaning_back=True, sub=LAPTOP_PASSIVE), MAX)
    assert not participates(obs(), MAX)


def test_out_of_seat_never_participates():
    o = obs(Facing.FRONT, out_of_seat=True)
    assert is_judged(o) and not participates(o, MAX)
    assert not participates(obs(Facing.UNKNOWN, act=None, out_of_seat=True, peer=True), MAX)


def test_behaviour_windows_flag_shares_roundtrip(tmp_path):
    seq = [(0.0, {"A1": obs(peer=True, leaning_back=True)}),
           (1.0, {"A1": obs(chin_on_hand=True, leaning_back=False)}),
           (2.0, {"A1": obs(out_of_seat=True)}),
           (3.0, {"A1": obs()})]
    (row,) = aggregate_behaviour_windows(seq, ["A1"], 10, MAX)
    assert row.peer_share == pytest.approx(0.25)
    assert row.chin_share == pytest.approx(0.25)
    assert row.out_of_seat_share == pytest.approx(0.25)
    assert row.leaning_back_share == pytest.approx(0.5)  # among the 2 known values
    assert row.judged == 4 and row.participation == pytest.approx(0.5)
    path = tmp_path / "b.csv"
    write_behaviour_csv([row], path)
    header = path.read_text(encoding="utf-8").splitlines()[0].split(",")
    assert header == list(BEHAVIOUR_FIELDS)
    assert header[-4:] == ["peer_share", "chin_share", "out_of_seat_share", "leaning_back_share"]
    (back,) = read_behaviour_csv(path)
    assert back.peer_share == pytest.approx(0.25)
    assert back.leaning_back_share == pytest.approx(0.5)


def test_old_behaviour_csv_reads_with_defaults(tmp_path):
    old = tmp_path / "old.behaviour.csv"
    old.write_text("start,end,seat,frames,present,judged,participation,facing_front_share,"
                   "facing_laptop_share,standing_share,turned_share,mean_head_height,activity\n"
                   "0,10,A1,20,20,20,0.5,0.5,0.2,0.0,0.0,0.4,0.1\n", encoding="utf-8")
    (r,) = read_behaviour_csv(old)
    assert (r.peer_share, r.chin_share, r.out_of_seat_share, r.leaning_back_share) == (0, 0, 0, 0)


# ---------- class CSV ----------

def test_class_csv_flags_roundtrip(tmp_path):
    frames = [frame_counts(0.0, [A, U], ["", ""],
                           [{"peer": True, "leaning_back": True}, {"chin_on_hand": True}]),
              frame_counts(0.5, [A, U], None, [{"out_of_seat"}, set()])]
    assert frames[0].flags == {"peer": 1, "chin_on_hand": 1, "out_of_seat": 0, "leaning_back": 1}
    (row,) = aggregate_windows(frames, 10)
    assert row.flags == pytest.approx({"peer": 0.25, "chin_on_hand": 0.25, "out_of_seat": 0.25,
                                       "leaning_back": 0.25})
    path = tmp_path / "c.csv"
    write_csv([row], path)
    header = path.read_text(encoding="utf-8").splitlines()[0].split(",")
    assert header == list(CSV_FIELDS) and header[-4:] == list(FLAGS)
    (back,) = read_csv(path)
    assert back.flags == pytest.approx(row.flags)


def test_old_class_csv_flags_none(tmp_path):
    old = tmp_path / "old.class.csv"
    old.write_text("start,end,frames,mean_persons,attentive,head_down,distracted,unknown\n"
                   "0,10,20,3.000,0.5,0.2,0.0,0.3\n", encoding="utf-8")
    (r,) = read_csv(old)
    assert r.flags == {k: None for k in FLAGS}
    assert r.subs["writing"] is None


def test_frame_counts_without_flags():
    f = frame_counts(0.0, [A])
    assert f.flags == {k: 0 for k in FLAGS}


def test_person_flags_and_format_shares():
    pf = PersonFrame(t=0.0, state=U, peer=True, out_of_seat=True, chin_on_hand=None,
                     leaning_back=None)
    assert person_flags(pf) == {"peer": True, "chin_on_hand": False, "out_of_seat": True,
                                "leaning_back": False}
    text = format_shares(frame_counts(0.0, [U, A], None, [person_flags(pf), {}]))
    assert "peer  50%" in text and "out_of_seat  50%" in text
    assert "peer" not in format_shares(frame_counts(0.0, [U]))


# ---------- overlay letters ----------

def test_behaviour_marks_letters():
    o = SeatBehaviourObs(Facing.FRONT, True, True, 0.5, 0.1, peer=True, chin_on_hand=True,
                         out_of_seat=True, leaning_back=True)
    assert behaviour_marks(o) == "FSTPCOB"
    assert behaviour_marks(SeatBehaviourObs(Facing.LAPTOP, None, False, None, None)) == "L"
    assert behaviour_marks(obs(Facing.OTHER, sub=WRITING, leaning_back=False)) == "W"
