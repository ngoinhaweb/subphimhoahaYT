"""Discover prior local portable resource stores without copying model payloads."""
import json
import os
from functools import lru_cache
from pathlib import Path


def _local_directory(path):
    try:
        return (path.is_absolute() and not str(path).startswith("\\\\")
                and not path.is_symlink() and not getattr(path, "is_junction", lambda: False)()
                and path.is_dir())
    except OSError:
        return False


def resource_score(root):
    """Cheap discovery only. Pack status still verifies pinned files before use."""
    if not _local_directory(root):
        return 0
    try:
        engines = sum(1 for p in (root / "engines").glob("*/[0-9]*/complete.json")
                      if p.is_file() and ((p.parent / "engine.json").is_file()
                      or (p.parent.parent.name == "engine-lama-cuda"
                          and (p.parent / "onnxruntime/__init__.py").is_file())))
        model_root = root / "models"
        models = sum(1 for pattern in (".haizflow-*-integrity.json", "*/.haizflow-*-integrity.json",
                                       "*/*/.haizflow-*-integrity.json")
                     for p in model_root.glob(pattern) if p.is_file())
        # Do not count an empty runtime or incomplete download as an installation.
        return engines * 4 + models
    except OSError:
        return 0


def registry_path():
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "HaizFlow" / "resource-locations.json" if local else None


@lru_cache(maxsize=16)
def portable_project_directories(core):
    """Read prior nearby portable indexes without modifying the old installation."""
    roots = set()
    candidates = []
    for parent in list(Path(core).parents)[:4]:
        for build in parent.glob("HaizFlow*"):
            if build.is_dir() and not build.is_symlink() and not getattr(build, "is_junction", lambda: False)():
                candidates.extend((build / "runtime" / "data", build / "HaizFlowCore" / "runtime" / "data",
                                   build / "dist" / "HaizFlowCore" / "runtime" / "data"))
    for directory in dict.fromkeys(candidates):
        for name in ("project-roots.json", "projects.json"):
            try:
                path = directory / name
                if path.stat().st_size > 8 * 1024 * 1024:
                    continue
                data = json.loads(path.read_text(encoding="utf-8"))
                for item in data if isinstance(data, list) else []:
                    value = item.get("project_directory") if isinstance(item, dict) else item
                    if isinstance(value, str) and Path(value).is_absolute() and not value.startswith("\\\\"):
                        roots.add(value)
            except (OSError, ValueError, TypeError):
                continue
    return tuple(sorted(roots, key=str.lower))


def remember_location(root):
    """Remember only local stores with installed resources; never move files."""
    path = registry_path()
    root = Path(root).resolve()
    if path is None or not resource_score(root):
        return
    try:
        try:
            values = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            values = []
        values = values if isinstance(values, list) else []
        values = [str(root), *(v for v in values if isinstance(v, str) and v != str(root))][:32]
        path.parent.mkdir(parents=True, exist_ok=True)
        import tempfile
        fd, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(values, stream, ensure_ascii=False)
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
    except OSError:
        pass


@lru_cache(maxsize=16)
def discover_resource_store(core, default):
    """Search registered stores and nearby HaizFlow portable builds only."""
    core, default = Path(core), Path(default)
    candidates = [default]
    for parent in (core, *list(core.parents)[:4]):
        candidates.append(parent / "HaizFlowResources")
    registry = registry_path()
    if registry:
        try:
            values = json.loads(registry.read_text(encoding="utf-8"))
            if isinstance(values, list):
                candidates.extend(Path(v) for v in values if isinstance(v, str) and Path(v).is_absolute())
        except (OSError, ValueError):
            pass
    for parent in list(core.parents)[:4]:
        try:
            for build in parent.glob("HaizFlow*"):
                if build.is_dir() and not build.is_symlink() and not getattr(build, "is_junction", lambda: False)():
                    candidates.extend((build / "runtime", build / "HaizFlowCore" / "runtime",
                                       build / "dist" / "HaizFlowCore" / "runtime"))
            candidates.append(parent / "HaizFlowCore" / "runtime")
        except OSError:
            continue
    for path in tuple(candidates):
        if path.name.lower() == path.parent.name.lower() == "haizflowresources":
            candidates.append(path.parent)
    # Prefer the current store in a tie. Integrity is checked by the pack manager.
    return max(dict.fromkeys(candidates), key=resource_score)
