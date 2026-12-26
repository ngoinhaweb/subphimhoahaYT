import json
from types import SimpleNamespace

from haizflow.schemas.editor import EditorDocument, EditorSequence
from haizflow.services import ocr_layers
from haizflow.services.huaha_automation import voice_progress_detail


def test_voice_progress_has_real_counts_and_eta():
    detail, eta = voice_progress_detail(2, 10, 20)
    assert "2/10" in detail and eta is None
    detail, eta = voice_progress_detail(4, 10, 20)
    assert "4/10" in detail and "còn ~0:30" in detail and eta == 30
    assert voice_progress_detail(12, 10, 20)[1] == 0


def test_dynamic_mask_layer_exposes_frame_ranges_and_is_not_baked_twice(tmp_path, monkeypatch):
    from haizflow.services import editor_documents

    path = tmp_path / "masks.json"
    path.write_text(json.dumps({"rate": "25", "masks": [
        {"start_frame": 10, "end_frame": 15, "region": [20, 80, 60, 8]},
        {"start_frame": 20, "end_frame": 22, "region": [30, 78, 40, 12]},
    ]}), encoding="utf-8")
    video = SimpleNamespace(video_id="v", project_type="manual", files={"huaha_masks": str(path)},
                            remove_original_subtitles=True, original_subtitle_removal_mode="blur")
    doc = EditorDocument(video_id="v", sequence=EditorSequence(duration_ms=2000))
    ocr_layers.ensure_primary(doc)
    doc.clips[0].metadata.update(huaha_dynamic=True, blur_strength=200)
    layer = ocr_layers.layers(video, doc)[0]
    assert layer["mask_rate"] == 25 and layer["blur_strength"] == 200
    assert layer["frame_masks"][1]["region"]["height_percent"] == 12
    assert layer["live_blur"]
    monkeypatch.setattr(editor_documents, "load", lambda _: doc)
    assert ocr_layers.render_region(video) is None
