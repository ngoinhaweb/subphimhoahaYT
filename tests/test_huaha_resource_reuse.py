import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from haizflow.core import resource_locations as locations
from haizflow.services import huaha_automation, subtitle_import


def test_discovery_prefers_existing_complete_store_without_copying(monkeypatch):
    with tempfile.TemporaryDirectory(prefix="hf-") as temporary:
        _check_discovery(Path(temporary), monkeypatch)


def _check_discovery(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    old = tmp_path / "HaizFlow-old" / "dist" / "HaizFlowCore" / "runtime"
    marker = old / "engines" / "engine-cuda128-py313" / "22"
    marker.mkdir(parents=True)
    (marker / "complete.json").write_text("{}")
    (marker / "engine.json").write_text("{}")
    default = tmp_path / "HaizFlow-new" / "dist" / "HaizFlowCore" / "runtime"
    default.mkdir(parents=True)
    locations.discover_resource_store.cache_clear()
    assert locations.discover_resource_store(default.parent, default) == old
    assert marker.is_dir() and not (default / "engines").exists()
    locations.remember_location(old)
    assert str(old.resolve()) in json.loads(locations.registry_path().read_text())
    locations.discover_resource_store.cache_clear()


def test_import_reuses_matching_srt_and_never_translates(tmp_path, monkeypatch):
    selected = tmp_path / "sub.srt"
    selected.write_bytes(b"original bytes")
    saved = tmp_path / "revision"
    saved.mkdir()
    (saved / "source.srt").write_bytes(selected.read_bytes())
    video = SimpleNamespace(video_id="v", files={"imported_source_srt": {"segments": str(saved / "segments.json")}})
    monkeypatch.setattr(subtitle_import, "load_segments", lambda _: [{"text": "Xin chào"}])
    monkeypatch.setattr(subtitle_import, "import_srt", lambda *a, **k: (_ for _ in ()).throw(AssertionError()))
    assert huaha_automation._import_subtitle_if_needed(video, selected, "video.mp4")


def test_str_extension_is_accepted_as_srt_candidate(tmp_path):
    (tmp_path / "film.mp4").touch()
    (tmp_path / "sub.str").touch()
    assert huaha_automation.discover(tmp_path)[1].name == "sub.str"


def test_original_indices_and_millisecond_times_survive_export(tmp_path, monkeypatch):
    from haizflow.pipeline import subtitle

    raw = b"7\n00:00:01,001 --> 00:00:01,050\nHello\n\n42\n00:00:02,123 --> 00:00:03,456\nWorld\n"
    segments = subtitle_import.parse_srt(raw)
    source, output = tmp_path / "segments.json", tmp_path / "out.srt"
    source.write_text(json.dumps(segments), encoding="utf-8")
    monkeypatch.setattr(subtitle, "log_to_video", lambda *a, **k: None)
    subtitle.generate_srt(str(source), str(output), 45, "v", preserve_segment_boundaries=True)
    content = output.read_text(encoding="utf-8")
    assert "7\n00:00:01,001 --> 00:00:01,050" in content
    assert "42\n00:00:02,123 --> 00:00:03,456" in content


def test_new_portables_share_store_and_recover_nested_pointer(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    shared = tmp_path / "builds" / "HaizFlowResources"
    nested = shared / shared.name
    for store in (shared, nested):
        (store / "models").mkdir(parents=True)
        (store / "models/.haizflow-ocr-integrity.json").touch()
    (shared / "models/.haizflow-lama-integrity.json").touch()
    first = tmp_path / "builds/a/HaizFlowCore"
    assert locations.discover_resource_store(first, nested) == shared
    locations.remember_location(shared)
    second = tmp_path / "other/b/HaizFlowCore"
    assert locations.discover_resource_store(second, second / "runtime") == shared
