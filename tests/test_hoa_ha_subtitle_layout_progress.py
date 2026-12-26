import json
from fractions import Fraction
from types import SimpleNamespace

import numpy as np

from haizflow.schemas.video import SubtitleStyle, subtitle_style_for_project
from haizflow.schemas.editor import EditorTextStyle
from haizflow.pipeline import render


def test_default_layout_and_spacing_are_relative_and_rendered():
    style = SubtitleStyle()
    assert (style.position_x_percent, style.position_y_percent) == (50, 89)
    assert style.spacing_pixels == 12
    assert style.word_spacing_pixels == 12
    manual = subtitle_style_for_project("manual", style)
    assert manual.position_y_percent == 89
    assert manual.spacing_pixels == 16.8
    ass = render._karaoke_ass_text("Xin chào", 2, manual)
    assert r"\fsp33.6" in ass and r"\fsp16.8" in ass


def test_legacy_default_migrates_but_custom_layout_survives():
    assert SubtitleStyle.model_validate({"position_x_percent": 51, "position_y_percent": 96}).position_y_percent == 89
    custom = SubtitleStyle.model_validate({"position_y_percent": 67, "letter_spacing": 3})
    assert (custom.position_y_percent, custom.letter_spacing_em) == (67, 0)
    legacy = EditorTextStyle.model_validate({"style_id": "subtitle-default", "target_type": "subtitle", "position_y_percent": 80})
    assert (legacy.position_y_percent, legacy.letter_spacing_em) == (89, .2)
    overlay = EditorTextStyle(style_id="watermark", target_type="watermark")
    assert overlay.letter_spacing_em == 0


def test_detected_source_region_does_not_pull_replacement_caption_up():
    region = render.SubtitleRegionLayout(200, 700, 1200, 90)
    style = render._style_for_original_subtitle_region(SubtitleStyle(), region, 1920, 1080)
    assert (style.position_x_percent, style.position_y_percent) == (50, 89)
    custom = SubtitleStyle(position_x_percent=42, position_y_percent=75)
    style = render._style_for_original_subtitle_region(custom, region, 1920, 1080)
    assert (style.position_x_percent, style.position_y_percent) == (42, 75)


def test_masks_report_progress_and_reuse_negative_probes(tmp_path, monkeypatch):
    from haizflow.pipeline import huaha_masks, huaha_detector, manual_tools, process_registry
    from haizflow.services import video_store, subtitle_import
    from haizflow.utils import ffmpeg

    source = tmp_path / "source.mp4"
    source.write_bytes(b"test")
    (tmp_path / "input").mkdir()
    video = SimpleNamespace(files={})
    updates, probes = [], []
    monkeypatch.setattr(video_store, "get_video", lambda _: video)
    monkeypatch.setattr(video_store, "get_video_dir", lambda _: str(tmp_path))
    monkeypatch.setattr(video_store, "update_video", lambda _, **kw: (updates.append(kw), video.files.update(kw.get("files", {}))))
    monkeypatch.setattr(manual_tools, "_video_input", lambda _: str(source))
    monkeypatch.setattr(subtitle_import, "load_segments", lambda _: [{"start": 0, "end": 1}])
    monkeypatch.setattr(huaha_masks, "get_video_dimensions", lambda _: (640, 360))
    monkeypatch.setattr(ffmpeg, "get_video_duration", lambda _: 1)
    monkeypatch.setattr(huaha_masks, "_probe", lambda _: Fraction(24))
    monkeypatch.setattr(huaha_masks, "_frames", lambda *args: iter([np.zeros((360, 640, 3), dtype=np.uint8)] * 24))
    monkeypatch.setattr(process_registry, "check_cancellation", lambda _: None)
    def detect(frame):
        probes.append(1)
        return None if len(probes) == 1 else (30, 80, 40, 5)
    monkeypatch.setattr(huaha_detector, "detect_region", detect)
    monkeypatch.setattr(huaha_masks, "_glyph_signature", lambda *args: np.ones((5, 5), dtype=bool))
    path = huaha_masks.prepare_masks("test")
    assert json.loads(path.read_text())["masks"][0]["start_frame"] == 3
    assert len(probes) < 24  # no repeated inference while a verified region remains unchanged
    assert updates[-1]["progress"] == 100
