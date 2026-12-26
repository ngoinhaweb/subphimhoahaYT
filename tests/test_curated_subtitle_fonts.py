"""The curated subtitle font policy."""
import unicodedata
import pytest
from haizflow.core.subtitle_fonts import (FONT_FILES, bundled_font_path, covers_text,
    font_choices, subtitle_font_for_text)
from haizflow.schemas.video import SubtitleStyle
from haizflow.schemas.editor import EditorTextStyle

@pytest.mark.parametrize("family", FONT_FILES)
def test_font_selection_round_trips(family):
    style = SubtitleStyle(font_family=family)
    assert SubtitleStyle.model_validate_json(style.model_dump_json()).font_family == family
    editor = EditorTextStyle(style_id="test", font_family=family)
    assert EditorTextStyle.model_validate_json(editor.model_dump_json()).font_family == family

@pytest.mark.parametrize("family", [f for f in FONT_FILES if not FONT_FILES[f].startswith("@system:")])
def test_bundled_faces_cover_vietnamese(family):
    text = "Đặng Thị Mỹ, những ước mơ!"
    assert bundled_font_path(family).is_file()
    assert covers_text(family, unicodedata.normalize("NFD", text))
    assert subtitle_font_for_text(text, "vi", family) == family

def test_choices_are_curated_in_all_languages():
    for language in ("vi", "en", "ja", "ko", "zh"):
        assert [r["family"] for r in font_choices(language)] == list(FONT_FILES)
