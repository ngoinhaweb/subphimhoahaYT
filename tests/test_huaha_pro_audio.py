from types import SimpleNamespace
import shutil
import subprocess

import pytest

from haizflow.schemas.editor import EditorAsset, EditorClip, EditorDocument, EditorSequence, EditorTrack
from haizflow.services import editor_documents, huaha_automation, manual_media_layers, video_store


def test_discover_mp3_is_case_insensitive_and_sorted(tmp_path):
    (tmp_path / "video.mp4").touch()
    (tmp_path / "z.mp3").touch()
    (tmp_path / "A.MP3").touch()
    (tmp_path / "0.wav").touch()
    (tmp_path / "0.mp3").mkdir()
    assert huaha_automation.discover_pro_mp3(tmp_path / "video.mp4").name == "A.MP3"


@pytest.fixture
def pro_setup(tmp_path, monkeypatch):
    from haizflow.pipeline import manual_tools

    video = SimpleNamespace(video_id="v", project_key="p")
    settings = {"variant": "pro", "video": str(tmp_path / "video.mp4")}
    doc = EditorDocument(video_id="v", sequence=EditorSequence(duration_ms=10000),
        tracks=[EditorTrack(track_id="source-audio", kind="source_audio", name="Source", order=40),
                EditorTrack(track_id="manual-audio-huaha", kind="music", name="Old", order=60),
                EditorTrack(track_id="manual-audio-user", kind="music", name="User", order=61)],
        assets=[EditorAsset(asset_id="source", kind="video", path="source.mp4"),
                EditorAsset(asset_id="huaha-bed", kind="audio", path="old.mp3"),
                EditorAsset(asset_id="user", kind="audio", path="user.mp3")],
        clips=[EditorClip(clip_id="source-audio-1", track_id="source-audio", kind="audio", asset_id="source", duration_ms=10000),
               EditorClip(clip_id="huaha-bed-1", track_id="manual-audio-huaha", kind="audio", asset_id="huaha-bed", duration_ms=10000),
               EditorClip(clip_id="user", track_id="manual-audio-user", kind="audio", asset_id="user", duration_ms=10000)])
    imports = []
    monkeypatch.setattr(huaha_automation, "project_settings", lambda _: settings)
    monkeypatch.setattr(manual_tools, "_separated_background", lambda _: {"resolved_outputs": {"no_vocals": "bed.wav"}})
    def mutate(_, callback):
        before = doc.model_dump()
        callback(doc)
        return doc, before, doc.model_dump()
    monkeypatch.setattr(editor_documents, "mutate", mutate)
    def import_media(video_id, path, kind):
        imports.append(path)
        return EditorAsset(asset_id="imported", kind=kind, name=path.stem, path=str(path), duration_ms=12000), True
    monkeypatch.setattr(manual_media_layers, "import_media", import_media)
    monkeypatch.setattr(video_store, "log_to_video", lambda *args: None)
    return video, settings, doc, imports


@pytest.mark.parametrize("variant", ["pro", "gian-the-viet"])
def test_pro_audio_preserves_user_layers_and_is_idempotent(tmp_path, pro_setup, variant):
    video, settings, doc, imports = pro_setup
    settings["variant"] = variant
    (tmp_path / "music.MP3").touch()
    huaha_automation.configure_pro_audio(video, settings)
    assert doc.huaha_pro_source_removed and doc.huaha_pro_audio_initialized
    assert not any(c.clip_id in {"source-audio-1", "huaha-bed-1"} for c in doc.clips)
    assert any(c.clip_id == "user" for c in doc.clips)
    clip = next(c for c in doc.clips if c.asset_id == "imported")
    assert (clip.volume_percent, clip.loop, clip.duration_ms) == (30, False, 10000)
    assert clip.metadata["duck_with_voice"] and doc.audio_ducking_enabled
    assert doc.audio_ducking_reduction_db == -12
    clip.volume_percent = 55
    huaha_automation.configure_pro_audio(video, settings)
    assert len(imports) == 1 and clip.volume_percent == 55


