"""Only the requested subtitle families remain bundled."""
from haizflow.core.subtitle_fonts import FONT_DIRECTORY, FONT_FILES

def test_only_curated_font_files_are_distributed():
    expected = {v for v in FONT_FILES.values() if not v.startswith("@system:")}
    actual = {p.name for p in FONT_DIRECTORY.iterdir() if p.suffix.lower() in {".ttf", ".otf"}}
    assert actual == expected
