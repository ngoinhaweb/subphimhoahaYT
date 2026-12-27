"""On-demand, checksum-pinned Windows CUDA runtime for the isolated LaMa worker."""

import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from haizflow.services.model_bootstrap import ModelAsset, ModelBootstrapCancelled

_WHEELS = (
    ("onnxruntime_gpu-1.23.2-cp313-cp313-win_amd64.whl", 244507535,
     "7f1b3f49e5e126b99e23ec86b4203db41c2a911f6165f7624f2bc8267aaca767",
     "b6/3b/418300438063d403384c79eaef1cb13c97627042f2247b35a887276a355a"),
    ("nvidia_cublas_cu12-12.8.4.1-py3-none-win_amd64.whl", 567544208,
     "47e9b82132fa8d2b4944e708049229601448aaad7e6f296f630f2d1a32de35af",
     "70/61/7d7b3c70186fb651d0fbd35b01dbfc8e755f69fd58f817f3d0f642df20c3"),
    ("nvidia_cuda_runtime_cu12-12.8.90-py3-none-win_amd64.whl", 944318,
     "c0c6027f01505bfed6c3b21ec546f69c687689aad5f1a377554bc6ca4aa993a8",
     "30/a5/a515b7600ad361ea14bfa13fb4d6687abf500adc270f19e89849c0590492"),
    ("nvidia_cufft_cu12-11.3.3.83-py3-none-win_amd64.whl", 192216559,
     "7a64a98ef2a7c47f905aaf8931b69a3a43f27c55530c698bb2ed7c75c0b42cb7",
     "7d/ec/ce1629f1e478bb5ccd208986b5f9e0316a78538dd6ab1d0484f012f8e2a1"),
    ("nvidia_cudnn_cu12-9.10.2.21-py3-none-win_amd64.whl", 692992268,
     "c6288de7d63e6cf62988f0923f96dc339cea362decb1bf5b3141883392a7d65e",
     "3d/90/0bd6e586701b3a890fd38aa71c387dab4883d619d6e5ad912ccbd05bfd67"),
)
WHEEL_ASSETS = tuple(ModelAsset("lama-cuda", name,
    f"https://files.pythonhosted.org/packages/{location}/{name}", f"lama-cuda/{name}", size, digest)
    for name, size, digest, location in _WHEELS)
DOWNLOAD_SIZE = sum(asset.size for asset in WHEEL_ASSETS)
REQUIRED_DLLS = ("cudart64_12.dll", "cublas64_12.dll", "cublasLt64_12.dll",
                 "cufft64_11.dll", "cudnn64_9.dll")


def runtime_valid(root: Path) -> bool:
    try:
        files = json.loads((root / "runtime-files.json").read_text(encoding="utf-8"))
        if not isinstance(files, dict) or not files:
            return False
        for name, size in files.items():
            path = (root / name).resolve()
            if not path.is_relative_to(root.resolve()) or not path.is_file() or path.stat().st_size != size:
                return False
    except (OSError, ValueError, TypeError):
        return False
    return ((root / "onnxruntime/__init__.py").is_file()
            and any((root / "onnxruntime/capi").glob("onnxruntime_pybind11_state*.pyd"))
            and (root / "onnxruntime/capi/onnxruntime_providers_cuda.dll").is_file()
            and all((root / "dlls" / name).is_file() for name in REQUIRED_DLLS))


