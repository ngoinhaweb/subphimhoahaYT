import numpy as np

from haizflow.pipeline.huaha_detector import expand_subtitle_box
from haizflow.pipeline.huaha_lama_tracking import SubtitleRegionTracker
from haizflow.pipeline.lama_removal import region_box


def test_padded_selection_moves_without_growing(monkeypatch):
    from haizflow.pipeline import huaha_detector
    monkeypatch.setattr(huaha_detector, "detect_region", lambda frame: None)
    rng = np.random.default_rng(42)
    frame = np.zeros((100, 160, 3), dtype=np.uint8)
    frame[60:76, 50:90] = rng.integers(0, 256, (16, 40, 3), dtype=np.uint8)
    padded = region_box(expand_subtitle_box((31.25, 60, 25, 16), 160, 100), 160, 100)
    assert padded == (46, 56, 94, 80)
    tracker = SubtitleRegionTracker()
    assert tracker.locate(frame, padded) == padded
    moved = np.zeros_like(frame)
    moved[63:79, 55:95] = frame[60:76, 50:90]
    assert tracker.locate(moved, padded) == (51, 59, 99, 83)
    assert tracker.locate(np.zeros_like(frame), padded) is None


def test_padding_clips_at_frame_edges():
    box = region_box(expand_subtitle_box((0, 0, 10, 10), 100, 100), 100, 100)
    assert box == (0, 0, 14, 14)
