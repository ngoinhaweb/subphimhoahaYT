"""Paths for Python filesystem I/O on Windows installations with long roots."""

from __future__ import annotations

import os
from pathlib import Path


def filesystem_path(path: Path) -> Path:
    """Use the extended-length Windows form for an already validated absolute path.

    Callers must validate containment before converting paths. This form is for
    filesystem I/O only, and should not be passed to external programs.
    """
    if os.name != "nt":
        return path
    absolute = str(path.absolute())
    if absolute.startswith("\\\\?\\"):
        return Path(absolute)
    if absolute.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + absolute[2:])
    return Path("\\\\?\\" + absolute)
