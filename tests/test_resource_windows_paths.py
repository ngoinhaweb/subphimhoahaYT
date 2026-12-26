"""Resource extraction must work under long Windows installation paths."""

import os
import zipfile

import pytest

from haizflow.services.resource_packs import ResourcePackError, ResourcePackManager
from haizflow.utils.atomic_file import replace_with_retry
from haizflow.utils.windows_paths import filesystem_path


def test_extract_long_nested_resource_path(tmp_path):
    archive = tmp_path / "pack.zip"
    relative = "/".join(["nested" * 9] * 5 + ["license.txt"])
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(relative, b"license")
    destination = tmp_path / "staging"
    destination.mkdir()
    ResourcePackManager._safe_extract_zip(archive, destination)
    assert filesystem_path(destination / relative).read_bytes() == b"license"


@pytest.mark.parametrize("name", ["../escape", "C:/escape", "bad/../../escape"])
def test_extract_still_rejects_unsafe_paths(tmp_path, name):
    archive = tmp_path / "pack.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(name, b"bad")
    if name == "bad/../../escape":
        # zipfile normalizes Windows separators when writing. Construct an
        # archive with a literal backslash in both filename headers.
        archive.write_bytes(archive.read_bytes().replace(b"bad/../../escape", b"bad\\..\\..\\escape"))
    with pytest.raises(ResourcePackError):
        ResourcePackManager._safe_extract_zip(archive, tmp_path / "staging")


def test_replace_retries_a_transient_lock(tmp_path, monkeypatch):
    source, target = tmp_path / "part", tmp_path / "final"
    source.write_bytes(b"complete")
    original = os.replace
    calls = []

    def locked_once(src, dst):
        calls.append(1)
        if len(calls) == 1:
            raise PermissionError("temporary lock")
        return original(src, dst)

    monkeypatch.setattr(os, "replace", locked_once)
    replace_with_retry(source, target)
    assert len(calls) == 2
    assert target.read_bytes() == b"complete"
