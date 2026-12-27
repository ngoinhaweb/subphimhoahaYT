# Build with LAMA_ORT_ROOT pointing to an onnxruntime-gpu installation and
# LAMA_CUDA_DLLS pointing to the matching CUDA 12 / cuDNN 9 redistributables.
import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_dynamic_libs

ort = Path(os.environ["LAMA_ORT_ROOT"]).resolve()
sys.path.insert(0, str(ort))
cuda = Path(os.environ["LAMA_CUDA_DLLS"]).resolve()
patterns = ("cublas*.dll", "cudart*.dll", "cufft*.dll", "cudnn*.dll", "zlibwapi.dll")
binaries = collect_dynamic_libs("onnxruntime")
for pattern in patterns:
    binaries.extend((str(p), ".") for p in cuda.glob(pattern))
a = Analysis([str(Path(SPECPATH) / "lama_gpu_worker.py")],
             pathex=[str(ort)], binaries=binaries,
             excludes=["torch", "tensorflow", "PySide6", "onnxruntime.tools"],
             hiddenimports=["onnxruntime.capi._pybind_state"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LaMaCuda",
          console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="LaMaCuda", upx=False)
