"""Source-resolution subtitle masks and tiled LaMa inference for Hoa Ha."""
class VerifiedSubtitleTracker:
    """Update the padded box only when text is detected in the current frame."""
    def locate(self, frame, box):
        return subtitle_box(frame, box)


def subtitle_box(frame, reference=None, session=None):
    from haizflow.pipeline.huaha_detector import detect_region
    from haizflow.pipeline.lama_removal import region_box

    height, width = frame.shape[:2]
    found = detect_region(frame, session) if session is not None else detect_region(frame)
    if not found:
        return None
    raw = region_box(found, width, height)
    bounds = outlined_text_bounds(frame, raw)
    x, y, r, b = bounds
    candidate = (max(0, x-4), max(0, y-4), min(width, r+4), min(height, b+4))
    if reference:
        x, y, r, b = candidate
        left, top, right, bottom = reference
        horizontal = max(24, round(width * .20))
        vertical = max(24, round(height * .12))
        if r < left - horizontal or x > right + horizontal or b < top - vertical or y > bottom + vertical:
            return None
    return candidate


def outlined_text_bounds(frame, box):
    """Include the dark outline around the light subtitle strokes."""
    import numpy as np

    def dilate(mask, radius):
        padded = np.pad(mask.astype(np.int32), radius)
        integral = np.pad(padded, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
        size = 2 * radius + 1
        return (integral[size:, size:] - integral[:-size, size:]
                - integral[size:, :-size] + integral[:-size, :-size]) > 0

    height, width = frame.shape[:2]
    x, y, r, b = box
    margin = max(8, min(24, round((b-y)*.25)))
    left, top = max(0, x-margin), max(0, y-margin)
    right, bottom = min(width, r+margin), min(height, b+margin)
    crop = frame[top:bottom, left:right].astype(np.int16)
    gray = (crop[:, :, 0]*3 + crop[:, :, 1]*6 + crop[:, :, 2]) // 10
    light = (crop.min(axis=2) > 155) & (crop.max(axis=2)-crop.min(axis=2) < 75)
    dark_near = dilate(gray < 85, 4)
    light &= dark_near
    # Require light strokes to touch the detector's original bounds.
    seed = np.zeros(light.shape, dtype=bool)
    seed[y-top:b-top, x-left:r-left] = light[y-top:b-top, x-left:r-left]
    nearby = dilate(seed, margin)
    light &= nearby
    if np.count_nonzero(light) < 12:
        return box
    outline = (gray < 85) & dilate(light, 4)
    ys, xs = np.nonzero(light | outline)
    return (min(x, left+int(xs.min())), min(y, top+int(ys.min())),
            max(r, left+int(xs.max())+1), max(b, top+int(ys.max())+1))


def subtitle_mask(size, boxes):
    """Build the exact source-pixel mask shown in preview and passed to LaMa."""
    from PIL import Image, ImageDraw

    mask = Image.new("L", size)
    draw = ImageDraw.Draw(mask)
    for left, top, right, bottom in boxes:
        if right > left and bottom > top:
            draw.rectangle((left, top, right - 1, bottom - 1), fill=255)
    return mask


def _tiles(box, width, height):
    left, top, right, bottom = box
    text_height = bottom - top
    core_width = max(128, min(384, round(text_height * 3)))
    margin = max(32, round(text_height * 1.5))
    for start in range(left, right, max(1, core_width * 3 // 4)):
        end = min(right, start + core_width)
        crop = (max(0, start - margin), max(0, top - margin),
                min(width, end + margin), min(height, bottom + margin))
        yield (start, top, end, bottom), crop
        if end == right:
            break


class SubtitleInpainter:
    def __init__(self, session):
        self.session = session

    def _predict(self, frame, box, core, crop, context_scale=1):
        import numpy as np
        from PIL import Image

        left, top, right, bottom = crop
        if context_scale > 1:
            height, width = frame.shape[:2]
            pad = round(max(bottom - top, right - left) * (context_scale - 1) / 2)
            left, top = max(0, left-pad), max(0, top-pad)
            right, bottom = min(width, right+pad), min(height, bottom+pad)
        image = frame[top:bottom, left:right]
        mask = np.asarray(subtitle_mask((right-left, bottom-top),
            [(box[0]-left, box[1]-top, box[2]-left, box[3]-top)]))
        crop_height, crop_width = image.shape[:2]
        scale = min(512 / crop_width, 512 / crop_height)
        scaled_width = max(1, min(512, round(crop_width * scale)))
        scaled_height = max(1, min(512, round(crop_height * scale)))
        offset_x, offset_y = (512-scaled_width)//2, (512-scaled_height)//2
        resized = np.asarray(Image.fromarray(image).resize((scaled_width, scaled_height), Image.Resampling.BICUBIC))
        resized_mask = np.asarray(Image.fromarray(mask).resize((scaled_width, scaled_height), Image.Resampling.NEAREST))
        # Extend the image borders into the unused part of the model input.
        padding = ((offset_y, 512-scaled_height-offset_y), (offset_x, 512-scaled_width-offset_x))
        canvas = np.pad(resized, (*padding, (0, 0)), mode="edge")
        mask_canvas = np.pad(resized_mask, padding, mode="edge")
        inputs = {"image": np.ascontiguousarray(canvas.transpose(2, 0, 1)[None], dtype=np.float32) / 255,
                  "mask": (mask_canvas[None, None] > 0).astype(np.float32)}
        prediction = self.session.run(None, inputs)[0][0].transpose(1, 2, 0)
        patch = Image.fromarray(np.clip(prediction, 0, 255).astype(np.uint8))
        patch = patch.crop((offset_x, offset_y, offset_x+scaled_width, offset_y+scaled_height))
        patch = np.asarray(patch.resize((crop_width, crop_height), Image.Resampling.BICUBIC))
        x, y, r, b = core
        return patch[y-top:b-top, x-left:r-left]

    def apply(self, frame, box):
        import numpy as np

        height, width = frame.shape[:2]
        result = frame.copy()
        left, top, right, bottom = box
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            return result
        total = np.zeros((bottom-top, right-left, 3), dtype=np.float32)
        weights = np.zeros((bottom-top, right-left, 1), dtype=np.float32)
        for core, crop in _tiles(box, width, height):
            x, y, r, b = core
            prediction = self._predict(frame, box, core, crop)
            original = frame[y:b, x:r]
            score = self._residual_score(original, prediction)
            if score > .35:
                retry = self._predict(frame, box, core, crop, context_scale=1.6)
                if self._residual_score(original, retry) < score:
                    prediction = retry
            ramp = np.minimum(np.arange(1, r-x+1), np.arange(r-x, 0, -1)).astype(np.float32)
            ramp = np.minimum(ramp, max(1, (r-x)//4))[None, :, None]
            total[:, x-left:r-left] += prediction * ramp
            weights[:, x-left:r-left] += ramp
        result[top:bottom, left:right] = np.clip(total / np.maximum(weights, 1), 0, 255).astype(np.uint8)
        return result

    @staticmethod
    def _residual_score(original, prediction):
        """Measure remaining high-frequency similarity to the source text."""
        import numpy as np
        from PIL import Image, ImageFilter

        def detail(image):
            gray = Image.fromarray(image).convert("L")
            return (np.asarray(gray, dtype=np.float32) -
                    np.asarray(gray.filter(ImageFilter.GaussianBlur(2)), dtype=np.float32)).ravel()

        source_detail, output_detail = detail(original), detail(prediction)
        denominator = float(np.linalg.norm(source_detail) * np.linalg.norm(output_detail))
        return float(np.dot(source_detail, output_detail) / denominator) if denominator > 1e-6 else 0
