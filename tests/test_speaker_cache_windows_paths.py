import json
import os
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from haizflow.pipeline import speaker_identity as identity
from haizflow.utils.atomic_file import atomic_json, filesystem_path


def test_speaker_cache_long_path_and_legacy_reuse(tmp_path):
    # The source audio fits the old limit while both map names can exceed it.
    root = tmp_path / ("a" * 70) / ("b" * 70) / ("c" * 30)
    filesystem_path(root).mkdir(parents=True)
    audio = root / "vocals.wav"
    filesystem_path(audio).write_bytes(b"source audio fixture")
    segments = [{"start": 0.0, "end": 2.0, "text": "Xin chào."}]
    mapped = [{**segments[0], "speaker_id": "speaker-1", "speaker_voice": "omnivoice:male"}]
    with (patch.object(identity, "verify_model"),
          patch("haizflow.services.external_tasks.run_external_task", return_value={"segments": mapped}) as engine,
          patch("haizflow.services.external_engine.shared_external_engine_pool")):
        assert identity.prepare_speakers(str(audio), segments, "test") == mapped
        caches = list(filesystem_path(root).glob("sm-*.json"))
        assert len(caches) == 1
        assert json.loads(filesystem_path(caches[0]).read_text(encoding="utf-8")) == mapped
        assert identity.prepare_speakers(str(audio), segments, "test") == mapped
        assert engine.call_count == 1
        # Restore the old filename format and verify it is still recognized.
        import base64
        encoded = caches[0].stem.removeprefix("sm-").upper()
        key = base64.b32decode(encoded + "=" * (-len(encoded) % 8)).hex()
        legacy = root / f"speaker-map-{key}.json"
        filesystem_path(caches[0]).rename(filesystem_path(legacy))
        assert identity.prepare_speakers(str(audio), segments, "test") == mapped
        assert engine.call_count == 1


@pytest.mark.skipif(os.name != "nt", reason="Windows extended path regression")
def test_atomic_json_beyond_max_path(tmp_path):
    target = tmp_path / ("a" * 90) / ("b" * 90) / ("c" * 65) / "result.json"
    assert len(str(target)) > 260
    atomic_json(target, {"text": "Tiếng Việt"})
    assert json.loads(filesystem_path(target).read_text(encoding="utf-8")) == {"text": "Tiếng Việt"}
    assert not list(filesystem_path(target.parent).glob("*.tmp"))


def test_speaker_map_name_preserves_full_key(tmp_path):
    first, _ = identity._speaker_map_paths(str(tmp_path / "audio.wav"), "a" * 64)
    second, _ = identity._speaker_map_paths(str(tmp_path / "audio.wav"), "a" * 63 + "b")
    assert first.name.casefold() != second.name.casefold()
    assert len(first.name) < 76
