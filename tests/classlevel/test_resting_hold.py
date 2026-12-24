"""Resting hold: jitter and short interruptions must not restart the sleep-pose timer."""

from attention.classifier import State
from attention.classlevel.episodes import RESTING, PersonFrame, assign_subs
from attention.classlevel.label import ClassThresholds

TH = ClassThresholds(view="back")


def frames(seconds=40, activity=lambda i: 0.05, asleep=lambda i: True, step=0.5):
    return [PersonFrame(t=i * step, state=State.HEAD_DOWN, sleep_pose=asleep(i), body_activity=activity(i))
            for i in range(int(seconds / step))]


def rests(fs):
    return RESTING in assign_subs(fs, TH)


def test_single_jittery_frames_do_not_restart_the_hold():
    assert rests(frames(activity=lambda i: 0.6 if i % 6 == 0 else 0.05))


def test_constant_movement_is_not_resting():
    assert not rests(frames(activity=lambda i: 0.4))


def test_short_pose_loss_is_tolerated_but_a_long_one_is_not():
    assert rests(frames(asleep=lambda i: not 30 <= i < 38))  # 4 s
    assert not rests(frames(asleep=lambda i: not 30 <= i < 50))  # 10 s: neither side lasts 30 s


def test_short_sleep_pose_is_not_resting():
    assert not rests(frames(seconds=25))
