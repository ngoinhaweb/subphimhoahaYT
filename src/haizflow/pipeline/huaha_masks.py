"""Frame-local source subtitle masks for the Hoa Ha preset."""
import json
import subprocess
import time
from fractions import Fraction
from pathlib import Path

from haizflow.utils.ffmpeg import _binary, get_video_dimensions
from haizflow.utils.atomic_file import atomic_json


def _text(value):
    return "".join(c.casefold() for c in str(value) if c.isalnum())


def match_region(output, cue_text, width, height):
    """Union only OCR boxes whose text occurs in the active source cue."""
    target = _text(cue_text)
    if len(target) < 2:
        return None
    boxes = getattr(output, "boxes", None)
    texts = getattr(output, "txts", None)
    scores = getattr(output, "scores", None)
    if boxes is None or texts is None or scores is None:
        return None
    accepted = []
    for box, text, score in zip(boxes, texts, scores):
        label = _text(text)
        if float(score) < .68 or len(label) < 2 or label not in target:
            continue
        try:
            xs, ys = [float(p[0]) for p in box], [float(p[1]) for p in box]
            left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
            if not (0 <= left < right <= width and 0 <= top < bottom <= height):
                continue
            if not .2 <= (left + right) / (2 * width) <= .8 or bottom - top > height * .18:
                continue
            accepted.append((left, top, right, bottom))
        except (ValueError, TypeError, IndexError):
            continue
    if not accepted:
        return None
    # One or two nearby lines can be covered together. Reject distant scene text.
    accepted.sort(key=lambda b: b[1])
    anchor = max(accepted, key=lambda b: b[3] - b[1])
    accepted = [b for b in accepted if abs((b[1] + b[3] - anchor[1] - anchor[3]) / 2) <= height * .09]
    pad = max(2, round(height * .004))
    x, y = max(0, min(b[0] for b in accepted) - pad), max(0, min(b[1] for b in accepted) - pad)
    r, d = min(width, max(b[2] for b in accepted) + pad), min(height, max(b[3] for b in accepted) + pad)
    return tuple(round(v, 5) for v in (100*x/width, 100*y/height, 100*(r-x)/width, 100*(d-y)/height))


