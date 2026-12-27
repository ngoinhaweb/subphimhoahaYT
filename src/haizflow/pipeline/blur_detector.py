"""Lightweight text proposals for the Hoa Ha blur path only.

Adaptive contrast and line projections propose candidates; the existing OCR
detector confirms them before any pixels are blurred.
"""


def text_signature(frame):
    import numpy as np
    from PIL import Image, ImageFilter

    h, w = frame.shape[:2]
    band = Image.fromarray(frame[h // 2:]).convert('L')
    width = min(480, w)
    height = max(16, round(band.height * width / w))
    band = band.resize((width, height), Image.Resampling.BILINEAR)
    gray = np.asarray(band, dtype=np.int16)
    local = np.asarray(band.filter(ImageFilter.BoxBlur(4)), dtype=np.int16)
    # Bright strokes with local contrast, typical of outlined subtitles.
    strokes = (gray > 145) & (gray - local > 18)
    rows = strokes.sum(axis=1)
    candidate = bool((rows >= max(5, width // 45)).sum() >= 2)
    # Exact mask equality is required for reuse; scene changes invalidate it.
    return candidate, np.packbits(strokes).tobytes()


class BlurDetector:
    def __init__(self, confirm):
        self.confirm = confirm
        self.signature = None
        self.box = None
        self.index = 0

    def detect(self, frame):
        candidate, signature = text_signature(frame)
        self.index += 1
        # Periodic full detection also covers dark or unusual subtitle styles.
        if signature == self.signature and self.index % 12:
            return self.box
        if candidate or self.index % 12 == 1:
            self.box = self.confirm(frame)
        else:
            self.box = None
        self.signature = signature
        return self.box
