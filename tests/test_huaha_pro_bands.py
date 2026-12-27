from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw

from haizflow.pipeline import huaha_detector, huaha_pro
from haizflow.pipeline.huaha_pro_gpu import ProDetectorPool


def test_two_lines_are_separate_and_padded_once(monkeypatch):
    frame = np.zeros((200, 400, 3), dtype=np.uint8)
    monkeypatch.setattr(huaha_detector, "detect_region", lambda *a, **kw:
                        [(25, 70, 50, 5), (30, 80, 40, 5)])
    regions = huaha_pro.detect_lines(frame)
    assert len(regions) == 2
    assert regions[0] == (24, 68, 52, 9)
    assert regions[1] == (29, 78, 42, 9)


def test_detector_separates_rows():
    class Session:
        def get_inputs(self):
            return [SimpleNamespace(name="input")]

        def run(self, *_):
            p = np.zeros((1, 1, 320, 640), dtype=np.float32)
            p[0, 0, 190:200, 180:450] = .95
            p[0, 0, 215:225, 200:430] = .95
            return [p]
    frame = np.zeros((640, 640, 3), dtype=np.uint8)
    rows = huaha_detector.detect_region(frame, Session(), separate_lines=True)
    assert len(rows) == 2
    assert rows[0][1] + rows[0][3] < rows[1][1]


def test_band_color_strength_and_migration():
    image = Image.new("RGB", (2, 2), (0, 0, 0))
    assert huaha_pro.band_settings({"white_opacity": 15}) == (20, "#000000")
    assert huaha_pro.band_settings({"band_opacity": 15})[0] == 15
    assert huaha_pro.tint(image, 20, "#FF0000").getpixel((0, 0)) == (51, 0, 0)
    assert huaha_pro.band_settings({"band_color": "invalid"})[1] == "#000000"


def test_strip_blurs_before_tint_and_preserves_background():
    image = Image.new("RGB", (100, 60), (100, 150, 200))
    ImageDraw.Draw(image).rectangle((45, 25, 55, 35), fill="white")
    result = huaha_pro.blur_strip(image, 200, 20, "#000000", (30, 20, 70, 40))
    assert result.size == (40, 20)
    assert result.getpixel((20, 10))[0] < 180
    assert result.getpixel((0, 0))[2] > result.getpixel((0, 0))[0]


def test_tracker_drops_disappeared_text():
    image = Image.new("RGB", (200, 100), "black")
    ImageDraw.Draw(image).rectangle((70, 70, 120, 80), fill="white")
    tracker = huaha_pro.BandTracker()
    regions = [(33, 66, 32, 20)]
    assert tracker.update(np.asarray(image), regions) == [list(regions[0])]
    assert tracker.update(np.zeros((100, 200, 3), dtype=np.uint8), []) == []


def test_cpu_pool_preserves_order(monkeypatch):
    monkeypatch.setattr(huaha_pro, "detect_lines", lambda frame: [int(frame[0])])
    pool = ProDetectorPool()
    frames = [np.array([i], dtype=np.uint8) for i in range(5)]
    assert [regions for _, regions in pool.ordered(frames, lambda: None)] == [[i] for i in range(5)]


def test_failed_cuda_worker_retries_on_cpu(monkeypatch):
    import queue

    class FailedWorker:
        closed = False

        def regions(self, frame):
            raise RuntimeError("out of memory")

        def close(self):
            self.closed = True

    worker = FailedWorker()
    pool = ProDetectorPool()
    pool.workers = [worker]
    pool.available = queue.Queue()
    pool.available.put(worker)
    monkeypatch.setattr(huaha_pro, "detect_lines", lambda frame: ["cpu"])
    assert pool.detect(np.zeros((10, 10, 3), dtype=np.uint8)) == ["cpu"]
    assert worker.closed and "CPU" in pool.detail
    assert pool.detect(np.zeros((10, 10, 3), dtype=np.uint8)) == ["cpu"]


def test_calibration_selects_cpu_when_measurably_faster(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from haizflow.pipeline import huaha_pro_gpu

    class Worker:
        closed = False

        def regions(self, frame):
            return []

        def close(self):
            self.closed = True

    worker = Worker()
    pool = ProDetectorPool()
    pool.workers = [worker]
    pool.executor = ThreadPoolExecutor(max_workers=1)
    monkeypatch.setattr(huaha_pro, "refine_lines", lambda *_: [])
    monkeypatch.setattr(huaha_pro, "detect_lines", lambda _: ["cpu"])
    times = iter([0, 10, 10, 11])
    monkeypatch.setattr(huaha_pro_gpu.time, "perf_counter", lambda: next(times))
    pool.calibrate([np.zeros((10, 10, 3), dtype=np.uint8)], lambda: None)
    assert pool.executor is None and worker.closed
    assert pool.detect(None) == ["cpu"]
