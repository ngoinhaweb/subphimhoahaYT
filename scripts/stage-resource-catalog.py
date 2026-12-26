#!/usr/bin/env python3
"""Validate and stage the resource catalog beside a packaged Core executable."""

from __future__ import annotations

import argparse
import os
import runpy
import tempfile
from pathlib import Path


def stage_catalog(manifest: Path, core_dir: Path, *, strict: bool = False) -> Path:
    validator = runpy.run_path(str(Path(__file__).with_name("verify-resource-pack-manifest.py")))
    validator["validate_manifest"](manifest, strict=strict)
    if not core_dir.is_dir():
        raise RuntimeError(f"Core artifact directory does not exist: {core_dir}")

    # The desktop discovers this exact filename beside the executable. Publish
    # atomically so an interrupted packaging step cannot leave a partial catalog.
    destination = core_dir / "RESOURCE-PACKS.json"
    contents = manifest.read_bytes()
    with tempfile.NamedTemporaryFile(dir=core_dir, delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            temporary.write(contents)
        except BaseException:
            temporary.close()
            temporary_path.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary_path, destination)
    finally:
        temporary_path.unlink(missing_ok=True)
    if destination.read_bytes() != contents:
        raise RuntimeError(f"Packaged resource catalog differs from source: {destination}")
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--core-dir", required=True, type=Path)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    print(stage_catalog(args.manifest, args.core_dir, strict=args.strict))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
