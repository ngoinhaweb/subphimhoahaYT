from pathlib import Path

import numpy as np
import pytest

from haizflow.core.subtitle_fonts import FONT_FILES, normalise_subtitle_font
from haizflow.pipeline.lama_removal import region_box, LamaInpainter


def test_region_bounds():
    assert region_box((10, 20, 30, 40), 1000, 500) == (100, 100, 400, 300)
    for region in ((-1, 0, 1, 1), (80, 10, 21, 1), (0, 0, 0, 1)):
        with pytest.raises(ValueError):
            region_box(region, 100, 100)


def test_curated_fonts():
    assert tuple(FONT_FILES) == ("Montserrat", "Roboto", "Open Sans", "Be Vietnam Pro",
        "Oswald", "Verdana", "Helvetica", "Lexend", "Hanken Grotesk", "Yeseva One", "Bangers")
    assert normalise_subtitle_font("unknown") == "Be Vietnam Pro"


def test_lama_is_visible_and_installs_ocr_dependency():
    from types import SimpleNamespace
    from haizflow.desktop.resource_pack_controller import ResourcePackController
    from haizflow.services.resource_packs import ResourcePackManager

    manager = ResourcePackManager()
    assert manager.definitions["model-lama-inpainting"].dependencies == ("model-subtitle-ocr",)
    host = SimpleNamespace(_settings_language="vi")
    rows = [{"packId": k, "status": "missing", "downloadSize": 1} for k in manager.definitions]
    controller = SimpleNamespace(_host=host, manager=manager, model=SimpleNamespace(_rows=rows),
        _supporting_packs=lambda _: ["engine-vision-onnx", "model-subtitle-ocr"],
        _hardware_compatibility=lambda _: (True, ""), _storage_mutating=lambda: False)
    manager.status = lambda _: "missing"
    manager.archive_available = lambda pack: pack == "engine-vision-onnx"
    manager.download_bytes = lambda _: 1
    controller._display_context = lambda: {}
    row = next(r for r in ResourcePackController.displayRows.fget(controller)
               if r["packId"] == "model-lama-inpainting")
    assert row["group"] == "image" and row["canInstall"]
    assert ResourcePackController._supporting_packs(controller, "model-lama-inpainting") == [
        "engine-vision-onnx", "model-subtitle-ocr"]


def test_inpainting_changes_only_mask():
    class FakeSession:
        def get_inputs(self):
            from types import SimpleNamespace
            return [SimpleNamespace(name="image"), SimpleNamespace(name="mask")]
        def run(self, outputs, inputs):
            assert inputs["image"].shape == (1, 3, 512, 512)
            assert inputs["mask"].sum() > 0
            return [np.full((1, 3, 512, 512), 123, dtype=np.float32)]

    inpainter = LamaInpainter.__new__(LamaInpainter)
    inpainter.session = FakeSession()
    frame = np.zeros((100, 200, 3), dtype=np.uint8)
    result = inpainter.apply(frame, (50, 30, 100, 50))
    assert np.all(result[30:50, 50:100] == 123)
    result[30:50, 50:100] = 0
    assert np.array_equal(result, frame)
