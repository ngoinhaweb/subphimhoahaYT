"""Local region tracking and media helpers for the removal workspace."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from haizflow.utils.ffmpeg import _binary

FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def probe_media(path):
    raw = subprocess.check_output([_binary("ffprobe"), "-v", "error", "-show_streams",
        "-show_format", "-of", "json", str(path)], creationflags=FLAGS)
    return json.loads(raw)


def read_frame(path, seconds):
    import numpy as np
    from PIL import Image
    from io import BytesIO
    raw = subprocess.check_output([_binary("ffmpeg"), "-nostdin", "-v", "error",
        "-ss", str(max(0, seconds)), "-i", str(path), "-frames:v", "1",
        "-f", "image2pipe", "-vcodec", "png", "pipe:1"], creationflags=FLAGS)
    if not raw:
        raise ValueError("Không đọc được khung hình tại thời điểm này.")
    return np.asarray(Image.open(BytesIO(raw)).convert("RGB")).copy()


def normalize_regions(regions, width, height, duration):
    from haizflow.pipeline.lama_removal import region_box
    result = []
    for item in regions:
        if not isinstance(item, dict):
            item = {"box": item}
        box = region_box(item["box"], width, height)
        start = float(item.get("start", 0))
        end = float(item.get("end", duration))
        if not (0 <= start < end <= duration + .05):
            raise ValueError("Khoảng thời gian vùng xóa không hợp lệ.")
        result.append({"box": box, "start": start, "end": end,
                       "track": bool(item.get("track", False))})
    return result


class LocalTracker:
    """Conservative short-range template matching. Skip uncertain matches."""
    def __init__(self):
        self.template = None
        self.position = None

    def locate(self, frame, box):
        import numpy as np
        from PIL import Image, ImageFilter
        height, width = frame.shape[:2]
        scale = min(1, 480 / max(width, height))
        sw, sh = max(1, round(width*scale)), max(1, round(height*scale))
        image = Image.fromarray(frame).resize((sw, sh)).convert("L")
        gray = np.asarray(image, dtype=np.float32)
        blur = np.asarray(image.filter(ImageFilter.GaussianBlur(2)), dtype=np.float32)
        features = gray - blur
        x, y, r, b = (round(v*scale) for v in box)
        w, h = max(3, r-x), max(3, b-y)
        if x+w > sw or y+h > sh:
            return None
        if self.template is None:
            template = features[y:y+h, x:x+w].copy()
            template -= template.mean()
            if template.std() < 1:
                return None
            self.template, self.position = template, (x, y)
            return box
        tx, ty = self.position
        best = (-1.0, None)
        for cy in range(max(0,ty-10), min(sh-h,ty+10)+1, 2):
            for cx in range(max(0,tx-10), min(sw-w,tx+10)+1, 2):
                patch = features[cy:cy+h, cx:cx+w]
                patch = patch - patch.mean()
                score = float((patch*self.template).sum() /
                              max(1e-6, np.sqrt((patch*patch).sum() *
                                               (self.template*self.template).sum())))
                if score > best[0]:
                    best = score, (cx, cy)
        if best[1] is None or best[0] < .60:
            return None
        self.position = best[1]
        x, y = self.position
        return (max(0, round(x/scale)), max(0, round(y/scale)),
                min(width, round((x+w)/scale)), min(height, round((y+h)/scale)))


def extract_mp3(source):
    """Publish a new MP3 beside the source without overwriting existing files."""
    source = Path(source).resolve()
    if not source.is_file() or source.suffix.lower() != ".mp4":
        raise ValueError("Hãy chọn video MP4 hợp lệ.")
    fd, temp = tempfile.mkstemp(prefix=".haiz-audio-", suffix=".mp3", dir=source.parent)
    os.close(fd)
    try:
        subprocess.run([_binary("ffmpeg"), "-nostdin", "-v", "error", "-y", "-i", str(source),
            "-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-q:a", "2", temp],
            check=True, capture_output=True, creationflags=FLAGS)
        if not Path(temp).stat().st_size:
            raise ValueError("Video không có âm thanh hợp lệ.")
        for index in range(10000):
            destination = source.with_name(source.stem + (f"-{index}" if index else "") + ".mp3")
            try:
                if os.name == "nt":
                    os.rename(temp, destination)  # Windows refuses to replace an existing file.
                else:
                    os.link(temp, destination)
                return str(destination)
            except FileExistsError:
                continue
        raise ValueError("Không tìm được tên tệp MP3 còn trống.")
    except subprocess.CalledProcessError as exc:
        raise ValueError("FFmpeg không trích xuất được âm thanh từ video.") from exc
    finally:
        Path(temp).unlink(missing_ok=True)
