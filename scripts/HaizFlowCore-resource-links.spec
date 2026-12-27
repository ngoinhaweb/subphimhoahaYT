# -*- mode: python ; coding: utf-8 -*-
"""Portable engineering build. Supply media and speaker models before building."""
import os
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_all, collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata,
)

root = Path(SPECPATH).resolve().parent
media = Path(os.environ.get("HAIZFLOW_PORTABLE_FFMPEG_DIR", root / "runtime/bin")).resolve()
speakers = Path(os.environ.get(
    "HAIZFLOW_PORTABLE_SPEAKER_DIR", root / "build/bundled-models/speaker-identification")).resolve()
source = root / "src/haizflow"
for required in (media / "ffmpeg.exe", media / "ffprobe.exe",
                 speakers / "wespeaker_en_voxceleb_resnet34.onnx",
                 speakers / "ecapa_voice_profile_q8.onnx"):
    if not required.is_file():
        raise SystemExit(f"Missing build input: {required}")

datas = [(str(media / name), "bin") for name in ("ffmpeg.exe", "ffprobe.exe")]
datas += [(str(source / name), destination) for name, destination in (
    ("desktop/qml", "haizflow/desktop/qml"),
    ("desktop/translations", "haizflow/desktop/translations"),
    ("desktop/assets", "haizflow/desktop/assets"),
    ("assets/fonts", "haizflow/assets/fonts"),
    ("assets/subtitle-fonts.json", "haizflow/assets"),
    ("assets/translation", "haizflow/assets/translation"),
)]
datas += [(str(speakers / name), "models/speaker-identification") for name in (
    "wespeaker_en_voxceleb_resnet34.onnx", "ecapa_voice_profile_q8.onnx")]
datas += [(str(root / "runtime/resource-pack-manifest.json"), ".")]
datas += collect_data_files("certifi") + copy_metadata("mcp") + copy_metadata("mcp-types")
binaries = collect_dynamic_libs("onnxruntime")
hidden = ["edge_tts", "haizflow.engine.main", "haizflow.pipeline.speaker_identity",
          "haizflow.pipeline.speaker_runtime", "haizflow.pipeline.omnivoice_tts",
          "haizflow.services.douyin_channel_worker", "haizflow.pipeline.lama_gpu_worker",
          "haizflow.services.lama_cuda_runtime"]
hidden += collect_submodules("mcp.server") + collect_submodules("mcp.client")
for package in ("yt_dlp", "playwright"):
    data, binary, imports = collect_all(package)
    datas += data
    binaries += binary
    hidden += imports

analysis = Analysis(
    [str(root / "haizflow_desktop.py")], pathex=[str(root / "src")],
    binaries=binaries, datas=datas, hiddenimports=hidden,
    hookspath=[str(root / "scripts/pyinstaller-hooks")],
    excludes=["torch", "torchaudio", "torchvision", "whisperx", "pyannote",
              "torchcodec", "transformers", "accelerate", "llama_cpp", "ctranslate2",
              "faster_whisper", "demucs", "rapidocr", "pandas", "scipy", "sklearn",
              "matplotlib", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineQuick",
              "PySide6.QtWebEngineWidgets", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
              "PySide6.QtQuick3D", "PySide6.QtCharts", "PySide6.QtLocation", "pytest"],
    noarchive=False,
)
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name="HaizFlowCore",
          console=False, upx=False, icon=str(source / "desktop/assets/branding/haizflow.ico"))
collection = COLLECT(exe, analysis.binaries, analysis.datas, name="HaizFlowCore", upx=False)
