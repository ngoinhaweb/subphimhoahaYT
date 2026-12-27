"""Subtitle-only blur processing. LaMa is not used by this module."""
import json
import os
import subprocess
import tempfile
import time
from fractions import Fraction
from pathlib import Path

from haizflow.utils.ffmpeg import _binary
from haizflow.pipeline.huaha_detector import detect_region, expand_subtitle_box
from haizflow.pipeline.huaha_masks import _frames


def blur_frame(frame, box):
    from PIL import Image, ImageFilter
    import numpy as np
    if not box:
        return frame
    h, w = frame.shape[:2]
    x, y, bw, bh = expand_subtitle_box(box, w, h, 4)
    l, t = max(0, int(x*w/100)), max(0, int(y*h/100))
    r, b = min(w, round((x+bw)*w/100)), min(h, round((y+bh)*h/100))
    if r <= l or b <= t:
        return frame
    result = frame.copy()
    crop = Image.fromarray(frame[t:b, l:r])
    result[t:b, l:r] = np.asarray(crop.filter(ImageFilter.GaussianBlur(radius=20)))
    return result


class SubtitleBlur:
    """Blur-only detection with local contrast proposals and OCR confirmation."""
    def __init__(self):
        from haizflow.pipeline.blur_detector import BlurDetector
        self.detector = BlurDetector(detect_region)

    def apply(self, frame):
        return blur_frame(frame, self.detector.detect(frame))


def render_blur(source, destination, regions=None, progress=lambda *a: None, stop=None, pause=None, gaussian=None, statistics=None):
    if gaussian is not None:
        from haizflow.pipeline.gaussian_lossless import render_gaussian
        return render_gaussian(source, destination, regions, gaussian, progress, stop, pause, statistics)
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination or destination.exists():
        raise ValueError("Hãy chọn tệp đầu ra mới để giữ nguyên video gốc.")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    data = json.loads(subprocess.check_output([_binary("ffprobe"), "-v", "error",
        "-show_streams", "-show_format", "-of", "json", str(source)], creationflags=flags))
    stream = next(s for s in data["streams"] if s["codec_type"] == "video")
    w, h = int(stream["width"]), int(stream["height"])
    rate = Fraction(stream["avg_frame_rate"])
    duration = float(data["format"].get("duration") or 0)
    if rate <= 0 or duration <= 0:
        raise ValueError("Không xác định được thời lượng hoặc tốc độ video.")
    fd, tmp = tempfile.mkstemp(prefix=".blur-", suffix=".mp4", dir=destination.parent)
    os.close(fd)
    proc = None
    try:
        cmd = [_binary("ffmpeg"), "-nostdin", "-v", "error", "-y", "-f", "rawvideo",
               "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(rate), "-i", "pipe:0",
               "-i", str(source), "-map", "0:v:0", "-map", "1:a?", "-map_metadata", "1",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-movflags", "+faststart", tmp]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=flags)
        blur = SubtitleBlur()
        from haizflow.pipeline.cleanframe_regions import normalize_regions, LocalTracker
        automatic = gaussian is not None and regions and all(isinstance(r, dict) and r.get("automatic") for r in regions)
        selected = normalize_regions([] if automatic else regions or [], w, h, duration)
        trackers = [LocalTracker() if r["track"] else None for r in selected]
        last = 0
        from contextlib import nullcontext
        from haizflow.pipeline.huaha_pro_gpu import ProDetectorPool
        from haizflow.pipeline.huaha_pro import BandTracker
        def check():
            if stop and stop.is_set(): raise InterruptedError()
            while pause and pause.is_set():
                if stop and stop.is_set(): raise InterruptedError()
                time.sleep(.1)
        pool_context = ProDetectorPool() if gaussian is not None and not selected else nullcontext()
        started = time.monotonic()
        total = max(1, round(duration * float(rate)))
        detected_count = 0
        def report(stage, index, backend):
            if not statistics:
                return
            elapsed = max(.001, time.monotonic() - started)
            fps = index / elapsed
            statistics({"stage": stage, "frame": index, "total": max(total, index),
                        "percent": min(99, 100 * index / total), "fps": fps,
                        "remaining": max(0, total-index) / fps if fps else None,
                        "detected": detected_count, "skipped": max(0, index-detected_count),
                        "backend": backend})
        if gaussian is not None:
            report("initializing", 0, "Gaussian Blur")
        with pool_context as pool:
            raw_frames = _frames(source, w, h, rate)
            tracked = BandTracker()
            if pool:
                frames = ((frame, tracked.update(frame, bands)) for frame, bands in pool.ordered(raw_frames, check))
            else:
                frames = ((frame, None) for frame in raw_frames)
            for index, (frame, bands) in enumerate(frames):
                check()
                if gaussian is not None and not selected:
                    from haizflow.pipeline.huaha_gaussian import apply_bands
                    output = apply_bands(frame, bands or [], gaussian) if bands else frame
                else:
                    output = frame
                    if selected:
                        for item, tracker in zip(selected, trackers):
                            seconds = index / float(rate)
                            if item["start"] <= seconds < item["end"]:
                                box = tracker.locate(frame, item["box"]) if tracker else item["box"]
                                if box:
                                    x,y,r,b = box
                                    region = (100*x/w,100*y/h,100*(r-x)/w,100*(b-y)/h)
                                    if gaussian is not None:
                                        from haizflow.pipeline.huaha_pro import expand_bounds
                                        from haizflow.pipeline.huaha_gaussian import apply_bands
                                        padded = isinstance(regions, list) and regions[selected.index(item)].get("padded", False) if regions and isinstance(regions[0], dict) else False
                                        a,c,d,e = box if padded else expand_bounds(box,w,h)
                                        output = apply_bands(output, [(100*a/w,100*c/h,100*(d-a)/w,100*(e-c)/h)], gaussian)
                                    else:
                                        output = blur_frame(output, region)
                    else:
                        output = blur.apply(frame)
                proc.stdin.write(output.tobytes())
                if bands or (selected and output is not frame):
                    detected_count += 1
                now = time.monotonic()
                if now-last > .3:
                    if gaussian is not None and statistics:
                        report("processing", index + 1, pool.detail if pool else "Gaussian Blur")
                    else:
                        progress(index, min(99, int(index / float(rate) / duration * 100)))
                    last = now
        proc.stdin.close()

        if proc.wait(): raise RuntimeError("FFmpeg không thể xuất video.")
        if stop and stop.is_set(): raise InterruptedError()
        if destination.exists(): raise FileExistsError(str(destination))
        os.rename(tmp, destination)
        progress(0, 100)
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
            proc.wait()
        Path(tmp).unlink(missing_ok=True)
