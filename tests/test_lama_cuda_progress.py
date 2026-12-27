import io
import json
from types import SimpleNamespace

import numpy as np


def test_cuda_sub_render_skips_empty_frames_and_reports_progress(tmp_path, monkeypatch):
    from haizflow.pipeline import lama_removal, lama_cuda, huaha_lama_inpainting
    from haizflow.core import model_integrity

    source = tmp_path / "input.mp4"
    source.touch()
    output = tmp_path / "output.mp4"
    frames = [np.full((8, 12, 3), i, dtype=np.uint8) for i in range(4)]
    calls, reports = [], []

    class FakeCuda:
        lama = detector = object()
        def __init__(self, *args): pass
        def close(self): calls.append("closed")

    class FakeInpainter:
        def __init__(self, session): pass
        def apply(self, frame, box):
            calls.append(int(frame[0, 0, 0]))
            return frame

    class Encoder:
        def __init__(self): self.stdin = io.BytesIO()
        def wait(self): return 0
        def poll(self): return 0

    monkeypatch.setattr(lama_cuda, "LamaCuda", FakeCuda)
    monkeypatch.setattr(model_integrity, "verify_subtitle_ocr_models", lambda p: p)
    monkeypatch.setattr(huaha_lama_inpainting, "SubtitleInpainter", FakeInpainter)
    monkeypatch.setattr(huaha_lama_inpainting, "subtitle_box",
                        lambda f, **kw: (1, 1, 4, 4) if int(f[0, 0, 0]) in (1, 3) else None)
    monkeypatch.setattr(lama_removal, "_binary", lambda name: name)
    probe = {"streams": [{"codec_type": "video", "width": 12, "height": 8,
                          "avg_frame_rate": "2/1", "nb_frames": "4"}],
             "format": {"duration": "2"}}
    monkeypatch.setattr(lama_removal.subprocess, "check_output", lambda *a, **k: json.dumps(probe))
    monkeypatch.setattr(lama_removal.subprocess, "Popen", lambda *a, **k: Encoder())
    import haizflow.pipeline.huaha_masks as masks
    monkeypatch.setattr(masks, "_frames", lambda *a: iter(frames))
    lama_removal.remove_video(source, output, "sub", [], tmp_path / "lama.onnx", stats=reports.append)
    assert sorted(c for c in calls if isinstance(c, int)) == [1, 3]
    assert calls[-1] == "closed" and output.exists()
    assert reports[0]["percent"] == 0
    assert reports[-1]["percent"] == 100
    assert reports[-1]["frame"] == reports[-1]["total"] == 4
    assert reports[-1]["detected"] == reports[-1]["skipped"] == 2
    assert [r["percent"] for r in reports] == sorted(r["percent"] for r in reports)


def test_cuda_session_proxy_preserves_input_names():
    from haizflow.pipeline.lama_cuda import CudaSession
    worker = SimpleNamespace(run=lambda model, inputs: (model, inputs))
    session = CudaSession(worker, "lama", ["image", "mask"])
    assert [i.name for i in session.get_inputs()] == ["image", "mask"]
    assert session.run(None, {"image": 1}) == [("lama", {"image": 1})]
