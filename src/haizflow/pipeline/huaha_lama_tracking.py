"""Track the complete padded subtitle selection at source resolution."""


class SubtitleRegionTracker:
    def __init__(self):
        self.template = None
        self.position = None
        self.box = None

    def locate(self, frame, box):
        import numpy as np
        from PIL import Image, ImageFilter

        height, width = frame.shape[:2]
        left, top, right, bottom = self.box or box
        box_width, box_height = right - left, bottom - top
        if box_width < 3 or box_height < 3:
            return None

        # Keep the entire selected rectangle, including its four-pixel margin.
        image = Image.fromarray(frame).convert("L")
        features = np.asarray(image, dtype=np.float32) - np.asarray(
            image.filter(ImageFilter.GaussianBlur(2)), dtype=np.float32)
        if self.template is None:
            template = features[top:bottom, left:right].copy()
            template -= template.mean()
            if template.std() < 1:
                return None
            self.template = template
            self.position = (left, top)
            self.box = box
            return box

        x, y = self.position
        best_score, best_position = -1.0, None
        template_energy = float(np.sum(self.template * self.template))
        # Search a small neighborhood, then refine at individual source pixels.
        for radius, step in ((12, 3), (2, 1)):
            center_x, center_y = x, y
            for candidate_y in range(max(0, center_y-radius), min(height-box_height, center_y+radius)+1, step):
                for candidate_x in range(max(0, center_x-radius), min(width-box_width, center_x+radius)+1, step):
                    patch = features[candidate_y:candidate_y+box_height, candidate_x:candidate_x+box_width]
                    patch = patch - patch.mean()
                    energy = float(np.sum(patch * patch))
                    score = float(np.sum(patch * self.template)) / max(1e-6, (energy * template_energy) ** .5)
                    if score > best_score:
                        best_score, best_position = score, (candidate_x, candidate_y)
            if best_position is not None:
                x, y = best_position
        if best_score < .60 or best_position is None:
            return self._reacquire(frame, width, height)
        self.position = best_position
        self.box = (x, y, x + box_width, y + box_height)
        return self.box

    def _reacquire(self, frame, width, height):
        from haizflow.pipeline.huaha_detector import detect_region, expand_subtitle_box
        from haizflow.pipeline.lama_removal import region_box

        found = detect_region(frame)
        if not found:
            return None
        candidate = region_box(expand_subtitle_box(found, width, height), width, height)
        left, top, right, bottom = self.box
        x, y, r, b = candidate
        if r < left - 24 or x > right + 24 or b < top - 24 or y > bottom + 24:
            return None
        self.template = None
        self.box = None
        return self.locate(frame, candidate)


def tracked_subtitle_boxes(source, seconds, regions, width, height):
    """Replay the same frame sequence used by export for a source preview."""
    from haizflow.pipeline.huaha_masks import _frames, _probe
    from haizflow.pipeline.cleanframe_regions import normalize_regions

    rate = _probe(source)
    selected = normalize_regions(regions, width, height, 1e12)
    trackers = [SubtitleRegionTracker() if item["track"] else None for item in selected]
    target = max(0, int(seconds * float(rate)))
    boxes, frame = [], None
    frames = _frames(source, width, height, rate)
    try:
        for index, frame in enumerate(frames):
            current = index / float(rate)
            boxes = []
            for item, tracker in zip(selected, trackers):
                if item["start"] <= current < item["end"]:
                    box = tracker.locate(frame, item["box"]) if tracker else item["box"]
                    if box:
                        boxes.append(box)
            if index >= target:
                break
    finally:
        frames.close()
    return boxes, frame
