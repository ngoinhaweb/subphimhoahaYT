import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from haizflow.pipeline.cleanframe_regions import LocalTracker, extract_mp3, normalize_regions
from haizflow.pipeline.lama_removal import LamaInpainter


def test_regions_and_time_validation():
    region = {"box": [10, 20, 30, 40], "start": 2, "end": 8, "track": True}
    assert normalize_regions([region], 1000, 500, 10) == [
        {"box": (100, 100, 400, 300), "start": 2, "end": 8, "track": True}]
    with pytest.raises(ValueError):
        normalize_regions([{**region, "end": 1}], 1000, 500, 10)


def test_tracker_follows_local_motion_and_rejects_blank():
    rng = np.random.default_rng(3)
    frame = np.zeros((180, 320, 3), dtype=np.uint8)
    logo = rng.integers(0, 255, (24, 32, 3), dtype=np.uint8)
    frame[20:44, 30:62] = logo
    tracker = LocalTracker()
    assert tracker.locate(frame, (30, 20, 62, 44)) == (30, 20, 62, 44)
    moved = np.zeros_like(frame)
    moved[24:48, 36:68] = logo
    assert tracker.locate(moved, (30, 20, 62, 44)) == (36, 24, 68, 48)
    assert tracker.locate(np.zeros_like(frame), (30, 20, 62, 44)) is None


def test_protected_pixels_are_unchanged():
    class Session:
        def get_inputs(self):
            from types import SimpleNamespace
            return [SimpleNamespace(name="image"), SimpleNamespace(name="mask")]
        def run(self, _, inputs):
            return [np.full((1, 3, 512, 512), 123, dtype=np.float32)]
    inpainter = LamaInpainter.__new__(LamaInpainter)
    inpainter.session = Session()
    frame = np.zeros((100, 200, 3), dtype=np.uint8)
    result = inpainter.apply(frame, (50, 30, 100, 50), (70, 30, 90, 50))
    assert np.all(result[30:50, 70:90] == 0)
    assert np.all(result[30:50, 50:70] == 123)


def test_real_mp3_extraction_does_not_overwrite(tmp_path, monkeypatch):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("FFmpeg unavailable")
    source = tmp_path / "clip.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                    "-c:a", "aac", str(source)], check=True)
    monkeypatch.setattr("haizflow.pipeline.cleanframe_regions._binary", lambda _: ffmpeg)
    first = Path(extract_mp3(source))
    original = first.read_bytes()
    second = Path(extract_mp3(source))
    assert first.name == "clip.mp3" and second.name == "clip-1.mp3"
    assert first.read_bytes() == original and second.stat().st_size > 0
