import json
from types import SimpleNamespace
import numpy as np
from PIL import Image, ImageDraw
from haizflow.pipeline import huaha_pro
from haizflow.services import huaha_automation


def test_padding_is_source_pixels_and_clipped():
    assert huaha_pro.expand_bounds((20, 30, 220, 80), 500, 200) == (16, 26, 224, 84)
    assert huaha_pro.expand_bounds((0, 2, 498, 199), 500, 200) == (0, 0, 500, 200)


def test_white_tint_endpoints_and_strength():
    image = Image.new("RGB", (2, 2), (20, 40, 60))
    assert huaha_pro.tint(image, 0).getpixel((0, 0)) == (20, 40, 60)
    assert huaha_pro.tint(image, 100).getpixel((0, 0)) == (0, 0, 0)
    assert huaha_pro.tint(image, 50).getpixel((0, 0)) == (10, 20, 30)
    assert huaha_pro.tint(image, 100, "#FF0000").getpixel((0, 0)) == (255, 0, 0)


def test_variant_is_explicit(monkeypatch):
    for settings, expected in ((None, False), ({"version": 1}, False),
                               ({"variant": "autovn"}, False), ({"variant": "pro"}, True)):
        monkeypatch.setattr(huaha_automation, "project_settings", lambda _, s=settings: s)
        assert huaha_automation.is_pro("p") is expected


def test_pro_detects_outline_before_padding(monkeypatch):
    from haizflow.pipeline import huaha_detector
    image = Image.new("RGB", (240, 120), (90, 90, 90))
    draw = ImageDraw.Draw(image)
    draw.rectangle((60, 80, 179, 99), fill="black")
    draw.rectangle((63, 83, 176, 96), fill="white")
    monkeypatch.setattr(huaha_detector, "detect_region", lambda _: (25, 65, 50, 20))
    region = huaha_pro.detect_region(np.asarray(image))
    x, y, w, h = region
    assert round(x*240/100) <= 56
    assert round(y*120/100) <= 76
    assert round((x+w)*240/100) >= 184
    assert round((y+h)*120/100) >= 104


def test_menu_and_pro_preview_are_separate():
    from pathlib import Path
    qml = Path(__file__).resolve().parents[1] / "src/haizflow/desktop/qml"
    menu = (qml / "AppMenuBar.qml").read_text(encoding="utf-8")
    assert menu.index('qsTr("Sub phim Hoa Hạ autovn")') < menu.index('qsTr("Sub phim Hoa Hạ Pro")')
    assert "isHoaHaProProject" in (qml / "ManualImageToolPanel.qml").read_text(encoding="utf-8")
    assert "band_opacity" in (qml / "LiveMaskBlur.qml").read_text(encoding="utf-8")
def test_tracker_updates_when_subtitle_grows_moves_or_disappears(monkeypatch):
    from haizflow.pipeline import huaha_pro
    boxes = iter([(10, 80, 20, 5), (10, 78, 40, 10), (30, 70, 40, 10), None])
    monkeypatch.setattr(huaha_pro, "detect_region", lambda _: next(boxes))
    tracker = huaha_pro.SubtitleTracker()
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    assert tracker.locate(frame) == (10, 80, 20, 5)
    assert tracker.locate(frame) == (10, 78, 40, 10)
    assert tracker.locate(frame) == (30, 70, 40, 10)
    assert tracker.locate(frame) is None
    assert tracker.region is None
def test_pro_masks_follow_video_outside_srt_times(tmp_path, monkeypatch):
    from fractions import Fraction
    from haizflow.pipeline import huaha_masks, manual_tools, process_registry, huaha_pro
    from haizflow.services import video_store, subtitle_import

    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    video = SimpleNamespace(video_id="v", project_key="pro", files={})
    monkeypatch.setattr(video_store, "get_video", lambda _: video)
    monkeypatch.setattr(video_store, "get_video_dir", lambda _: str(tmp_path))
    monkeypatch.setattr(video_store, "update_video", lambda _, **kw: video.__dict__.update(kw))
    monkeypatch.setattr(manual_tools, "_video_input", lambda _: str(source))
    monkeypatch.setattr(subtitle_import, "load_segments", lambda _: [])
    monkeypatch.setattr(huaha_automation, "is_pro", lambda _: True)
    monkeypatch.setattr(huaha_masks, "get_video_dimensions", lambda _: (100, 100))
    monkeypatch.setattr(huaha_masks, "_probe", lambda _: Fraction(2))
    monkeypatch.setattr(huaha_masks, "_frames", lambda *_: iter([np.zeros((100, 100, 3), dtype=np.uint8)] * 4))
    monkeypatch.setattr("haizflow.utils.ffmpeg.get_video_duration", lambda _: 2)
    monkeypatch.setattr(process_registry, "check_cancellation", lambda _: None)
    boxes = iter([None, (10, 70, 30, 8), (20, 65, 40, 12), None])
    def pro_frames(frames, _):
        for frame in frames:
            box = next(boxes)
            yield frame, [box] if box else [], "test"
    monkeypatch.setattr(huaha_masks, "_pro_frames", pro_frames)
    payload = json.loads(huaha_masks.prepare_masks("v").read_text(encoding="utf-8"))
    assert [(m["start_frame"], m["end_frame"]) for m in payload["masks"]] == [(1, 2), (2, 3)]
    assert payload["masks"][1]["region"] == [20, 65, 40, 12]
    assert payload["signature"][0] == "pro-color-bands-v2"
