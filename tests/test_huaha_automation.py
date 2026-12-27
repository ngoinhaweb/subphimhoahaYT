from types import SimpleNamespace
from fractions import Fraction
import json

import pytest

from haizflow.pipeline.huaha_masks import match_region
from haizflow.schemas.video import VideoConfig
from haizflow.services.huaha_automation import discover, preset


def test_discover_requires_unambiguous_inputs(tmp_path):
    (tmp_path / "film.mp4").touch()
    (tmp_path / "film.srt").touch()
    assert [p.name for p in discover(tmp_path)] == ["film.mp4", "film.srt"]
    (tmp_path / "other.srt").touch()
    with pytest.raises(ValueError):
        discover(tmp_path)


def test_preset_uses_requested_voice_and_watermark():
    config = preset(VideoConfig())
    assert config.tts_provider == "vieneu-gpu"
    assert config.speaker_mode == "multiple"
    assert config.original_subtitle_removal_mode == "blur"
    assert config.watermark_text == "thuvientruyentranh.com"
    assert config.watermark_scale_percent == 145
    assert config.watermark_opacity_percent == 20
    assert config.subtitle_style.position_y_percent == 92
    assert config.subtitle_style.letter_spacing == 1
    assert config.subtitle_style.word_spacing == .5
    assert config.subtitle_style.spacing_pixels == 1
    assert config.subtitle_style.word_spacing_pixels == .5
    assert config.subtitle_layout_override
    assert VideoConfig().subtitle_style.position_y_percent == 89


def test_mask_requires_matching_visible_text_and_covers_two_lines():
    output = SimpleNamespace(
        boxes=[[(20, 70), (80, 70), (80, 76), (20, 76)],
               [(30, 78), (70, 78), (70, 84), (30, 84)],
               [(20, 20), (80, 20), (80, 25), (20, 25)]],
        txts=["你好朋友", "今天见", "广告牌"], scores=[.99, .99, .99])
    region = match_region(output, "你好朋友今天见", 100, 100)
    assert region is not None
    assert region[1] >= 65 and region[1] + region[3] >= 84
    assert match_region(output, "另外一句话", 100, 100) is None
    assert match_region(SimpleNamespace(boxes=None, txts=None, scores=None), "你好", 100, 100) is None


def test_masks_never_extend_into_frames_without_matching_subtitle(tmp_path, monkeypatch):
    import numpy as np
    from haizflow.pipeline import huaha_masks, huaha_detector, manual_tools, process_registry
    from haizflow.services import video_store, subtitle_import

    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    video = SimpleNamespace(video_id="v", files={})
    monkeypatch.setattr(video_store, "get_video", lambda _: video)
    monkeypatch.setattr(video_store, "get_video_dir", lambda _: str(tmp_path))
    monkeypatch.setattr(video_store, "update_video", lambda _, **kw: video.__dict__.update(kw))
    monkeypatch.setattr(manual_tools, "_video_input", lambda _: str(source))
    monkeypatch.setattr(subtitle_import, "load_segments",
                        lambda _: [{"start": 0, "end": 2, "text": "你好朋友"}])
    monkeypatch.setattr(huaha_masks, "get_video_dimensions", lambda _: (100, 100))
    monkeypatch.setattr(huaha_masks, "_probe", lambda _: Fraction(2))
    monkeypatch.setattr(huaha_masks, "_frames", lambda *_: iter([np.zeros((100, 100, 3), dtype=np.uint8)] * 5))
    visible = (20, 70, 60, 6)
    results = iter([visible, None, visible, visible])
    monkeypatch.setattr(huaha_detector, "detect_region", lambda _: next(results))
    monkeypatch.setattr(process_registry, "check_cancellation", lambda _: None)
    masks = json.loads(huaha_masks.prepare_masks("v").read_text())["masks"]
    assert [(m["start_frame"], m["end_frame"]) for m in masks] == [(0, 1), (2, 4)]


@pytest.mark.parametrize("variant", ["autovn", "pro", "gian-the-viet"])
def test_workflow_orders_audio_and_exports(tmp_path, monkeypatch, variant):
    from haizflow.services import huaha_automation as workflow, video_store, subtitle_import, editor_documents
    from haizflow.pipeline import manual_tools, huaha_masks, process_registry

    (tmp_path / "input").mkdir()
    (tmp_path / "input" / "source-audio.mp3").write_bytes(b"audio")
    final = tmp_path / "render.mp4"
    final.write_bytes(b"video")
    video = SimpleNamespace(video_id="v", project_key="p", status="manual_ready",
                            files={"final_video": str(final)})
    monkeypatch.setattr(video_store, "get_video", lambda _: video)
    monkeypatch.setattr(video_store, "get_video_dir", lambda _: str(tmp_path))
    monkeypatch.setattr(video_store, "update_video", lambda _, **kw: video.__dict__.update(kw))
    monkeypatch.setattr(video_store, "log_to_video", lambda *a, **kw: None)
    monkeypatch.setattr(workflow, "project_settings", lambda _: {
        "variant": variant, "video": str(tmp_path / "film.mp4"), "subtitle": str(tmp_path / "sub.srt"), "output_directory": str(tmp_path)})
    monkeypatch.setattr(manual_tools, "_video_input", lambda _: "film.mp4")
    monkeypatch.setattr(subtitle_import, "has_import", lambda _: True)
    monkeypatch.setattr(subtitle_import, "load_segments", lambda _: [{"text": "你好"}])
    monkeypatch.setattr(subtitle_import, "detect_language", lambda _: "vi")
    monkeypatch.setattr(workflow, "_import_subtitle_if_needed", lambda *a: True)
    monkeypatch.setattr(workflow, "migrate_layout", lambda _: None)
    monkeypatch.setattr(workflow, "publish_mask_layer", lambda *a: None)
    monkeypatch.setattr(process_registry, "check_cancellation", lambda _: None)
    calls = []
    monkeypatch.setattr(manual_tools, "run_manual_tool_sync", lambda _, tool, **kw: calls.append(tool))
    monkeypatch.setattr(huaha_masks, "prepare_masks", lambda _: calls.append("masks"))
    monkeypatch.setattr(editor_documents, "replace_separated_source_audio_layer", lambda _: None)
    monkeypatch.setattr(workflow, "add_separated_bed", lambda _: calls.append("bed"))
    monkeypatch.setattr(workflow, "configure_pro_audio", lambda *_: calls.append("pro-audio"))
    workflow.run("v")
    expected = {
        "pro": ["masks", "separation", "pro-audio", "voice", "audio", "export"],
        "autovn": ["masks", "separation", "voice", "bed", "audio", "export"],
        "gian-the-viet": ["separation", "pro-audio", "voice", "audio", "export"],
    }[variant]
    assert calls == expected
    assert (tmp_path / "film-HoaHa.mp4").read_bytes() == b"video"
