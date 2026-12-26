"""Curated subtitle families shared by preview and export."""
import json
import os
import struct
import unicodedata
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path

FONT_DIRECTORY = Path(__file__).resolve().parents[1] / "assets/fonts"
FONT_POLICY_VERSION = "hoaha-curated-v3"
FONT_FILES = {
    "Montserrat": "Montserrat-Regular.ttf", "Roboto": "Roboto-Regular.ttf",
    "Open Sans": "OpenSans-Regular.ttf", "Be Vietnam Pro": "BeVietnamPro-Regular.ttf",
    "Oswald": "Oswald-Regular.ttf", "Verdana": "@system:verdana.ttf",
    "Helvetica": "@system:Helvetica.ttf", "Lexend": "Lexend-Regular.ttf",
    "Hanken Grotesk": "HankenGrotesk-Regular.ttf", "Yeseva One": "YesevaOne-Regular.ttf",
    "Bangers": "Bangers-Regular.ttf",
}
FONT_SAMPLES = {"vi": "Xin chào bạn!", "en": "Every word tells a story.",
                "zh": "一起开始新的故事。", "ja": "新しい物語", "ko": "새로운 이야기"}

def font_language(language):
    return str(language or "vi").lower().replace("_", "-").split("-")[0]

def normalise_subtitle_font(family):
    return next((n for n in FONT_FILES if n.casefold() == str(family or "").strip().casefold()), "Be Vietnam Pro")

@lru_cache(maxsize=1)
def font_catalog():
    return json.loads((FONT_DIRECTORY.parent / "subtitle-fonts.json").read_text("utf-8"))["fonts"]

def bundled_font_path(family):
    name = FONT_FILES.get(family)
    if not name:
        return None
    if name.startswith("@system:"):
        return _system_font_path(family, name.split(":", 1)[1])
    return FONT_DIRECTORY / name


@lru_cache(maxsize=4)
def _system_font_path(family, filename):
    directory = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    direct = directory / filename
    if direct.is_file():
        return direct
    try:
        import winreg
    except ImportError:
        return None
    key_name = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, key_name) as key:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    title, value, _ = winreg.EnumValue(key, i)
                    title = str(title).split(" (", 1)[0].strip()
                    if title.casefold() not in {family.casefold(), (family + " Regular").casefold()}:
                        continue
                    path = Path(str(value))
                    if not path.is_absolute():
                        roots = [directory, Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Windows/Fonts"]
                        path = next((r / path for r in roots if (r / path).is_file()), path)
                    if path.is_file():
                        return path
        except OSError:
            continue
    return None


@lru_cache(maxsize=4)
def _system_cmap(path, size, modified):
    """Read Unicode cmap format 4/12 from a locally installed TTF or OTF."""
    del size, modified
    data = Path(path).read_bytes()
    u16 = lambda offset: struct.unpack_from(">H", data, offset)[0]
    u32 = lambda offset: struct.unpack_from(">I", data, offset)[0]
    try:
        table = next(u32(12+i*16+8) for i in range(u16(4)) if data[12+i*16:16+i*16] == b"cmap")
        points = set()
        for i in range(u16(table+2)):
            rec = table+4+i*8
            if u16(rec) not in (0, 3):
                continue
            sub = table+u32(rec+4)
            fmt = u16(sub)
            if fmt == 12:
                for j in range(u32(sub+12)):
                    start, end, glyph = struct.unpack_from(">III", data, sub+16+j*12)
                    if end <= 0x10ffff:
                        points.update(range(start+(glyph == 0), end+1))
            elif fmt == 4:
                n = u16(sub+6)//2
                ends, starts, deltas, offsets = sub+14, sub+16+2*n, sub+16+4*n, sub+16+6*n
                for j in range(n):
                    start, end, delta, offset = u16(starts+2*j), u16(ends+2*j), u16(deltas+2*j), u16(offsets+2*j)
                    for c in range(start, min(end, 0xfffe)+1):
                        glyph = ((c+delta)&0xffff) if not offset else u16(offsets+2*j+offset+2*(c-start))
                        if offset and glyph:
                            glyph = (glyph+delta)&0xffff
                        if glyph:
                            points.add(c)
        return points
    except (struct.error, StopIteration, IndexError):
        return set()

@lru_cache(maxsize=len(FONT_FILES))
def _coverage(family):
    ranges = font_catalog()[family]["coverage"]
    return tuple(a for a, _ in ranges), tuple(b for _, b in ranges)

def covers_text(family, text):
    if family not in FONT_FILES:
        return False
    system_points = None
    if FONT_FILES[family].startswith("@system:"):
        path = bundled_font_path(family)
        if path is None:
            return False
        stat = path.stat()
        system_points = _system_cmap(str(path), stat.st_size, stat.st_mtime_ns)
    starts, ends = _coverage(family)
    for char in unicodedata.normalize("NFC", text):
        if char.isspace() or unicodedata.category(char).startswith("C"):
            continue
        if system_points is not None:
            if ord(char) not in system_points:
                return False
            continue
        index = bisect_right(starts, ord(char)) - 1
        if index < 0 or ord(char) > ends[index]:
            return False
    return True

def font_supports_language(family, language):
    return covers_text(family, FONT_SAMPLES.get(font_language(language), FONT_SAMPLES["en"]))

def caption_region(text="", language="", requested="Bangers"):
    return font_language(language)

def subtitle_font_for_text(text="", language="", requested="Bangers"):
    requested = normalise_subtitle_font(requested)
    path = bundled_font_path(requested)
    if path and path.is_file() and covers_text(requested, text):
        return requested
    return "Be Vietnam Pro"

def font_choices(language="vi", sample=""):
    text = sample or FONT_SAMPLES.get(font_language(language), FONT_SAMPLES["en"])
    return [{"family": name, "effective": subtitle_font_for_text(text, language, name),
             "sample": text, "category": "serif" if name == "Yeseva One" else
             "display" if name == "Bangers" else "sans"} for name in FONT_FILES]

def resolved_subtitle_style(style, text="", language=""):
    return style.model_copy(update={"font_family": subtitle_font_for_text(text, language, style.font_family)})

def ass_font_family(family):
    spec = font_catalog().get(family)
    return spec.get("ass_family", family) if spec else family
