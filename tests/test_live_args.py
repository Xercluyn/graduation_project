"""--protocol is nargs='?': a bare flag means 'webcam' and must not swallow the next flag."""
import pytest

from attention.live import parse_args


@pytest.mark.parametrize("argv, protocol, source", [
    ([], None, "0"),
    (["--protocol"], "webcam", "0"),
    (["--record-only", "--protocol", "--source", "1"], "webcam", "1"),
    (["--protocol", "back", "--source", "x"], "back", "x"),
    (["--protocol", "webcam"], "webcam", "0"),
])
def test_protocol_arg(argv, protocol, source):
    args = parse_args(argv)
    assert args.protocol == protocol
    assert args.source == source


def test_protocol_rejects_unknown():
    with pytest.raises(SystemExit):
        parse_args(["--protocol", "side"])
