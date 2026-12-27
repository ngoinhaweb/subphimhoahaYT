"""Local masked video inpainting. Source files are never modified."""
from fractions import Fraction
from pathlib import Path
import json
import os
import subprocess
import tempfile
import time

from haizflow.utils.ffmpeg import _binary


def region_box(region, width, height):
    x, y, w, h = (float(v) for v in region)
    if not (0 <= x < 100 and 0 <= y < 100 and 0 < w <= 100-x and 0 < h <= 100-y):
        raise ValueError("Vùng chọn phải nằm trong khung hình.")
    return (int(x*width/100), int(y*height/100),
            min(width, max(int(x*width/100)+1, round((x+w)*width/100))),
            min(height, max(int(y*height/100)+1, round((y+h)*height/100))))


def suggest_regions(source, mode="logo"):
    """Find persistent screen-space edges across scenes for overlay candidates.

    Suggestions require review: static scenery can resemble an overlay.
    """
    text_boxes = _suggest_text_regions(source) if mode == "watermark" else []
    import numpy as np
    from PIL import Image, ImageFilter
    from haizflow.pipeline.huaha_detector import _components
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    duration = float(subprocess.check_output([_binary("ffprobe"), "-v", "error", "-show_entries",
        "format=duration", "-of", "default=nw=1:nk=1", str(source)], creationflags=flags))
    edges = []
    for fraction in (.08,.23,.39,.56,.73,.91):
        raw = subprocess.check_output([_binary("ffmpeg"), "-nostdin", "-v", "error", "-ss",
            str(max(0,duration*fraction)), "-i", str(source), "-frames:v", "1", "-vf",
            "scale=320:180", "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"], creationflags=flags)
        if len(raw) == 320*180:
            gray = np.frombuffer(raw, dtype=np.uint8).reshape(180,320).astype("float32")
            gy, gx = np.gradient(gray)
            edges.append(np.hypot(gx, gy))
    if len(edges) < 4: return text_boxes
    stack = np.stack(edges)
    stable = (np.percentile(stack, 25, axis=0) > 12) & (np.median(stack,axis=0) > 17)
    joined = np.asarray(Image.fromarray(stable.astype("uint8")*255).filter(ImageFilter.MaxFilter(7))) > 0
    boxes = []
    for x,y,r,b in _components(joined):
        w,h = r-x,b-y
        if 6 <= w <= 115 and 4 <= h <= 45 and w*h <= 2500:
            density = float(stable[y:b,x:r].mean())
            if density >= .08:
                boxes.append((density*w*h, [round(x/3.2,2), round(y/1.8,2),
                               round(w/3.2,2), round(h/1.8,2)]))
    result = list(text_boxes)
    for _, box in sorted(boxes, reverse=True):
        x, y, w, h = box
        if any(max(0, min(x+w,a+c)-max(x,a)) * max(0, min(y+h,b+d)-max(y,b))
               > .4 * min(w*h,c*d) for a,b,c,d in result):
            continue
        result.append(box)
        if len(result) >= 8: break
    return result[:8]


