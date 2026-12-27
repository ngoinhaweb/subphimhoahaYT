"""Bounded CUDA subtitle detection for Hoa Ha Pro. No model installation here."""
import queue
import json
import struct
import subprocess
import tempfile
import threading
import time
from itertools import chain, islice
from concurrent.futures import ThreadPoolExecutor

from haizflow.pipeline.lama_cuda import LamaCuda, CudaSession, _header


class DetectorCuda(LamaCuda):
    def __init__(self, command, model):
        self.lock = threading.Lock()
        self.errors = tempfile.TemporaryFile()
        self.proc = None
        try:
            # Run the current Core worker against the installed CUDA runtime,
            # including older LaMaCuda.exe installations.
            from pathlib import Path
            from haizflow.services.lama_cuda_runtime import worker_command
            legacy = Path(command[0]).name.casefold() == "lamacuda.exe"
            if legacy:
                command = worker_command(Path(command[0]).parent, "rpc")
            args = ["--regions-only", str(model)]
            self.proc = subprocess.Popen([*command, *args],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            ready = _header(self.proc.stdout)
            self.session = CudaSession(self, "detector", ready["inputs"]["detector"])
        except Exception:
            self.close()
            raise

    def regions(self, frame):
        from haizflow.pipeline.huaha_detector import detector_image
        image = detector_image(frame)
        height, width = frame.shape[:2]
        header = json.dumps({"shape": list(image.shape), "width": width, "height": height}).encode()
        with self.lock:
            self.proc.stdin.write(struct.pack("<I", len(header)) + header)
            self.proc.stdin.write(image.tobytes())
            self.proc.stdin.flush()
            return _header(self.proc.stdout)["regions"]


def worker_count():
    try:
        value = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            timeout=3, stderr=subprocess.DEVNULL, text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        free = int(value.splitlines()[0].strip())
        return 4 if free >= 24576 else 3 if free >= 12288 else 2 if free >= 8192 else 1
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 1


class ProDetectorPool:
    """Bound in-flight full-resolution frames and emit results in source order."""
    def __init__(self):
        self.workers = []
        self.available = queue.Queue()
        self.executor = None
        self.detail = "CPU"

    def __enter__(self):
        try:
            from haizflow.services.resource_packs import ResourcePackManager
            from haizflow.core.paths import models_dir
            from haizflow.core.model_integrity import verify_subtitle_ocr_models
            command = ResourcePackManager().engine_command("engine-lama-cuda", "rpc_command")
            if not command:
                raise RuntimeError("Chưa cài LaMa CUDA")
            model = verify_subtitle_ocr_models(models_dir() / "subtitle-ocr") / "subtitle-det.onnx"
            for _ in range(worker_count()):
                worker = DetectorCuda(command, model)
                self.workers.append(worker)
        except Exception as exc:
            self.detail = f"CPU · CUDA chưa sẵn sàng: {exc}"
            # Keep any successfully initialized workers.
        if self.workers:
            self.detail = f"CUDA · {len(self.workers)} luồng"
            for worker in self.workers:
                self.available.put(worker)
            self.executor = ThreadPoolExecutor(max_workers=len(self.workers))
        return self

    def detect(self, frame):
        from haizflow.pipeline.huaha_pro import detect_lines, refine_lines
        if not self.workers:
            return detect_lines(frame)
        worker = self.available.get()
        try:
            if worker is None:
                return detect_lines(frame)
            try:
                return refine_lines(frame, worker.regions(frame))
            except Exception:
                # Retire the failed CUDA process; retry this frame on CPU.
                worker.close()
                worker = None
                self.detail = "CPU/CUDA · CUDA gặp lỗi, đang dùng CPU dự phòng"
                return detect_lines(frame)
        finally:
            self.available.put(worker)

    def calibrate(self, frames, check_cancel):
        """Measure the available CUDA concurrency on source frames before the long scan."""
        if not self.workers or not frames:
            return
        from haizflow.pipeline.huaha_pro import detect_lines, refine_lines

        def run(pair):
            worker, frame = pair
            return refine_lines(frame, worker.regions(frame))

        try:
            for worker in self.workers:
                check_cancel()
                run((worker, frames[0]))  # Warm each CUDA session.
            timings = []
            for count in range(1, len(self.workers) + 1):
                check_cancel()
                start = time.perf_counter()
                pairs = [(self.workers[i % count], frame) for i, frame in enumerate(frames * 2)]
                list(self.executor.map(run, pairs))
                timings.append(time.perf_counter() - start)
            # IPC and CPU postprocessing can dominate on small inputs. Use
            # the same sample and workload to avoid a slower CUDA path.
            detect_lines(frames[0])
            start = time.perf_counter()
            for frame in frames * 2:
                check_cancel()
                detect_lines(frame)
            cpu_elapsed = time.perf_counter() - start
        except Exception:
            # Normal detection retries failed workers on CPU, with cancellation
            # still checked by the caller.
            check_cancel()
            return
        best = min(timings)
        if cpu_elapsed < best * .85:
            self.executor.shutdown(wait=True)
            self.executor = None
            for worker in self.workers:
                worker.close()
            self.workers = []
            self.available = queue.Queue()
            self.detail = "CPU · nhanh hơn CUDA trên mẫu thử"
            return
        count = next(i + 1 for i, elapsed in enumerate(timings) if elapsed <= best * 1.05)
        if count < len(self.workers):
            for worker in self.workers[count:]:
                worker.close()
            self.workers = self.workers[:count]
            self.executor.shutdown(wait=True)
            self.executor = ThreadPoolExecutor(max_workers=count)
            self.available = queue.Queue()
            for worker in self.workers:
                self.available.put(worker)
        self.detail = f"CUDA · {count} luồng"

    def ordered(self, frames, check_cancel):
        if not self.executor:
            for frame in frames:
                check_cancel()
                yield frame, self.detect(frame)
            return
        from collections import deque
        frames = iter(frames)
        # Bound calibration memory even on 4K/8K input.
        first = next(frames, None)
        if first is None:
            return
        sample_count = max(1, min(3, (96 * 1024**2) // max(1, first.nbytes)))
        sample = [first, *islice(frames, sample_count - 1)]
        self.calibrate(sample, check_cancel)
        frames = chain(sample, frames)
        if not self.executor:
            for frame in frames:
                check_cancel()
                yield frame, self.detect(frame)
            return
        pending = deque()
        # Bound decoded RGB frames to roughly 96 MiB, with at least one per worker.
        for frame in frames:
            check_cancel()
            limit = max(1, min(len(self.workers) * 2, (96 * 1024**2) // max(1, frame.nbytes)))
            pending.append((frame, self.executor.submit(self.detect, frame)))
            if len(pending) >= limit:
                source, future = pending.popleft()
                yield source, future.result()
        while pending:
            check_cancel()
            source, future = pending.popleft()
            yield source, future.result()

    def __exit__(self, *_):
        if self.executor:
            self.executor.shutdown(wait=True, cancel_futures=True)
        for worker in self.workers:
            if not worker.errors.closed:
                worker.close()
