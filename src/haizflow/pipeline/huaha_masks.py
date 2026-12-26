"""Frame-local source subtitle masks for the Hoa Ha preset."""
import json
import subprocess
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
        "-show_entries", "stream=avg_frame_rate", "-of", "json", str(path)])
    rate = Fraction(json.loads(raw)["streams"][0]["avg_frame_rate"])
    if rate <= 0 or rate > 120:
        raise ValueError("Tốc độ khung hình không hợp lệ.")
    return rate


def _frames(path, width, height, rate):
    import numpy as np
    command = [_binary("ffmpeg"), "-nostdin", "-v", "error", "-i", str(path), "-an",
        "-vf", f"fps={rate},scale={width}:{height}", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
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


def prepare_masks(video_id):
    import numpy as np
    from haizflow.pipeline.manual_tools import _video_input
    from haizflow.pipeline.subtitle_ocr import _ocr_engine
    from haizflow.pipeline.process_registry import check_cancellation
    from haizflow.services import video_store, subtitle_import

    video = video_store.get_video(video_id)
    source = _video_input(video)
    cues = subtitle_import.load_segments(video)
    width, height = get_video_dimensions(source)
    small_w = min(width, 960)
    small_h = max(2, round(height * small_w / width))
    rate = _probe(source)
    path = Path(video_store.get_video_dir(video_id)) / "input" / "huaha-masks.json"
    state = Path(source).stat()
    signature = [str(source), state.st_size, state.st_mtime_ns, str(rate), cues]
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
        if cached.get("signature") == signature:
            return path
    except (OSError, ValueError):
        pass
    cues = sorted(cues, key=lambda c: float(c["start"]))
    masks, index = [], 0
    engine = _ocr_engine()
    for frame_no, frame in enumerate(_frames(source, small_w, small_h, rate)):
        check_cancellation(video_id)
        t = float(Fraction(frame_no, 1) / rate)
        while index < len(cues) and float(cues[index]["end"]) <= t:
            index += 1
        if index >= len(cues) or t < float(cues[index]["start"]):
            continue
        # RapidOCR accepts a BGR ndarray. Copy to give it contiguous storage.
        result = engine(np.ascontiguousarray(frame[:, :, ::-1]))
        region = match_region(result, cues[index]["text"], small_w, small_h)
        if region is None:
            continue
        if masks and masks[-1]["end_frame"] == frame_no and masks[-1]["region"] == list(region):
            masks[-1]["end_frame"] += 1
        else:
            masks.append({"start_frame": frame_no, "end_frame": frame_no + 1, "region": list(region)})
    if not masks:
        raise ValueError("Không nhận diện được phụ đề gốc khớp SRT. Hãy kiểm tra OCR và phụ đề nguồn.")
    atomic_json(path, {"signature": signature, "rate": str(rate), "masks": masks}, indent=None)
    video_store.update_video(video_id, files={**(video_store.get_video(video_id).files or {}),
                                              "huaha_masks": str(path)})
    return path


def render_masks(video_id, source, destination):
    """Apply blur only to detected frames before the normal composition pass."""
    from PIL import Image, ImageFilter
    from haizflow.pipeline.process_registry import check_cancellation
    from haizflow.services import video_store

    video = video_store.get_video(video_id)
    payload = json.loads(Path(video.files["huaha_masks"]).read_text(encoding="utf-8"))
    rate = Fraction(payload["rate"])
    width, height = get_video_dimensions(source)
    masks, index = payload["masks"], 0
    command = [_binary("ffmpeg"), "-nostdin", "-v", "error", "-y", "-f", "rawvideo",
        "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", str(rate), "-i", "pipe:0",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", str(destination)]
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for frame_no, frame in enumerate(_frames(source, width, height, rate)):
            check_cancellation(video_id)
            while index < len(masks) and masks[index]["end_frame"] <= frame_no:
                index += 1
            if index < len(masks) and masks[index]["start_frame"] <= frame_no:
                x, y, w, h = masks[index]["region"]
                box = (int(width*x/100), int(height*y/100), min(width, round(width*(x+w)/100)),
                       min(height, round(height*(y+h)/100)))
                image = Image.fromarray(frame)
                # Preset strength 200%, relative to the normal 100% radius.
                crop = image.crop(box).filter(ImageFilter.GaussianBlur(radius=max(2, height * .012) * 2))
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
