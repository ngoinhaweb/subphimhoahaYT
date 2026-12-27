from pathlib import Path

import numpy as np

from haizflow.desktop.lama_controller import _WorkspaceWorker


def test_subtitle_preview_returns_detected_region(tmp_path, monkeypatch):
    frame = np.zeros((40, 80, 3), dtype=np.uint8)
    monkeypatch.setattr("haizflow.pipeline.cleanframe_regions.read_frame", lambda *_: frame)
    monkeypatch.setattr("haizflow.pipeline.huaha_detector.detect_region", lambda _: (20, 80, 50, 10))
    output = tmp_path / "preview.png"
    worker = _WorkspaceWorker("preview", ("input.mp4", 0, "sub", [], False, False, str(output)), None)
    results, finished = [], []
    worker.result.connect(results.append)
    worker.finished.connect(lambda message, ok: finished.append(ok))
    worker.run()
    assert output.exists()
    assert results[0]["detected"] == [[15, 70, 60, 30]]
    assert finished == [True]


def test_missing_detector_keeps_source_preview(tmp_path, monkeypatch):
    monkeypatch.setattr("haizflow.pipeline.cleanframe_regions.read_frame",
                        lambda *_: np.zeros((40, 80, 3), dtype=np.uint8))

    def unavailable(_):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr("haizflow.pipeline.huaha_detector.detect_region", unavailable)
    output = tmp_path / "preview.png"
    worker = _WorkspaceWorker("preview", ("input.mp4", 0, "sub", [], False, False, str(output)), None)
    finished = []
    worker.finished.connect(lambda message, ok: finished.append((message, ok)))
    worker.run()
    assert output.exists()
    assert not finished[0][1] and "model unavailable" in finished[0][0]


def test_removal_is_a_route_not_a_dialog():
    root = Path(__file__).resolve().parents[1] / "src/haizflow/desktop/qml"
    main = (root / "Main.qml").read_text(encoding="utf-8")
    routes = (root / "RouteHost.qml").read_text(encoding="utf-8")
    page = (root / "RemovalWorkspace.qml").read_text(encoding="utf-8")
    assert "root.navigate(root.routeRemoval)" in main
    assert "LamaRemovalDialog" not in main
    assert '"removal-workspace": 15' in routes
    assert "RemovalWorkspace {" in routes
    assert "\nItem {" in page and "AppDialog {" not in page


def test_watermark_detector_uses_stride_aligned_frames(monkeypatch):
    from types import SimpleNamespace
    from haizflow.pipeline.lama_removal import _suggest_text_regions

    class Session:
        def get_inputs(self):
            return [SimpleNamespace(name="image")]

        def run(self, _, inputs):
            tensor = inputs["image"]
            assert tensor.shape[2] % 32 == tensor.shape[3] % 32 == 0
            return [np.zeros((1, 1, tensor.shape[2], tensor.shape[3]), dtype=np.float32)]

    def media_output(command, **kwargs):
        if "format=duration" in command:
            return b"10"
        assert "scale=640:352" in command
        return bytes(640 * 352 * 3)

    monkeypatch.setattr("haizflow.pipeline.huaha_detector.detector", Session)
    monkeypatch.setattr("haizflow.pipeline.lama_removal.subprocess.check_output", media_output)
    assert _suggest_text_regions("sample.mp4") == []
