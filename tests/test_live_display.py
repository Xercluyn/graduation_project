import numpy as np

from attention.live import DISPLAY_MAX_WIDTH, fit_for_display, put_lines


def test_small_frame_is_shown_unchanged():
    frame = np.zeros((720, 1280, 3), np.uint8)
    assert fit_for_display(frame) is frame


def test_ip_camera_frame_is_scaled_to_fit_whole_view():
    frame = np.zeros((1440, 2560, 3), np.uint8)  # Tapo C220 stream1
    shown = fit_for_display(frame)
    assert shown.shape == (720, DISPLAY_MAX_WIDTH, 3)  # whole field of view, same aspect


def test_text_on_large_frame_matches_small_frame_after_fit():
    small = np.zeros((720, 1280, 3), np.uint8)
    large = np.zeros((1440, 2560, 3), np.uint8)
    for f in (small, large):
        put_lines(f, ["Step 1/9: look at the board"], origin=(10, f.shape[0] - 50))
        put_lines(f, ["q = quit"], origin=(f.shape[1] - 120, 25), scale=0.5)
    shown = fit_for_display(large)
    ys_small, xs_small = np.nonzero(small.any(axis=2))
    ys_shown, xs_shown = np.nonzero(shown.any(axis=2))
    # same text area (within a few pixels): bottom line near the bottom, "q = quit" top right
    for a, b in ((ys_small.min(), ys_shown.min()), (ys_small.max(), ys_shown.max()),
                 (xs_small.min(), xs_shown.min()), (xs_small.max(), xs_shown.max())):
        assert abs(int(a) - int(b)) <= 4
