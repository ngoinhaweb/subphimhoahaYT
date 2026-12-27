import json
import zipfile
from pathlib import Path

import pytest

from haizflow.services import lama_cuda_runtime as cuda
from haizflow.services.resource_packs import ResourcePackManager


def test_cuda_wheels_are_pinned_and_not_offline_archives():
    manager = ResourcePackManager()
    pack = manager.definitions["engine-lama-cuda"]
    assert not pack.offline_archive and not pack.archive_url
    assert manager.archive_available(pack.pack_id)
    assert pack.download_size == sum(a.size for a in cuda.WHEEL_ASSETS)
    assert all(a.url.startswith("https://files.pythonhosted.org/packages/")
               and len(a.sha256) == 64 for a in cuda.WHEEL_ASSETS)


def test_extract_and_detect_damaged_runtime(tmp_path, monkeypatch):
    cache, staging = tmp_path / "cache", tmp_path / "runtime"
    cache.mkdir()
    assets = cuda.WHEEL_ASSETS
    for index, asset in enumerate(assets):
        path = cache / asset.relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as wheel:
            if index == 0:
                for name in ("onnxruntime/__init__.py",
                             "onnxruntime/capi/onnxruntime_pybind11_state.pyd",
                             "onnxruntime/capi/onnxruntime_providers_cuda.dll"):
                    wheel.writestr(name, b"test")
            elif index == 1:
                for name in cuda.REQUIRED_DLLS:
                    wheel.writestr("nvidia/lib/" + name, b"test")
    cuda.extract_runtime(cache, staging)
    assert cuda.runtime_valid(staging)
    (staging / "dlls" / cuda.REQUIRED_DLLS[0]).write_bytes(b"broken")
    assert not cuda.runtime_valid(staging)


def test_rejects_unsafe_wheel_paths(tmp_path):
    asset = cuda.WHEEL_ASSETS[0]
    path = tmp_path / asset.relative_path
    path.parent.mkdir(parents=True)
    with zipfile.ZipFile(path, "w") as wheel:
        wheel.writestr("../outside", b"bad")
    with pytest.raises(ValueError, match="không hợp lệ"):
        cuda.extract_runtime(tmp_path, tmp_path / "runtime")


def test_translation_engine_reuses_core_resource_store(tmp_path, monkeypatch):
    from haizflow.services import resource_packs

    store = tmp_path / "resources"
    engine = store / "engines/engine-cuda128-py313/22"
    engine.mkdir(parents=True)
    (engine / "HaizFlowEngine.exe").touch()
    (engine / "engine.json").write_text(
        json.dumps({"hymt2_server": ["HaizFlowEngine.exe", "--server"]}), encoding="utf-8")
    monkeypatch.setattr(resource_packs, "engines_dir", lambda: store / "engines")
    monkeypatch.setattr(resource_packs, "resource_storage_dir", lambda: store)
    monkeypatch.setattr(ResourcePackManager, "_engine_is_valid", lambda *_: True)
    manager = ResourcePackManager()
    manager.engine_command("engine-cuda128-py313", "hymt2_server")
    pointer = engine / "runtime/data/resource-storage.json"
    assert json.loads(pointer.read_text(encoding="utf-8"))["path"] == str(store)
    pointer.write_text('{"version": 1, "path": "old"}', encoding="utf-8")
    manager.engine_command("engine-cuda128-py313", "hymt2_server")
    assert json.loads(pointer.read_text(encoding="utf-8"))["path"] == str(store)