def _probe(path):
    raw = subprocess.check_output([_binary("ffprobe"), "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=avg_frame_rate", "-of", "json", str(path)],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    rate = Fraction(json.loads(raw)["streams"][0]["avg_frame_rate"])
    if rate <= 0 or rate > 120:
        raise ValueError("Tốc độ khung hình không hợp lệ.")
    return rate


def _frames(path, width, height, rate):
    import numpy as np
    command = [_binary("ffmpeg"), "-nostdin", "-v", "error", "-i", str(path), "-an",
        "-vf", f"fps={rate},scale={width}:{height}", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    size = width * height * 3
    try:
        while True:
            data = proc.stdout.read(size)
            if not data:
                break
            if len(data) != size:
                raise RuntimeError("Khung hình FFmpeg bị thiếu.")
            yield np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3)
        if proc.wait() != 0:
            raise RuntimeError("Không đọc được video để nhận diện phụ đề.")
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.stdout.close()
        proc.wait()


def _glyph_signature(frame, region):
    """A local contrast mask for checking that the same glyphs remain visible."""
    import numpy as np

    height, width = frame.shape[:2]
    x, y, w, h = region
    left, top = max(0, int(width*x/100)), max(0, int(height*y/100))
    right, bottom = min(width, round(width*(x+w)/100)), min(height, round(height*(y+h)/100))
    crop = frame[top:bottom:2, left:right:2].astype(np.int16)
    if crop.shape[0] < 5 or crop.shape[1] < 5:
        return None
    gray = (crop[:, :, 0] * 3 + crop[:, :, 1] * 6 + crop[:, :, 2]) // 10
    center = gray[2:-2, 2:-2]
    surround = (gray[:-4, 2:-2] + gray[4:, 2:-2] + gray[2:-2, :-4] + gray[2:-2, 4:]) // 4
    signature = (center > 155) & (center - surround > 22)
    return signature if np.count_nonzero(signature) >= 12 else None


def _same_glyphs(reference, current):
    import numpy as np

    if reference is None or current is None or reference.shape != current.shape:
        return False
    union = np.count_nonzero(reference | current)
    return bool(union and np.count_nonzero(reference & current) / union >= .82)


def _clock(seconds):
    minutes, seconds = divmod(max(0, round(seconds)), 60)
    return f"{minutes}:{seconds:02d}"


def _pro_frames(frames, video_id):
    from haizflow.pipeline.huaha_pro_gpu import ProDetectorPool
    from haizflow.pipeline.huaha_pro import BandTracker
    from haizflow.pipeline.process_registry import check_cancellation
    tracker = BandTracker()
    with ProDetectorPool() as pool:
        for frame, regions in pool.ordered(frames, lambda: check_cancellation(video_id)):
            yield frame, tracker.update(frame, regions), pool.detail


def enclosing_region(regions):
    x = min(r[0] for r in regions)
    y = min(r[1] for r in regions)
    right = max(r[0] + r[2] for r in regions)
    bottom = max(r[1] + r[3] for r in regions)
    return [x, y, right-x, bottom-y]


def prepare_masks(video_id):
    from haizflow.pipeline.manual_tools import _video_input
    from haizflow.pipeline.huaha_detector import detect_region
    from haizflow.pipeline.process_registry import check_cancellation
    from haizflow.services import video_store, subtitle_import
    from haizflow.utils.ffmpeg import get_video_duration

    video = video_store.get_video(video_id)
    source = _video_input(video)
    cues = subtitle_import.load_segments(video)
    width, height = get_video_dimensions(source)
    from haizflow.services.huaha_automation import is_pro
    pro = is_pro(getattr(video, "project_key", None))
    small_w = min(width, 640)
    small_h = max(2, round(height * small_w / width))
    if pro:
        small_w, small_h = width, height
    rate = _probe(source)
    path = Path(video_store.get_video_dir(video_id)) / "input" / "huaha-masks.json"
    state = Path(source).stat()
    signature = ["pro-color-bands-v2" if pro else "visual-detector-v3", str(source), state.st_size, state.st_mtime_ns, str(rate), cues]
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
        if cached.get("signature") == signature and (video.files or {}).get("huaha_masks"):
            return path
    except (OSError, ValueError):
        pass
    cues = sorted(cues, key=lambda c: float(c["start"]))
    duration = max(0.001, get_video_duration(source))
    checkpoint = path.with_name("huaha-masks.partial.json")
    masks, index, resume_frame = [], 0, 0
    try:
        partial = json.loads(checkpoint.read_text(encoding="utf-8"))
        if partial.get("signature") == signature:
            masks, resume_frame = partial["masks"], int(partial["next_frame"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    reference, reference_region, reference_cue = None, None, -1
    last_probe, last_update, last_checkpoint = -1.0, 0.0, resume_frame
    started = time.monotonic()
    video_store.update_video(video_id, status="processing", step="huaha_masks", progress=0,
                             step_detail="Đang nhận diện vùng phụ đề")
    frames = _frames(source, small_w, small_h, rate)
    if pro:
        from itertools import islice
        frames = _pro_frames(islice(frames, resume_frame, None), video_id)
    for frame_no, item in enumerate(frames, start=resume_frame if pro else 0):
        if pro:
            frame, regions, device_detail = item
        else:
            frame = item
        check_cancellation(video_id)
        t = float(Fraction(frame_no, 1) / rate)
        if frame_no < resume_frame:
            continue
        now = time.monotonic()
        if now - last_update >= 1:
            elapsed_video = max(0.0, t - float(Fraction(resume_frame, 1) / rate))
            eta = ((duration - t) * (now - started) / elapsed_video
                   if elapsed_video > 1 else None)
            speed = elapsed_video / max(.001, now - started)
            detail = f"Đang nhận diện phụ đề · {_clock(t)} / {_clock(duration)}"
            if pro:
                total = max(frame_no + 1, round(duration * float(rate)))
                detail += f" · {frame_no + 1}/{total} khung · {device_detail}"
            if eta is not None:
                detail += f" · {speed:.1f}× · còn ~{_clock(eta)}"
            video_store.update_video(video_id, progress=min(99, max(0, int(100*t/duration))),
                estimated_remaining_seconds=max(0, round(eta)) if eta is not None else None,
                step_detail=detail)
            last_update = now
        if frame_no - last_checkpoint >= max(1, round(float(rate) * 30)):
            atomic_json(checkpoint, {"signature": signature, "next_frame": frame_no, "masks": masks}, indent=None)
            last_checkpoint = frame_no
        if not pro:
            while index < len(cues) and float(cues[index]["end"]) <= t:
                index += 1
            if index >= len(cues) or t < float(cues[index]["start"]):
                continue
        if pro:
            region = enclosing_region(regions) if regions else None
        else:
            signature_now = (_glyph_signature(frame, reference_region)
                             if reference_region is not None and reference_cue == index else None)
            if _same_glyphs(reference, signature_now):
                region = reference_region
            elif reference_cue == index and reference_region is None and t - last_probe < .125:
                continue
            else:
                region = detect_region(frame)
                last_probe = t
                reference_region, reference_cue = region, index
                reference = _glyph_signature(frame, region) if region is not None else None
        if region is None:
            continue
        bands = [list(r) for r in regions] if pro else None
        if (masks and masks[-1]["end_frame"] == frame_no and masks[-1]["region"] == list(region)
                and (not pro or masks[-1].get("regions") == bands)):
            masks[-1]["end_frame"] += 1
        else:
            masks.append({"start_frame": frame_no, "end_frame": frame_no + 1, "region": list(region),
                          **({"regions": bands} if pro else {})})
    if not masks:
        raise ValueError("Không nhận diện được vùng chữ trong thời gian SRT. Hãy kiểm tra gói OCR và video nguồn.")
    atomic_json(path, {"signature": signature, "rate": str(rate), "masks": masks}, indent=None)
    checkpoint.unlink(missing_ok=True)
    video_store.update_video(video_id, files={**(video_store.get_video(video_id).files or {}),
                                              "huaha_masks": str(path)}, progress=100,
                             estimated_remaining_seconds=None,
                             step_detail="Đã nhận diện vùng phụ đề")
    return path


def render_masks(video_id, source, destination):
    """Apply blur only to detected frames before the normal composition pass."""
    from PIL import Image, ImageFilter
    from haizflow.pipeline.process_registry import check_cancellation
    from haizflow.services import video_store

    video = video_store.get_video(video_id)
    from haizflow.services import editor_documents, ocr_layers
    from haizflow.services.ocr_regions import normalized_blur_strength
    document = editor_documents.load(video_id)
    clip = next((c for c in document.clips if c.clip_id == ocr_layers.PRIMARY_CLIP), None) if document else None
    strength = normalized_blur_strength(clip.metadata.get("blur_strength", 200) if clip else 200)
    from haizflow.services.huaha_automation import is_pro
    pro = is_pro(getattr(video, "project_key", None))
    from haizflow.pipeline.huaha_pro import band_settings
    opacity, color = band_settings(clip.metadata if clip else {})
    payload = json.loads(Path(video.files["huaha_masks"]).read_text(encoding="utf-8"))
    rate = Fraction(payload["rate"])
    width, height = get_video_dimensions(source)
    masks, index = payload["masks"], 0
    command = [_binary("ffmpeg"), "-nostdin", "-v", "error", "-y", "-f", "rawvideo",
        "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", str(rate), "-i", "pipe:0",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", str(destination)]
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        for frame_no, frame in enumerate(_frames(source, width, height, rate)):
            check_cancellation(video_id)
            while index < len(masks) and masks[index]["end_frame"] <= frame_no:
                index += 1
            time_ms = float(Fraction(frame_no, 1) / rate) * 1000
            active = not clip or clip.start_ms <= time_ms < clip.start_ms + clip.duration_ms
            if active and index < len(masks) and masks[index]["start_frame"] <= frame_no:
                source_image = Image.fromarray(frame)
                image = source_image.copy()
                for region in masks[index].get("regions", [masks[index]["region"]]):
                    x, y, w, h = region
                    coordinate = round if pro else int
                    box = (coordinate(width*x/100), coordinate(height*y/100), min(width, round(width*(x+w)/100)),
                           min(height, round(height*(y+h)/100)))
                    crop = image.crop(box)
                    if pro:
                        from haizflow.pipeline.huaha_pro import blur_strip
                        crop = blur_strip(source_image, strength, opacity, color, box)
                    else:
                        crop = crop.filter(ImageFilter.GaussianBlur(radius=max(2, height * .012) * strength / 100))
                    image.paste(crop, box)
                proc.stdin.write(image.tobytes())
            else:
                proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("Không thể mã hóa video đã che phụ đề.")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()


def mask_layer_enabled(video):
    from haizflow.services import editor_documents, ocr_layers

    document = editor_documents.load(video.video_id)
    if document is None:
        return True
    clip = next((c for c in document.clips if c.clip_id == ocr_layers.PRIMARY_CLIP), None)
    track = next((t for t in document.tracks if t.track_id == ocr_layers.PRIMARY_TRACK), None)
    return bool(clip and clip.enabled and track and track.visible and video.remove_original_subtitles)
