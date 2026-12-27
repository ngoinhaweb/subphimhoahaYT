"""Conservative, frame-local subtitle confirmation for Gaussian Blur."""
from collections import deque


def _bounds(region, width, height):
    x, y, w, h = region
    return (max(0, round(x * width / 100)), max(0, round(y * height / 100)),
            min(width, round((x + w) * width / 100)), min(height, round((y + h) * height / 100)))


def plausible(frame, region):
    """Require horizontal, outlined light glyphs in the bottom fifth."""
    import numpy as np
    from PIL import Image, ImageFilter

    height, width = frame.shape[:2]
    l, t, r, b = _bounds(region, width, height)
    if not (0 <= l < r <= width and int(height * .80) <= t < b <= height):
        return False
    if r - l < width * .035 or b - t > height * .14 or (r-l) < 1.5*(b-t):
        return False
    # A flat, bright surface extending beyond the candidate is characteristic
    # of letters, pages and signs. Prefer leaving uncertain scene text intact.
    margin = max(4, (b-t)//2)
    el, et, er, eb = max(0, l-margin), max(0, t-margin), min(width, r+margin), min(height, b+margin)
    outer = frame[et:eb, el:er].astype(np.int16)
    ring = np.ones(outer.shape[:2], dtype=bool)
    ring[t-et:b-et, l-el:r-el] = False
    if ring.any():
        surround = outer[ring]
        bright = (surround.mean(axis=1) > 150) & (surround.max(axis=1)-surround.min(axis=1) < 90)
        if bright.mean() > .75 and surround.mean(axis=1).std() < 35:
            return False
    crop = frame[t:b, l:r].astype(np.int16)
    light = (crop.min(axis=2) > 155) & (crop.max(axis=2)-crop.min(axis=2) < 70)
    dark = crop.mean(axis=2) < 85
    if np.count_nonzero(light) < 12 or np.count_nonzero(dark) < 12:
        return False
    # Large light paper surfaces and dark ink are common in scene text.
    if light.mean() > .65 or dark.sum() > light.sum() * 3:
        return False
    near_dark = np.asarray(Image.fromarray(dark.astype('uint8') * 255).filter(ImageFilter.MaxFilter(7))) > 0
    outlined = light & near_dark
    # Require evidence spread horizontally, not a glint or a single edge.
    columns = outlined.any(axis=0)
    return (np.count_nonzero(outlined) >= max(12, int(light.sum() * .30))
            and np.count_nonzero(columns) >= max(6, int((r-l) * .24)))


def _overlap(a, b):
    x, y, w, h = a
    X, Y, W, H = b
    intersection = max(0, min(x+w, X+W)-max(x, X)) * max(0, min(y+h, Y+H)-max(y, Y))
    return intersection / max(1e-6, w*h + W*H - intersection)


def _thumbnail(frame):
    import numpy as np
    from PIL import Image
    return np.asarray(Image.fromarray(frame).convert("L").resize((32, 18)), dtype=np.int16)


def confirmed_frames(frames):
    """Yield each original frame with confirmed bands. Never extrapolate masks.

    Two adjacent detections in the same shot are required. Buffering also
    confirms the first frame of a subtitle without painting earlier frames.
    """
    import numpy as np
    pending = deque()
    previous = None

    def matches(a, b, frame, other_frame):
        from haizflow.pipeline.huaha_masks import _glyph_signature
        import numpy as np
        for x in a:
            for y in b:
                if _overlap(x, y) < .55:
                    continue
                # Compare the actual glyph structure in a common screen-space
                # crop. A persistent box alone can follow faces or documents.
                l, t = max(x[0], y[0]), max(x[1], y[1])
                r, d = min(x[0]+x[2], y[0]+y[2]), min(x[1]+x[3], y[1]+y[3])
                common = (l, t, r-l, d-t)
                p, q = _glyph_signature(frame, common), _glyph_signature(other_frame, common)
                if p is None or q is None or p.shape != q.shape:
                    continue
                union = np.count_nonzero(p | q)
                if union and np.count_nonzero(p & q) / union >= .65:
                    return True
        return False

    def emit():
        frame, bands, shot, before = pending.popleft()
        after = pending[0] if pending else None
        height, width = frame.shape[:2]
        accepted = []
        for band in bands:
            if ((before and before[1] == shot and matches([band], before[0], frame, before[2]))
                    or (after and after[2] == shot and matches([band], after[1], frame, after[0]))):
                accepted.append(band)
        return frame, accepted

    shot = 0
    for frame, regions in frames:
        thumb = _thumbnail(frame)
        if previous is not None and float(np.abs(thumb - previous).mean()) > 28:
            shot += 1
        previous = thumb
        bands = [tuple(r) for r in (regions or ()) if plausible(frame, r)]
        before = (pending[-1][1], pending[-1][2], pending[-1][0]) if pending else None
        pending.append((frame, bands, shot, before))
        if len(pending) >= 2:
            yield emit()
    if pending:
        yield emit()


def restrict_bands(bands, regions, index_seconds, width, height):
    """Manual regions constrain confirmed detections; they never create blur."""
    if not regions:
        return bands
    from haizflow.pipeline.cleanframe_regions import normalize_regions
    selected = normalize_regions(regions, width, height, float("inf"))
    active = [r["box"] for r in selected if r["start"] <= index_seconds < r["end"]]
    return [band for band in bands if any(
        _overlap(band, (l*100/width, t*100/height, (r-l)*100/width, (b-t)*100/height)) >= .25
        for l, t, r, b in active)]
