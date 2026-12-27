"""Gaussian subtitle strips for the standalone removal workspace only."""
from dataclasses import dataclass

@dataclass(frozen=True)
class GaussianSettings:
    strength: int = 200
    opacity: int = 20
    color: str = "#000000"

def settings_from_mode(mode):
    import re
    parts = mode.split(":")
    try:
        strength = max(0, min(200, int(parts[1])))
        opacity = max(0, min(100, int(parts[2])))
        color = parts[3] if re.fullmatch(r"#[0-9a-fA-F]{6}", parts[3]) else "#000000"
        return GaussianSettings(strength, opacity, color)
    except (IndexError, ValueError):
        return GaussianSettings()

def apply_bands(frame, regions, settings):
    import numpy as np
    from PIL import Image
    from haizflow.pipeline.huaha_pro import blur_strip
    h, w = frame.shape[:2]
    source = Image.fromarray(frame)
    result = frame.copy()
    for x, y, bw, bh in regions:
        l, t = max(0, round(x*w/100)), max(0, round(y*h/100))
        r, b = min(w, round((x+bw)*w/100)), min(h, round((y+bh)*h/100))
        if r <= l or b <= t:
            continue
        if settings.strength:
            patch = blur_strip(source, settings.strength, settings.opacity, settings.color, (l,t,r,b))
        else:
            from haizflow.pipeline.huaha_pro import tint
            patch = tint(source.crop((l,t,r,b)), settings.opacity, settings.color)
        result[t:b,l:r] = np.asarray(patch)
    return result

def detect_bands(frame):
    from haizflow.pipeline.huaha_pro import detect_lines
    return detect_lines(frame) or []
