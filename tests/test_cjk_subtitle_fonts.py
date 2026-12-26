"""Unsupported glyphs use the configured safe subtitle fallback."""
import pytest
from haizflow.core.subtitle_fonts import subtitle_font_for_text, caption_region

@pytest.mark.parametrize("language,text", [("zh", "今天的天气真好。"),
    ("ja", "今日は元気です！"), ("ko", "오늘도 좋은 하루!")])
def test_unsupported_scripts_use_curated_fallback(language, text):
    assert subtitle_font_for_text(text, language, "Montserrat") == "Be Vietnam Pro"
    assert caption_region(text, language) == language
