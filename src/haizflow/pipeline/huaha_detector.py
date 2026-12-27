"""Frame-local text detection using the installed subtitle ONNX model.

The input SRT may be Vietnamese while burned-in text is Chinese. Detection
therefore uses image geometry and the SRT timing, independently of its words.
"""
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def detector():
    import onnxruntime as ort
    from haizflow.core.paths import models_dir
    from haizflow.core.model_integrity import verify_subtitle_ocr_models

    directory = verify_subtitle_ocr_models(models_dir() / "subtitle-ocr")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    return ort.InferenceSession(str(Path(directory) / "subtitle-det.onnx"),
                                sess_options=options, providers=["CPUExecutionProvider"])


def _components(binary):
    """Connected components of a small binary map, using adjacent row runs."""
    import numpy as np

    parents, bounds = [], []

    def find(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    previous = []
    for y, row in enumerate(binary):
        edges = np.flatnonzero(np.diff(np.pad(row.astype(np.int8), (1, 1))))
        current = []
        for left, right in zip(edges[::2], edges[1::2]):
            overlaps = [find(i) for a, b, i in previous if a <= right and left <= b]
            if overlaps:
                i = overlaps[0]
                for j in set(overlaps[1:]) - {i}:
                    j = find(j)
                    if j != i:
                        parents[j] = i
                        a, b, c, d = bounds[j]
                        x, t, r, v = bounds[i]
                        bounds[i] = (min(x, a), min(t, b), max(r, c), max(v, d))
                a, b, c, d = bounds[i]
                bounds[i] = (min(a, int(left)), b, max(c, int(right)), y + 1)
            else:
                i = len(parents)
                parents.append(i)
                bounds.append((int(left), y, int(right), y + 1))
            current.append((left, right, i))
        previous = current
    return [bounds[i] for i in range(len(parents)) if find(i) == i]


def detect_region(frame):
    import numpy as np
    from PIL import Image, ImageFilter

    height, width = frame.shape[:2]
    # Infer only in the lower half, where subtitle candidates are accepted.
    top = int(height * .50)
    crop_height = height - top
    scale = min(640 / min(width, crop_height), 896 / max(width, crop_height))
    w, h = max(32, round(width * scale / 32) * 32), max(32, round(crop_height * scale / 32) * 32)
    image = Image.fromarray(frame[top:]).resize((w, h), Image.Resampling.BILINEAR)
    # RapidOCR's detector expects BGR, normalized with mean and std of 0.5.
    pixels = np.asarray(image, dtype=np.float32)[:, :, ::-1] / 127.5 - 1
    tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])
    session = detector()
    probability = session.run(None, {session.get_inputs()[0].name: tensor})[0][0, 0]
    mh, mw = probability.shape
    # Join characters on a line before selecting plausible subtitle boxes.
    mask = Image.fromarray((probability >= .35).astype(np.uint8) * 255)
    mask = np.asarray(mask.filter(ImageFilter.MaxFilter(7))) > 0
    candidates = []
    for x, y, r, b in _components(mask):
        bw, bh = (r - x) / mw, (b - y) / mh
        cx, cy = (x + r) / (2 * mw), (top + (y + b) / (2 * mh) * crop_height) / height
        if not (.035 <= bw <= .78 and .008 <= bh * crop_height / height <= .10 and .25 <= cx <= .75 and .52 <= cy <= .98):
            continue
        score = float(probability[y:b, x:r].mean())
        if score >= .12:
            candidates.append((x, y, r, b, score))
    if not candidates:
        return None
    # Prefer a substantial centered line; include adjacent lines of similar size.
    anchor = max(candidates, key=lambda c: (c[2] - c[0]) * c[4])
    ax, ay, ar, ab, _ = anchor
    selected = [c for c in candidates if abs((c[1] + c[3] - ay - ab) / (2 * mh)) <= .09
                and abs((c[0] + c[2] - ax - ar) / (2 * mw)) <= .15]
    x, y = max(0, min(c[0] for c in selected) - 2), max(0, min(c[1] for c in selected) - 2)
    r, b = min(mw, max(c[2] for c in selected) + 2), min(mh, max(c[3] for c in selected) + 2)
    return tuple(round(v, 5) for v in (100*x/mw, 100*(top+y/mh*crop_height)/height,
                                      100*(r-x)/mw, 100*(b-y)/mh*crop_height/height))


def expand_subtitle_box(box, width, height, padding=4):
    """Expand normalized coordinates by source pixels, clipped to the frame."""
    x, y, w, h = box
    left = max(0, x * width / 100 - padding)
    top = max(0, y * height / 100 - padding)
    right = min(width, (x+w) * width / 100 + padding)
    bottom = min(height, (y+h) * height / 100 + padding)
    return (100*left/width, 100*top/height, 100*(right-left)/width, 100*(bottom-top)/height)


def expand_subtitle_box(box, width, height, padding=4):
    """Expand normalized coordinates by source pixels, clipped to the frame."""
    x, y, w, h = box
    left = max(0, x * width / 100 - padding)
    top = max(0, y * height / 100 - padding)
    right = min(width, (x+w) * width / 100 + padding)
    bottom = min(height, (y+h) * height / 100 + padding)
    return (100*left/width, 100*top/height, 100*(right-left)/width, 100*(bottom-top)/height)
