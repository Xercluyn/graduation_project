import pytest

from attention.classifier import State
from attention.evaluation import (
    DEFAULT_PROTOCOL,
    Protocol,
    Step,
    attention_share,
    evaluate,
    state_shares,
)

A, D, H = State.ATTENTIVE, State.DISTRACTED, State.HEAD_DOWN


def proto():
    return Protocol([Step("a", A, 10), Step("b", D, 5)], grace=3)


def test_duration():
    assert proto().duration == 15
    assert Protocol(DEFAULT_PROTOCOL).duration == sum(s.seconds for s in DEFAULT_PROTOCOL)


def test_step_at():
    p = proto()
    i, step, remaining = p.step_at(4)
    assert (i, step.expected, remaining) == (0, A, 6)
    i, step, remaining = p.step_at(10)
    assert (i, step.expected, remaining) == (1, D, 5)
    assert p.step_at(15) is None


def test_expected_at_grace_and_end():
    p = proto()
    assert p.expected_at(2.9) is None
    assert p.expected_at(3.0) == A
    assert p.expected_at(11) is None  # grace of second step
    assert p.expected_at(13) == D
    assert p.expected_at(20) is None


def test_evaluate():
    ev = evaluate([(A, A), (A, D), (None, H), (D, D)])
    assert ev.n == 3
    assert ev.accuracy == pytest.approx(2 / 3)
    assert ev.confusion[A][A] == 1 and ev.confusion[A][D] == 1
    assert ev.confusion[D][D] == 1
    assert H not in ev.confusion


def test_evaluate_empty():
    ev = evaluate([(None, A)])
    assert ev.n == 0 and ev.accuracy == 0.0


def test_format_runs():
    text = evaluate([(A, A), (D, H)]).format()
    assert "Accuracy: 50.0%" in text
    assert "attentive" in text and "head_down" in text


def test_state_shares_time_weighted():
    # A lasts 3 s, D lasts 1 s, final H gets the median of gaps [3, 1] -> 3 s
    shares = state_shares([0, 3, 4], [A, D, H])
    assert shares[A] == pytest.approx(3 / 7)
    assert shares[D] == pytest.approx(1 / 7)
    assert shares[H] == pytest.approx(3 / 7)
    assert sum(shares.values()) == pytest.approx(1)


def test_state_shares_empty_and_single():
    assert state_shares([], []) == {}
    assert state_shares([5], [A]) == {A: 1.0}


def test_attention_share():
    assert attention_share([0, 1, 2, 3], [A, A, D, A]) == pytest.approx(0.75)
