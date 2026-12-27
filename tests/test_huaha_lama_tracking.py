import numpy as np
from PIL import Image, ImageDraw

from haizflow.pipeline.huaha_lama_inpainting import (
    SubtitleInpainter, VerifiedSubtitleTracker, outlined_text_bounds, subtitle_box, subtitle_mask,
)


def test_outline_is_included_before_four_pixel_padding(monkeypatch):
    from haizflow.pipeline import huaha_detector

    image = Image.new("RGB", (160, 100), (120, 110, 100))
    draw = ImageDraw.Draw(image)
    draw.rectangle((47, 57, 102, 78), fill="black")
    draw.rectangle((50, 60, 99, 75), fill="white")
    monkeypatch.setattr(huaha_detector, "detect_region", lambda _: (31.25, 60, 31.25, 16))
    frame = np.asarray(image)
    assert outlined_text_bounds(frame, (50, 60, 100, 76)) == (47, 57, 103, 79)
    assert subtitle_box(frame) == (43, 53, 107, 83)


def test_tracking_skips_frames_without_detected_text(monkeypatch):
    from haizflow.pipeline import huaha_lama_inpainting as module

    monkeypatch.setattr(module, "subtitle_box", lambda frame, box: box if frame.any() else None)
    tracker = VerifiedSubtitleTracker()
    box = (10, 20, 50, 40)
    assert tracker.locate(np.ones((50, 60, 3), dtype=np.uint8), box) == box
    assert tracker.locate(np.zeros((50, 60, 3), dtype=np.uint8), box) is None


def test_tiled_inpainting_preserves_pixels_outside_mask():
    class Session:
        def run(self, names, inputs):
            return [np.full((1, 3, 512, 512), 100, dtype=np.float32)]

    frame = np.zeros((120, 600, 3), dtype=np.uint8)
    box = (20, 70, 580, 100)
    mask = np.asarray(subtitle_mask((600, 120), [box])) > 0
    result = SubtitleInpainter(Session()).apply(frame, box)
    assert np.all(result[mask] == 100)
    assert np.array_equal(result[~mask], frame[~mask])
