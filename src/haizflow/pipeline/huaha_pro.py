"""Source-pixel subtitle regions and blur strips for Hoa Ha Pro only."""
import math


def expand_bounds(bounds, width, height, margin=4):
    x, y, r, b = bounds
    return (max(0, math.floor(x) - margin), max(0, math.floor(y) - margin),
            min(width, math.ceil(r) + margin), min(height, math.ceil(b) + margin))


def text_bounds(frame, box):
    """Tighten detector padding around light glyphs and their dark outlines."""
    import numpy as np

    height, width = frame.shape[:2]
    x, y, r, b = box
    pad = max(8, min(24, round((b-y)*.25)))
    left, top, right, bottom = max(0, x-pad), max(0, y-pad), min(width, r+pad), min(height, b+pad)
    crop = frame[top:bottom, left:right].astype(np.int16)
    if not crop.size:
        return box
    gray = (crop[:,:,0]*3 + crop[:,:,1]*6 + crop[:,:,2]) // 10
    def dilate(mask, radius):
        # Integral-image dilation is linear in crop size even for wide kernels.
        padded = np.pad(mask.astype(np.int32), radius)
        summed = np.pad(padded, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
        size = radius * 2 + 1
        return (summed[size:, size:] - summed[:-size, size:]
                - summed[size:, :-size] + summed[:-size, :-size]) > 0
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


def detect_lines(frame, session=None):
    from haizflow.pipeline.huaha_detector import detect_region as detect
    return refine_lines(frame, detect(frame, session=session, separate_lines=True))


def refine_lines(frame, found):
    from haizflow.pipeline.lama_removal import region_box

    height, width = frame.shape[:2]
    raw = [region_box(box, width, height) for box in found or ()]
    raw.sort(key=lambda b: b[1])
    regions = []
    for i, box in enumerate(raw):
        x, y, r, b = text_bounds(frame, box)
        # Keep refinement for one line from absorbing its neighbour.
        if i:
            y = max(y, (raw[i-1][3] + box[1]) // 2)
        if i + 1 < len(raw):
            b = min(b, (box[3] + raw[i+1][1]) // 2)
        bounds = x, y, r, b
        if r <= x or b <= y:
            continue
        x, y, r, b = expand_bounds(bounds, width, height)
        regions.append(tuple(100*n/d for n, d in ((x, width), (y, height),
                                                  (r-x, width), (b-y, height))))
    return regions


class BandTracker:
    """Associate per-frame detections using the complete padded image regions."""
    def __init__(self):
        self.previous = []

    def update(self, frame, regions):
        from haizflow.pipeline.huaha_masks import _glyph_signature, _same_glyphs
        height, width = frame.shape[:2]
        current = [(list(region), _glyph_signature(frame, region)) for region in regions]
        if not current:
            # Recover a single missed detection by comparing the entire
            # padded crop at nearby source-pixel positions. Never grow the
            # region or carry an unconfirmed match into a second frame.
            for region, signature in self.previous:
                if signature is None:
                    continue
                x, y, w, h = region
                for dx, dy in sorted(((dx, dy) for dx in range(-8, 9, 2)
                                      for dy in range(-8, 9, 2)),
                                     key=lambda p: p[0]*p[0] + p[1]*p[1]):
                    nx, ny = x + 100*dx/width, y + 100*dy/height
                    if nx < 0 or ny < 0 or nx+w > 100 or ny+h > 100:
                        continue
                    candidate = [nx, ny, w, h]
                    observed = _glyph_signature(frame, candidate)
                    if _same_glyphs(signature, observed):
                        current.append((candidate, observed))
                        break
            self.previous = []  # Never extend an unconfirmed detection twice.
            return [r for r, _ in current]
        for region, signature in current:
            for old, old_signature in self.previous:
                if region == old and _same_glyphs(old_signature, signature):
                    region[:] = old
                    break
        self.previous = current
        return [r for r, _ in current]


def band_settings(metadata):
    import re
    value = metadata.get("band_opacity", 20)
    color = str(metadata.get("band_color", "#000000"))
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        color = "#000000"
    try:
        value = int(value)
    except (ValueError, TypeError):
        value = 20
    return max(0, min(100, value)), color.upper()


def tint(image, opacity, color="black"):
    from PIL import Image

    return Image.blend(image, Image.new(image.mode, image.size, color), max(0, min(100, opacity)) / 100)


def blur_strip(image, strength=200, opacity=20, color="black", box=None):
    """Blur the source pixels first, then apply a translucent color overlay."""
    from PIL import ImageFilter

    if box is None:
        box = (0, 0, *image.size)
    x, y, right, bottom = box
    radius = max(3, min(64, round(min(right-x, bottom-y) * .18))) * max(10, min(200, strength)) / 100
    pad = int(radius * 3 + 1)
    left, top = max(0, x-pad), max(0, y-pad)
    sample = image.crop((left, top, min(image.width, right+pad), min(image.height, bottom+pad)))
    sample = sample.filter(ImageFilter.GaussianBlur(radius))
    return tint(sample.crop((x-left, y-top, right-left, bottom-top)), opacity, color)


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
