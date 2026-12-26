"""Regression tests for the catalog consumed by a portable Core build."""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
spec = importlib.util.spec_from_file_location("stage_resource_catalog", ROOT / "scripts/stage-resource-catalog.py")
assert spec and spec.loader
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)
from haizflow.services.resource_packs import ResourcePackManager, _load_release_pack_metadata


class ResourceCatalogPackagingTests(unittest.TestCase):
    def test_staged_catalog_enables_all_processing_archives(self):
        manifest = ROOT / "runtime/resource-pack-manifest.json"
        with tempfile.TemporaryDirectory() as directory:
            core = Path(directory)
            destination = stage.stage_catalog(manifest, core, strict=True)
            self.assertEqual(destination.name, "RESOURCE-PACKS.json")
            self.assertEqual(destination.read_bytes(), manifest.read_bytes())
            with patch("haizflow.core.paths.project_root", return_value=core), \
                 patch("haizflow.core.paths.bundle_root", return_value=core / "_internal"):
                self.assertIn("engine-cpu-py313", _load_release_pack_metadata())
                manager = ResourcePackManager()
                for pack in ("engine-cpu-py313", "engine-cuda128-py313", "engine-vision-onnx"):
                    self.assertTrue(manager.archive_available(pack), pack)
                self.assertTrue(manager.definitions["model-vieneu"].assets)

    def test_invalid_catalog_does_not_replace_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            core = Path(directory)
            destination = core / "RESOURCE-PACKS.json"
            destination.write_bytes(b"previous")
            manifest = core / "invalid.json"
            manifest.write_text(json.dumps({"schema": 1, "protocol_version": 1, "packs": {}}), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                stage.stage_catalog(manifest, core)
            self.assertEqual(destination.read_bytes(), b"previous")


if __name__ == "__main__":
    unittest.main()
