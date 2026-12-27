"""Source-pixel subtitle regions and white tint for Hoa Ha Pro only."""
import math


def expand_bounds(bounds, width, height, margin=4):
    x, y, r, b = bounds
    return (max(0, math.floor(x) - margin), max(0, math.floor(y) - margin),
            min(width, math.ceil(r) + margin), min(height, math.ceil(b) + margin))


def text_bounds(frame, box):
    """Tighten detector padding around light glyphs and their dark outlines."""
    import numpy as np
    from PIL import Image, ImageFilter

    height, width = frame.shape[:2]
    x, y, r, b = box
    pad = max(8, min(24, round((b-y)*.25)))
    left, top, right, bottom = max(0, x-pad), max(0, y-pad), min(width, r+pad), min(height, b+pad)
    crop = frame[top:bottom, left:right].astype(np.int16)
    if not crop.size:
        return box
    gray = (crop[:,:,0]*3 + crop[:,:,1]*6 + crop[:,:,2]) // 10
    def dilate(mask, radius):
        image = Image.fromarray(mask.astype(np.uint8)*255)
        return np.asarray(image.filter(ImageFilter.MaxFilter(radius*2+1))) > 0
    dark = gray < 85
    light = (crop.min(axis=2) > 155) & (crop.max(axis=2)-crop.min(axis=2) < 75) & dilate(dark, 4)
    seed = np.zeros(light.shape, dtype=bool)
    seed[y-top:b-top, x-left:r-left] = light[y-top:b-top, x-left:r-left]
    light &= dilate(seed, pad)
    if np.count_nonzero(light) < 12:
        return box
    outline = dark & dilate(light, 3)
    ys, xs = np.nonzero(light | outline)
    return left+int(xs.min()), top+int(ys.min()), left+int(xs.max())+1, top+int(ys.max())+1


def detect_region(frame):
    from haizflow.pipeline.huaha_detector import detect_region as detect
    from haizflow.pipeline.lama_removal import region_box

    height, width = frame.shape[:2]
    found = detect(frame)
    if not found:
        return None
    raw = region_box(found, width, height)
    bounds = text_bounds(frame, raw)
    x, y, r, b = expand_bounds(bounds, width, height)
    return tuple(100 * n / d for n, d in ((x, width), (y, height),
                                          (r-x, width), (b-y, height)))


def tint(image, opacity):
    from PIL import Image

    alpha = max(0, min(100, float(opacity))) / 100
    return Image.blend(image, Image.new(image.mode, image.size, "white"), alpha)


class SubtitleTracker:
    """Verify the whole previous padded region and rescan for changing lines.

    Every frame is scanned as well, since a longer line can extend beyond the
    previous region while its overlapping glyphs remain unchanged.
    """
    def __init__(self):
        self.region = None
        self.signature = None

    def locate(self, frame):
        from haizflow.pipeline.huaha_masks import _glyph_signature, _same_glyphs

        candidate = detect_region(frame)
        if candidate is None:
            self.region = self.signature = None
            return None
        current = _glyph_signature(frame, self.region) if self.region else None
        if candidate == self.region and _same_glyphs(self.signature, current):
            return self.region
        self.region = candidate
        self.signature = _glyph_signature(frame, candidate)
        return candidate
