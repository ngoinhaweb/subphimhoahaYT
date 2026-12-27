"""Client for the isolated LaMa CUDA runtime; never silently fall back to CPU."""
import json
import struct
import subprocess
import tempfile
import threading


def _read(stream, size):
    data = bytearray()
    while len(data) < size:
        block = stream.read(size - len(data))
        if not block:
            raise EOFError("Bộ xử lý CUDA đã dừng.")
        data.extend(block)
    return bytes(data)


def _header(stream):
    size = struct.unpack("<I", _read(stream, 4))[0]
    if size > 65536:
        raise RuntimeError("Phản hồi CUDA không hợp lệ.")
    return json.loads(_read(stream, size))


class _Input:
    def __init__(self, name):
        self.name = name


class CudaSession:
    def __init__(self, worker, model, inputs):
        self.worker, self.model, self.inputs = worker, model, inputs

    def get_inputs(self):
        return [_Input(name) for name in self.inputs]

    def run(self, _outputs, inputs):
        return [self.worker.run(self.model, inputs)]


class LamaCuda:
    def __init__(self, model_path, detector_path, command=None):
        if command is None:
            from haizflow.services.resource_packs import ResourcePackManager
            manager = ResourcePackManager()
            command = manager.engine_command("engine-lama-cuda", "rpc_command")
            if not command:
                raise RuntimeError("Hãy cài LaMa CUDA trong Cài đặt → Gói tài nguyên.")
        self.lock = threading.Lock()
        self.errors = tempfile.TemporaryFile()
        self.proc = None
        try:
            self.proc = subprocess.Popen([*command, str(model_path), str(detector_path)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            ready = _header(self.proc.stdout)
            self.lama = CudaSession(self, "lama", ready["inputs"]["lama"])
            self.detector = CudaSession(self, "detector", ready["inputs"]["detector"])
        except Exception as exc:
            detail = self.error_detail()
            self.close()
            raise RuntimeError("Không khởi tạo được LaMa trên GPU NVIDIA. Kiểm tra driver và gói LaMa CUDA. "
                               + (detail or str(exc))) from exc

    def error_detail(self):
        self.errors.seek(0)
        return self.errors.read().decode("utf-8", errors="replace")[-2000:].strip()

    def run(self, model, inputs):
        import numpy as np
        arrays = {k: np.ascontiguousarray(v, dtype="<f4") for k, v in inputs.items()}
        header = json.dumps({"model": model, "shapes": {k: list(v.shape) for k, v in arrays.items()}}).encode()
        with self.lock:
            try:
                self.proc.stdin.write(struct.pack("<I", len(header)) + header)
                for array in arrays.values():
                    self.proc.stdin.write(array.tobytes())
                self.proc.stdin.flush()
                shape = _header(self.proc.stdout)["shape"]
                return np.frombuffer(_read(self.proc.stdout, int(np.prod(shape)) * 4),
                                     dtype="<f4").reshape(shape)
            except (OSError, EOFError, ValueError) as exc:
                raise RuntimeError("LaMa CUDA gặp lỗi. " + (self.error_detail() or str(exc))) from exc

    def close(self):
        if self.proc:
            if self.proc.stdin:
                self.proc.stdin.close()
            if self.proc.poll() is None:
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()
            if self.proc.stdout:
                self.proc.stdout.close()
        self.errors.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