def _suggest_text_regions(source):
    """Use the local OCR detector to propose recurring screen-space text."""
    import numpy as np
    from PIL import Image, ImageFilter
    from haizflow.pipeline.huaha_detector import detector, _components

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    duration = float(subprocess.check_output([_binary("ffprobe"), "-v", "error",
        "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(source)],
        creationflags=flags))
    session = detector()
    samples = []
    for fraction in (.08,.23,.39,.56,.73,.91):
        raw = subprocess.check_output([_binary("ffmpeg"), "-nostdin", "-v", "error", "-ss",
            str(max(0, duration*fraction)), "-i", str(source), "-frames:v", "1", "-vf",
            "scale=640:352", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"], creationflags=flags)
        # The detector downsamples and upsamples in strides of 32.
        if len(raw) != 640*352*3: continue
        rgb = np.frombuffer(raw, dtype=np.uint8).reshape(352,640,3)
        pixels = np.ascontiguousarray((rgb[:,:,::-1].astype(np.float32)/127.5-1).transpose(2,0,1)[None])
        probability = session.run(None, {session.get_inputs()[0].name: pixels})[0][0,0]
        mask = np.asarray(Image.fromarray((probability >= .4).astype(np.uint8)*255)
                          .filter(ImageFilter.MaxFilter(7))) > 0
        mh, mw = mask.shape
        boxes = []
        for x,y,r,b in _components(mask):
            w,h = (r-x)/mw, (b-y)/mh
            if .025 <= w <= .7 and .008 <= h <= .25:
                boxes.append((x/mw,y/mh,r/mw,b/mh))
        samples.append(boxes)
    def overlap(a,b):
        area = max(0,min(a[2],b[2])-max(a[0],b[0])) * max(0,min(a[3],b[3])-max(a[1],b[1]))
        return area / max(1e-9,(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-area)
    candidates = []
    for boxes in samples:
        for box in boxes:
            hits = sum(any(overlap(box, other) >= .45 for other in sample) for sample in samples)
            if hits >= 3 and not any(overlap(box, old) >= .45 for _,old in candidates):
                candidates.append((hits, box))
    return [[round(v*100,2) for v in (x,y,r-x,b-y)]
            for _,(x,y,r,b) in sorted(candidates, reverse=True)[:8]]


class LamaInpainter:
    def __init__(self, model_path):
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = max(1, min(8, os.cpu_count() or 1))
        self.session = ort.InferenceSession(str(model_path), sess_options=options,
                                           providers=["CPUExecutionProvider"])
        self.inputs = [i.name for i in self.session.get_inputs()]
        if len(self.inputs) != 2:
            raise RuntimeError("Hợp đồng đầu vào LaMa không hợp lệ.")

    def apply(self, frame, box, protected=None):
        import numpy as np
        from PIL import Image
        height, width = frame.shape[:2]
        x, y, r, b = box
        # Include surrounding context and maintain aspect ratio in a 512 square.
        margin = max(24, round((b-y)*.65))
        l, t, rr, bb = max(0,x-margin), max(0,y-margin), min(width,r+margin), min(height,b+margin)
        crop = Image.fromarray(frame[t:bb,l:rr])
        cw, ch = crop.size
        scale = min(512/cw, 512/ch)
        sw, sh = max(1,round(cw*scale)), max(1,round(ch*scale))
        ox, oy = (512-sw)//2, (512-sh)//2
        canvas = Image.new("RGB", (512,512))
        canvas.paste(crop.resize((sw,sh), Image.Resampling.BICUBIC), (ox,oy))
        mask = np.zeros((512,512), dtype=np.float32)
        mx, my = ox+int((x-l)*scale), oy+int((y-t)*scale)
        mr, mb = ox+max(int((x-l)*scale)+1,round((r-l)*scale)), oy+max(int((y-t)*scale)+1,round((b-t)*scale))
        mask[my:mb,mx:mr] = 1
        if protected:
            px, py, pr, pb = protected
            a, c = max(mx, ox + round((px-l)*scale)), min(mr, ox + round((pr-l)*scale))
            d, e = max(my, oy + round((py-t)*scale)), min(mb, oy + round((pb-t)*scale))
            if a < c and d < e:
                mask[d:e, a:c] = 0
        if not mask.any():
            return frame
        image = np.ascontiguousarray(np.asarray(canvas,dtype=np.float32).transpose(2,0,1)[None]/255)
        inputs = {}
        for item in self.session.get_inputs():
            inputs[item.name] = mask[None,None] if "mask" in item.name.lower() else image
        prediction = self.session.run(None, inputs)[0][0].transpose(1,2,0)
        # Carve's ONNX output is RGB in 0..255.
        patch = Image.fromarray(np.clip(prediction,0,255).astype("uint8"))
        patch = patch.crop((ox,oy,ox+sw,oy+sh)).resize((cw,ch), Image.Resampling.BICUBIC)
        result = frame.copy()
        replacement = np.asarray(patch)[y-t:b-t,x-l:r-l]
        if protected:
            px, py, pr, pb = protected
            yy, xx = np.ogrid[y:b, x:r]
            allowed = ~((xx >= px) & (xx < pr) & (yy >= py) & (yy < pb))
            result[y:b,x:r][allowed] = replacement[allowed]
        else:
            result[y:b,x:r] = replacement
        return result


def remove_video(source, destination, mode, region, model_path, progress=lambda *args: None,
                 stop=None, pause=None, protect_subtitles=False):
    from haizflow.pipeline.huaha_masks import _frames
    from haizflow.pipeline.huaha_detector import detect_region
    from haizflow.pipeline.cleanframe_regions import LocalTracker, normalize_regions
    from haizflow.pipeline.huaha_lama_inpainting import (
        SubtitleInpainter, VerifiedSubtitleTracker, subtitle_box)
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination or destination.exists():
        raise ValueError("Hãy chọn tệp đầu ra mới để giữ nguyên video gốc.")
    if mode not in ("sub", "watermark", "logo"):
        raise ValueError("Chế độ không hợp lệ.")
    data = json.loads(subprocess.check_output([_binary("ffprobe"), "-v", "error", "-show_streams",
        "-show_format", "-of", "json", str(source)], creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)))
    stream = next(s for s in data["streams"] if s["codec_type"] == "video")
    width, height = int(stream["width"]), int(stream["height"])
    rate = Fraction(stream.get("avg_frame_rate") or "0/1")
    if rate <= 0: raise ValueError("Không xác định được tốc độ khung hình.")
    duration = float(data["format"].get("duration") or 0)
    if mode != "sub" or region:
        items = [region] if region and isinstance(region[0], (int, float)) else region
        if not items: raise ValueError("Hãy chọn ít nhất một vùng cần xóa.")
        regions = normalize_regions(items, width, height, duration)
        tracker_type = VerifiedSubtitleTracker if mode == "sub" else LocalTracker
        trackers = [tracker_type() if item["track"] else None for item in regions]
    else:
        regions, trackers = [], []
    inpainter = LamaInpainter(model_path)
    use_subtitle_inpainting = mode == "sub" and (not regions or any(item["track"] for item in regions))
    subtitle_inpainter = SubtitleInpainter(inpainter.session) if use_subtitle_inpainting else None
    fd, tmp = tempfile.mkstemp(prefix=".lama-", suffix=".mp4", dir=destination.parent)
    os.close(fd)
    proc = None
    try:
        cmd = [_binary("ffmpeg"), "-nostdin", "-v", "error", "-y", "-f", "rawvideo",
               "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", str(rate), "-i", "pipe:0",
               "-i", str(source), "-map", "0:v:0", "-map", "1:a?", "-map_metadata", "1",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-movflags", "+faststart", tmp]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        _previous, last_time = None, 0
        for index, frame in enumerate(_frames(source, width, height, rate)):
            if stop and stop.is_set(): raise InterruptedError("Đã hủy xử lý.")
            while pause and pause.is_set():
                if stop and stop.is_set(): raise InterruptedError("Đã hủy xử lý.")
                time.sleep(.1)
            boxes, protected = [], None
            if mode == "sub" and not regions:
                found = subtitle_box(frame)
                if found: boxes.append(found)
            else:
                if mode in ("watermark", "logo") and protect_subtitles:
                    found = detect_region(frame)
                    protected = region_box(found, width, height) if found else None
                seconds = index / float(rate)
                for item, tracker in zip(regions, trackers):
                    if item["start"] <= seconds < item["end"]:
                        box = tracker.locate(frame, item["box"]) if tracker else item["box"]
                        if box: boxes.append(box)
            output = frame
            for box in boxes:
                output = (subtitle_inpainter.apply(output, box) if subtitle_inpainter
                          else inpainter.apply(output, box, protected))
            proc.stdin.write(output.tobytes())
            now = time.monotonic()
            if now-last_time > .3:
                progress(index, min(99, int(index / float(rate) / duration * 100)) if duration else 0)
                last_time = now
        proc.stdin.close()
        if proc.wait() != 0: raise RuntimeError("FFmpeg không thể xuất video.")
        if stop and stop.is_set(): raise InterruptedError("Đã hủy xử lý.")
        # Do not overwrite a file created during processing.
        if destination.exists(): raise FileExistsError(str(destination))
        os.rename(tmp, destination)
        progress(0,100)
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
            proc.wait()
        Path(tmp).unlink(missing_ok=True)
