import numpy as np

from haizflow.pipeline.blur_detector import BlurDetector
from haizflow.pipeline.huaha_blur import blur_frame


def test_blur_only_changes_selected_area():
    rng = np.random.default_rng(7)
    frame = rng.integers(0, 256, (100, 200, 3), dtype=np.uint8)
    assert blur_frame(frame, None) is frame
    result = blur_frame(frame, (30, 70, 40, 10))
    assert np.array_equal(result[:60], frame[:60])
    assert not np.array_equal(result[70:80, 60:140], frame[70:80, 60:140])


def test_detector_does_not_extend_box_when_text_disappears():
    frame = np.zeros((100, 200, 3), dtype=np.uint8)
    calls = []
    detector = BlurDetector(lambda f: calls.append(1) or (20, 70, 50, 5))
    assert detector.detect(frame) == (20, 70, 50, 5)
    assert detector.detect(frame) == (20, 70, 50, 5)
    frame[75:80, 50:150] = 255
    assert detector.detect(frame) == (20, 70, 50, 5)
    assert len(calls) == 2


def test_blank_after_text_does_not_keep_blur():
    frame = np.zeros((100, 200, 3), dtype=np.uint8)
    text = frame.copy()
    text[75:80, 50:150] = 255
    detector = BlurDetector(lambda f: (20, 70, 50, 5) if f.any() else None)
    assert detector.detect(text)
    assert detector.detect(frame) is None