def extract_runtime(cache: Path, staging: Path, cancel_event=None, progress=None) -> None:
    """Extract only native NVIDIA libraries and the ORT package from verified wheels."""
    staging.mkdir(parents=True, exist_ok=True)
    files = {}
    for asset in WHEEL_ASSETS:
        wheel = cache / asset.relative_path
        with zipfile.ZipFile(wheel) as archive:
            for member in archive.infolist():
                if cancel_event and cancel_event.is_set():
                    raise ModelBootstrapCancelled("Đã hủy cài LaMa CUDA.")
                parts = PurePosixPath(member.filename).parts
                if (not parts or ".." in parts or "\\" in member.filename
                        or any(":" in part for part in parts)
                        or (member.external_attr >> 16) & 0o170000 == 0o120000):
                    raise ValueError("Đường dẫn trong gói CUDA không hợp lệ.")
                if member.is_dir():
                    continue
                if parts[0] == "onnxruntime" and asset.label.startswith("onnxruntime_gpu"):
                    target = staging.joinpath(*parts)
                elif (parts[0] == "nvidia" and parts[-1].lower().endswith(".dll")
                      and not asset.label.startswith("onnxruntime_gpu")):
                    target = staging / "dlls" / parts[-1]
                else:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    raise ValueError(f"Tệp trùng trong gói CUDA: {target.name}")
                with archive.open(member) as source, target.open("wb") as output:
                    while block := source.read(1024 * 1024):
                        if cancel_event and cancel_event.is_set():
                            raise ModelBootstrapCancelled("Đã hủy cài LaMa CUDA.")
                        output.write(block)
                files[target.relative_to(staging).as_posix()] = target.stat().st_size
        if progress:
            progress(asset.label)
    (staging / "runtime-files.json").write_text(json.dumps(files, sort_keys=True), encoding="utf-8")
    if not runtime_valid(staging):
        raise ValueError("Gói CUDA thiếu thư viện bắt buộc.")


def worker_command(root: Path, mode: str) -> list[str]:
    base = [sys.executable] if getattr(sys, "frozen", False) else [
        sys.executable, str(Path(__file__).resolve().parents[3] / "haizflow_desktop.py")]
    return [*base, "--lama-gpu-worker", str(root), *([mode] if mode == "--smoke" else [])]


_dll_handles = []


def load_runtime(root: Path):
    """Load the isolated GPU wheel before importing ONNX Runtime in the worker."""
    import importlib.util
    import importlib.abc

    root = root.resolve()
    legacy = root / "_internal"
    if (legacy / "onnxruntime/capi/onnxruntime_providers_cuda.dll").is_file():
        # Existing LaMaCuda installations contain the same GPU runtime in
        # PyInstaller's _internal directory. Load it only in the child.
        dll_dir = legacy
        package_root = legacy
    elif not runtime_valid(root):
        raise RuntimeError("LaMa CUDA thiếu thư viện. Hãy sửa gói trong Gói tài nguyên.")
    else:
        dll_dir = root / "dlls"
        package_root = root
    if os.name == "nt":
        _dll_handles.append(os.add_dll_directory(str(dll_dir)))
        _dll_handles.append(os.add_dll_directory(str(package_root / "onnxruntime/capi")))
    os.environ["PATH"] = str(dll_dir) + os.pathsep + os.environ.get("PATH", "")
    if package_root == legacy:
        # Older installations have the native GPU extension in a frozen
        # executable's _internal directory, without the Python package files.
        # Use Core's matching ORT Python wrappers with that extension in this
        # isolated worker only.
        native = next((legacy / "onnxruntime/capi").glob("onnxruntime_pybind11_state*.pyd"), None)
        if native is None or "onnxruntime" in sys.modules:
            raise RuntimeError("Không thể nạp thư viện LaMa CUDA đã cài.")

        class NativeGpuExtension(importlib.abc.MetaPathFinder):
            def find_spec(self, fullname, path=None, target=None):
                if fullname == "onnxruntime.capi.onnxruntime_pybind11_state":
                    return importlib.util.spec_from_file_location(fullname, native)
                return None

        sys.meta_path.insert(0, NativeGpuExtension())
        import onnxruntime
        return onnxruntime
    package = package_root / "onnxruntime"
    spec = importlib.util.spec_from_file_location(
        "onnxruntime", package / "__init__.py", submodule_search_locations=[str(package)])
    module = importlib.util.module_from_spec(spec)
    sys.modules["onnxruntime"] = module
    spec.loader.exec_module(module)
    return module
