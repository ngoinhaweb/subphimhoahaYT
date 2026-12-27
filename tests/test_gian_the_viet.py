from types import SimpleNamespace

from haizflow.schemas.video import VideoConfig
from haizflow.services import huaha_automation, ocr_layers, video_store


def test_variant_disables_only_original_subtitle_removal():
    pro = huaha_automation.preset(VideoConfig(), variant="pro")
    vietnamese = huaha_automation.preset(VideoConfig(), variant="gian-the-viet")
    assert pro.remove_original_subtitles
    assert not vietnamese.remove_original_subtitles
    assert vietnamese.model_dump(exclude={"remove_original_subtitles"}) == pro.model_dump(
        exclude={"remove_original_subtitles"})


def test_import_waits_for_start_only_in_vietnamese_variant(monkeypatch):
    from haizflow.desktop.project_import_controller import ProjectImportController

    updates, queued = [], []
    monkeypatch.setattr(video_store, "update_video", lambda *args, **kwargs: updates.append(kwargs))
    controller = ProjectImportController(SimpleNamespace(_enqueue_video=queued.append))
    video = SimpleNamespace(video_id="v")
    controller._finish_huaha_import(video, {"variant": "gian-the-viet"})
    assert not queued
    assert updates[-1]["status"] == "manual_ready"
    assert updates[-1]["manual_target_tool"] == ""
    for variant in ("pro", "autovn"):
        controller._finish_huaha_import(video, {"variant": variant})
        assert updates[-1]["manual_target_tool"] == "huaha"
    assert queued == ["v", "v"]


def test_no_mask_preview_even_if_stale_mask_exists(monkeypatch):
    monkeypatch.setattr(huaha_automation, "project_settings", lambda _: {"variant": "gian-the-viet"})
    video = SimpleNamespace(project_key="p", files={"huaha_masks": "old.json"})
    assert ocr_layers.render_region(video) is None
    assert not huaha_automation.is_pro("p")
    assert huaha_automation.uses_pro_audio("p")
