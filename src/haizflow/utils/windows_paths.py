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


def executable_path(path: Path) -> Path:
    """Prefer a shorter Windows executable path for frozen engine imports."""
    if os.name != "nt":
        return path
    import ctypes

    get_short = ctypes.windll.kernel32.GetShortPathNameW
    get_short.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
    get_short.restype = ctypes.c_uint32
    buffer = ctypes.create_unicode_buffer(32768)
    length = get_short(str(path), buffer, len(buffer))
    return Path(buffer.value) if 0 < length < len(buffer) else path