def test_missing_mp3_can_resume_without_recreating_source(tmp_path, pro_setup):
    video, settings, doc, imports = pro_setup
    with pytest.raises(ValueError, match="Không tìm thấy MP3"):
        huaha_automation.configure_pro_audio(video, settings)
    assert doc.huaha_pro_source_removed and not doc.huaha_pro_audio_initialized
    assert not any(t.track_id == "source-audio" for t in doc.tracks)
    (tmp_path / "another.mp3").touch()
    huaha_automation.configure_pro_audio(video, settings)
    assert len(imports) == 1 and doc.huaha_pro_audio_initialized


def test_non_pro_is_untouched(pro_setup):
    video, settings, doc, imports = pro_setup
    before = doc.model_dump()
    huaha_automation.configure_pro_audio(video, {**settings, "variant": "autovn"})
    assert doc.model_dump() == before and not imports


def test_removed_source_stays_removed_after_document_reload(monkeypatch):
    video = SimpleNamespace(video_id="v", files={})
    doc = EditorDocument(video_id="v", sequence=EditorSequence(duration_ms=10000),
                         huaha_pro_source_removed=True)
    doc = EditorDocument.model_validate_json(doc.model_dump_json())
    monkeypatch.setattr(editor_documents, "_published_voice_sources", lambda _: (None, []))
    monkeypatch.setattr(editor_documents, "_replace_source_audio_with_separated_bed", lambda *_: False)
    restored = editor_documents._reconcile_media_assets(video, doc)
    assert not any(t.track_id == "source-audio" for t in restored.tracks)
    assert restored.huaha_pro_source_removed


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required")
def test_real_mp3_import_and_ducked_export(tmp_path, monkeypatch):
    from pydub import AudioSegment
    from haizflow.pipeline import audio_timeline

    from haizflow.pipeline import manual_tools
    mp3 = tmp_path / "music.mp3"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=3", "-c:a", "libmp3lame", str(mp3)], check=True)
    video = SimpleNamespace(video_id="v", project_key="p")
    settings = {"variant": "pro", "video": str(tmp_path / "video.mp4")}
    doc = EditorDocument(video_id="v", sequence=EditorSequence(duration_ms=3000))
    monkeypatch.setattr(huaha_automation, "project_settings", lambda _: settings)
    monkeypatch.setattr(manual_tools, "_separated_background", lambda _: {"resolved_outputs": {"no_vocals": "bed.wav"}})
    monkeypatch.setattr(video_store, "get_video_dir", lambda _: str(tmp_path / "project"))
    monkeypatch.setattr(video_store, "log_to_video", lambda *args: None)
    def mutate(_, callback):
        nonlocal doc
        before = doc.model_dump()
        callback(doc)
        doc = EditorDocument.model_validate_json(doc.model_dump_json())
        return doc, before, doc.model_dump()
    monkeypatch.setattr(editor_documents, "mutate", mutate)
    huaha_automation.configure_pro_audio(video, settings)
    layers = manual_media_layers.audio_layers(doc)
    assert len(layers) == 1 and layers[0][1].path != str(mp3)
    segments = tmp_path / "segments.json"
    segments.write_text('[{"start": 1, "end": 2}]', encoding="utf-8")
    monkeypatch.setattr(audio_timeline, "get_video_duration", lambda _: 3)
    monkeypatch.setattr(audio_timeline, "log_to_video", lambda *args: None)
    output = tmp_path / "mix.wav"
    audio_timeline.build_audio_timeline(str(segments), str(tmp_path / "voices"), "video.mp4",
        str(output), "v", require_voice_parts=False, require_background_audio=False,
        added_audio_layers=layers, ducking_enabled=True, ducking_reduction_db=-12)
    mix = AudioSegment.from_wav(output)
    assert mix[300:700].rms > mix[1300:1700].rms * 2
