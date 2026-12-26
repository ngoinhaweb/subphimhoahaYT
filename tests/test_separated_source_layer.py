from types import SimpleNamespace

from haizflow.schemas.editor import EditorAsset, EditorClip, EditorDocument, EditorSequence, EditorTrack
from haizflow.services import editor_documents
from haizflow.pipeline import manual_tools


def test_published_separation_replaces_only_default_source_layer(tmp_path, monkeypatch):
    stem = tmp_path / 'no_vocals.wav'
    stem.write_bytes(b'x' * 100)
    original = tmp_path / 'source.mp4'
    original.write_bytes(b'original')
    video = SimpleNamespace(video_id='v', enable_audio_separation=True)
    published = {'resolved_outputs': {'no_vocals': str(stem)}}
    monkeypatch.setattr(manual_tools, '_separated_background', lambda *_args, **_kwargs: published)
    doc = EditorDocument(video_id='v', sequence=EditorSequence(duration_ms=5000),
        tracks=[EditorTrack(track_id='source-audio', kind='source_audio', name='Âm thanh nguồn', muted=True),
                EditorTrack(track_id='manual-audio-1', kind='music', name='Nhạc riêng')],
        assets=[EditorAsset(asset_id='source', kind='source', path=str(original))],
        clips=[EditorClip(clip_id='source-audio-1', track_id='source-audio', kind='audio', asset_id='source',
                          duration_ms=5000, source_out_ms=5000, volume_percent=42, metadata={'follow_source': True}),
               EditorClip(clip_id='user-1', track_id='manual-audio-1', kind='audio', asset_id='user', duration_ms=1000)])
    assert editor_documents._replace_source_audio_with_separated_bed(video, doc)
    assert {clip.clip_id for clip in doc.clips} == {'separated-background-1', 'user-1'}
    bed = next(clip for clip in doc.clips if clip.clip_id == 'separated-background-1')
    assert bed.volume_percent == 42 and doc.tracks[0].muted
    assert doc.tracks[0].name == 'Nhạc và hiệu ứng'
    assert not editor_documents._replace_source_audio_with_separated_bed(video, doc)
    assert original.read_bytes() == b'original' and stem.exists()

    video.enable_audio_separation = False
    assert editor_documents._replace_source_audio_with_separated_bed(video, doc)
    assert {clip.clip_id for clip in doc.clips} == {'source-audio-1', 'user-1'}
    assert doc.tracks[0].name == 'Âm thanh nguồn'


def test_missing_separation_preserves_source(tmp_path, monkeypatch):
    video = SimpleNamespace(video_id='v', enable_audio_separation=True)
    monkeypatch.setattr(manual_tools, '_separated_background', lambda *_args, **_kwargs: None)
    doc = EditorDocument(video_id='v', tracks=[EditorTrack(track_id='source-audio', kind='source_audio', name='Âm thanh nguồn')],
        clips=[EditorClip(clip_id='source-audio-1', track_id='source-audio', kind='audio', asset_id='source', duration_ms=1000)])
    assert not editor_documents._replace_source_audio_with_separated_bed(video, doc)
    assert doc.clips[0].clip_id == 'source-audio-1'
