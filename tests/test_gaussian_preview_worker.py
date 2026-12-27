import json
from pathlib import Path
from threading import Event

import numpy as np
import pytest

from haizflow.pipeline import gaussian_preview as preview


def test_preview_source_and_processed_use_same_frame(monkeypatch, tmp_path):
    from haizflow.pipeline import cleanframe_regions, huaha_gaussian

    frame = np.random.default_rng(1).integers(0, 256, (100, 200, 3), dtype=np.uint8)
    monkeypatch.setattr(cleanframe_regions, 'read_frame', lambda *_: frame.copy())
    monkeypatch.setattr(huaha_gaussian, 'detect_bands', lambda _: [(10, 60, 50, 12), (15, 75, 40, 12)])
    target = str(tmp_path / 'frame.png')
    request = dict(source='video.mp4', seconds=0, mode='sub-gaussian:170:20:#000000',
                   regions=[], processed=False, target=target)
    result = preview.make_preview(request)
    assert len(result['detected']) == 2 and not result['error']
    assert Path(target).is_file()
    request['processed'] = True
    preview.make_preview(request)
    assert Path(target + '.source.png').is_file()
    from PIL import Image
    assert not np.array_equal(np.asarray(Image.open(target)), frame)


def test_failed_native_worker_does_not_kill_caller(monkeypatch, tmp_path):
    class Crashed:
        returncode = -1073740791
        def poll(self): return self.returncode

    monkeypatch.setattr(preview.subprocess, 'Popen', lambda *a, **k: Crashed())
    with pytest.raises(RuntimeError, match='Ứng dụng vẫn hoạt động'):
        preview.run_isolated_preview('video.mp4', 0, 'sub-gaussian:170:20:#000000', [],
                                     False, False, str(tmp_path / 'frame.png'), Event())
    assert list(tmp_path.iterdir()) == []


def test_cancel_terminates_worker(monkeypatch, tmp_path):
    class Running:
        killed = False
        def poll(self): return 0 if self.killed else None
        def kill(self): self.killed = True
        def wait(self): return 0

    child = Running()
    monkeypatch.setattr(preview.subprocess, 'Popen', lambda *a, **k: child)
    stop = Event()
    stop.set()
    with pytest.raises(InterruptedError):
        preview.run_isolated_preview('video.mp4', 0, 'sub-gaussian:170:20:#000000', [],
                                     False, False, str(tmp_path / 'frame.png'), stop)
    assert child.killed


def test_worker_reports_python_error(tmp_path):
    request, result = tmp_path / 'request.json', tmp_path / 'result.json'
    request.write_text(json.dumps({}), encoding='utf-8')
    assert preview.main([str(request), str(result)]) == 0
    assert 'fatal' in json.loads(result.read_text(encoding='utf-8'))
