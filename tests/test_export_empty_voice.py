import wave
from pathlib import Path
from unittest.mock import Mock, patch

from pydub.generators import Sine

from haizflow.pipeline import audio_timeline
from haizflow.schemas.editor import EditorAsset, EditorClip, EditorDocument
from haizflow.services import editor_documents


def test_empty_tempo_preserves_audible_speech(tmp_path):
    source = Sine(440, sample_rate=16000).to_audio_segment(duration=68)
    with (patch.object(audio_timeline.subprocess, "Popen", return_value=Mock(returncode=0)),
          patch.object(audio_timeline, "communicate_process", return_value=("", "")),
          patch.object(audio_timeline, "check_cancellation"),
          patch.object(audio_timeline, "log_to_video"),
          patch.object(audio_timeline.AudioSegment, "from_file", return_value=source[:0])):
        result = audio_timeline.fit_tempo_to_duration(source, 5, str(tmp_path), "test")
    assert 34 <= len(result) <= 35
    assert result.rms > 0


def test_cleanup_removes_only_confirmed_empty_generated_layers(tmp_path):
    silent = tmp_path / "silent.wav"
    with wave.open(str(silent), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes(bytes(3200))
    voiced = tmp_path / "voice.wav"
    Sine(440, sample_rate=16000).to_audio_segment(duration=100).export(voiced, format="wav").close()
    doc = EditorDocument(video_id="v", clips=[
        EditorClip(clip_id="voice-1", track_id="voice", kind="voice", segment_id="1", asset_id="voice-asset-1"),
        EditorClip(clip_id="voice-2", track_id="voice", kind="voice", segment_id="2", asset_id="voice-asset-2"),
        EditorClip(clip_id="voice-3", track_id="voice", kind="voice", segment_id="3"),
        EditorClip(clip_id="custom", track_id="voice", kind="voice", segment_id="4", asset_id="custom-asset"),
    ], assets=[
        EditorAsset(asset_id="voice-asset-1", kind="audio", path=str(silent)),
        EditorAsset(asset_id="voice-asset-2", kind="audio", path=str(voiced)),
        EditorAsset(asset_id="custom-asset", kind="audio", path=str(silent)),
    ])
    with (patch.object(editor_documents, "load", return_value=doc),
          patch.object(editor_documents, "save") as save):
        assert editor_documents.prune_empty_generated_voice_layers(Mock(video_id="v")) == 1
    result = save.call_args.args[1]
    assert {c.clip_id for c in result.clips} == {"voice-2", "voice-3", "custom"}
    assert silent.exists() and voiced.exists()


def test_regeneration_restores_removed_voice_layer(tmp_path):
    audio = tmp_path / "voice.mp3"
    audio.write_bytes(b"generated voice fixture")
    doc = EditorDocument(video_id="v", clips=[
        EditorClip(clip_id="subtitle-1", track_id="subtitles", kind="subtitle",
                   segment_id="1", name="Xin chào", start_ms=100, duration_ms=500),
    ])
    with (patch.object(editor_documents, "ensure", return_value=doc),
          patch.object(editor_documents, "save", side_effect=lambda _v, d: d)):
        restored = editor_documents.mark_voice_clips_ready(
            Mock(video_id="v"), [{"segment_id": "1", "revision": 2}], {"1": str(audio)}
        )
    voice = next(c for c in restored.clips if c.track_id == "voice")
    assert voice.enabled and voice.asset_id == "voice-asset-1"
    assert voice.start_ms == 100 and voice.duration_ms == 500
