"""Resolve source-frame subtitle selections for LaMa previews."""


def tracked_subtitle_boxes(source, seconds, regions, width, height):
    from haizflow.pipeline.cleanframe_regions import normalize_regions, read_frame
    from haizflow.pipeline.huaha_masks import _probe
    from haizflow.pipeline.huaha_lama_inpainting import VerifiedSubtitleTracker

    rate = _probe(source)
    selected = normalize_regions(regions, width, height, 1e12)
    current = max(0, int(seconds * float(rate))) / float(rate)
    frame = read_frame(source, current)
    tracker = VerifiedSubtitleTracker()
    boxes = []
    for item in selected:
        if item["start"] <= current < item["end"]:
            box = tracker.locate(frame, item["box"]) if item["track"] else item["box"]
            if box:
                boxes.append(box)
    return boxes, frame
