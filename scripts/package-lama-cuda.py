"""Package a built LaMaCuda directory and pin its offline resource manifest."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("runtime", type=Path)
    parser.add_argument("offline", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    args.offline.mkdir(parents=True, exist_ok=True)
    (args.runtime / "engine.json").write_text(json.dumps({
        "pack_id": "engine-lama-cuda", "profile": "lama-cuda", "version": "1",
        "protocol_version": 1, "smoke_command": ["LaMaCuda.exe", "--smoke"],
        "rpc_command": ["LaMaCuda.exe"],
    }, indent=2), encoding="utf-8")
    archive = args.offline / "engine-lama-cuda-1.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=1, allowZip64=True) as out:
        for path in sorted(args.runtime.rglob("*")):
            if path.is_file():
                out.write(path, path.relative_to(args.runtime).as_posix())
    digest = hashlib.file_digest(archive.open("rb"), "sha256").hexdigest()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    manifest["packs"]["engine-lama-cuda"] = {
        "version": "1", "offline_archive": archive.name, "sha256": digest,
        "download_size": archive.stat().st_size,
        "installed_size": sum(p.stat().st_size for p in args.runtime.rglob("*") if p.is_file()),
    }
    args.manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(archive, digest, flush=True)


if __name__ == "__main__":
    main()
