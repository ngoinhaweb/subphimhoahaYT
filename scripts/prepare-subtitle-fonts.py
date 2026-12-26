"""Prepare the curated OFL subtitle fonts. Requires fontTools."""
import argparse
import io
import json
import os
from pathlib import Path
import urllib.parse
import urllib.request

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

REVISION = "d50d12f162efc7bde4ce60f64b03949c56c9f317"
FONTS = {
    "Montserrat": ("montserrat", "Montserrat[wght].ttf"),
    "Roboto": ("roboto", "Roboto[wdth,wght].ttf"),
    "Open Sans": ("opensans", "OpenSans[wdth,wght].ttf"),
    "Be Vietnam Pro": ("bevietnampro", "BeVietnamPro-Regular.ttf"),
    "Oswald": ("oswald", "Oswald[wght].ttf"),
    "Lexend": ("lexend", "Lexend[wght].ttf"),
    "Hanken Grotesk": ("hankengrotesk", "HankenGrotesk[wght].ttf"),
    "Yeseva One": ("yesevaone", "YesevaOne-Regular.ttf"),
    "Bangers": ("bangers", "Bangers-Regular.ttf"),
}


def ranges(points):
    result = []
    for point in sorted(points):
        if result and point == result[-1][1] + 1:
            result[-1][1] = point
        else:
            result.append([point, point])
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    assets = Path(__file__).resolve().parents[1] / "src/haizflow/assets"
    directory = assets / "fonts"
    if not args.force:
        missing = [name for name in FONTS if not (directory / (name.replace(" ", "")+"-Regular.ttf")).is_file()]
        if missing:
            raise SystemExit("Missing fonts. Use --force to download: " + ", ".join(missing))
        print("Curated fonts already present. Use --force to regenerate.")
        return
    directory.mkdir(parents=True, exist_ok=True)
    catalog = {}
    for family, (folder, filename) in FONTS.items():
        base = f"https://raw.githubusercontent.com/google/fonts/{REVISION}/ofl/{folder}/"
        def fetch(name):
            return urllib.request.urlopen(base + urllib.parse.quote(name), timeout=90).read()
        font = TTFont(io.BytesIO(fetch(filename)))
        if "fvar" in font:
            axes = {axis.axisTag: (400 if axis.axisTag == "wght" else axis.defaultValue)
                    for axis in font["fvar"].axes}
            font = instantiateVariableFont(font, axes, inplace=True, updateFontNames=True)
        font.save(directory / (family.replace(" ", "")+"-Regular.ttf"))
        (directory / (folder+"-OFL.txt")).write_bytes(fetch("OFL.txt"))
        names = font["name"]
        catalog[family] = {"coverage": ranges(font.getBestCmap()),
                           "qt_family": names.getDebugName(16) or names.getDebugName(1) or family,
                           "ass_family": names.getDebugName(1) or family, "weight": 400}
    for family in ("Verdana", "Helvetica"):
        catalog[family] = {"coverage": [], "qt_family": family, "ass_family": family, "weight": 400}
    (assets / "subtitle-fonts.json").write_text(
        json.dumps({"fonts": catalog}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()
