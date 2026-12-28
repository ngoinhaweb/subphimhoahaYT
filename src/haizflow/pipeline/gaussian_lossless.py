"""Lossless native-plane export for the standalone Gaussian subtitle mode."""
import os
import subprocess
import tempfile
import time
from fractions import Fraction
from pathlib import Path

from haizflow.utils.ffmpeg import _binary

FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FORMATS = {"yuv420p": (2, 2, 8), "yuv422p": (2, 1, 8), "yuv444p": (1, 1, 8),
           "yuv420p10le": (2, 2, 10), "yuv422p10le": (2, 1, 10),
           "yuv444p10le": (1, 1, 10)}


def _check_cfr(source, stream, rate, check, statistics=None):
    """Reject variable timestamps rather than silently resampling the source."""
    time_base = Fraction(stream["time_base"])
    command = [_binary("ffprobe"), "-v", "error", "-select_streams", "v:0",
               "-show_entries", "frame=best_effort_timestamp", "-of", "csv=p=0", str(source)]
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=FLAGS, text=True)
    first, count = None, 0
    total = int(stream.get("nb_frames") or 0)
    started, last = time.monotonic(), 0
    try:
        for line in proc.stdout:
            check()
            field = line.strip().split(",")[0]
            if not field:
                continue
            try:
                stamp = int(field) * time_base
            except ValueError as exc:
                raise ValueError("Không đọc được dấu thời gian khung hình.") from exc
            if first is None:
                first = stamp
            if abs((stamp - first) - Fraction(count, 1) / rate) > time_base:
                raise ValueError("Video có tốc độ khung hình biến đổi (VFR). Chế độ này chưa hỗ trợ xuất bảo toàn dấu thời gian VFR.")
            count += 1
            now = time.monotonic()
            if statistics and now-last > .3:
                speed = count/max(.001, now-started)
                statistics({"stage": "checking", "frame": count, "total": max(total, count),
                            "percent": min(9, 10*count/total) if total else 0,
                            "fps": speed, "remaining": max(0, total-count)/speed if total else None,
                            "detected": 0, "skipped": 0, "backend": "Gaussian Blur"})
                last = now
        if proc.wait() or not count:
            raise ValueError("Không kiểm tra được dấu thời gian video.")
        return count
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.stdout.close()
        proc.wait()


def _layout(w, h, fmt):
    sx, sy, depth = FORMATS[fmt]
    cw, ch = (w + sx - 1)//sx, (h + sy - 1)//sy
    return [(h, w), (ch, cw), (ch, cw)], sx, sy, depth


def _color_yuv(color, depth, full, matrix):
    r, g, b = (int(color[i:i+2], 16)/255 for i in (1, 3, 5))
    kr, kb = (.2126, .0722) if matrix == "bt709" else (.2627, .0593) if matrix == "bt2020nc" else (.299, .114)
    y = kr*r + (1-kr-kb)*g + kb*b
    u, v = (b-y)/(2*(1-kb)), (r-y)/(2*(1-kr))
    scale = 1 << (depth-8)
    if full:
        maximum = (1 << depth)-1
        return (y*maximum, (1 << (depth-1))+u*maximum, (1 << (depth-1))+v*maximum)
    return ((16+219*y)*scale, (128+224*u)*scale, (128+224*v)*scale)


def _blur_patch(plane, x, y, r, b, sigma):
    import numpy as np
    from PIL import Image, ImageFilter
    pad = int(3*sigma + 2)
    l, t = max(0, x-pad), max(0, y-pad)
    right, bottom = min(plane.shape[1], r+pad), min(plane.shape[0], b+pad)
    sample = plane[t:bottom, l:right]
    if sample.dtype == np.uint8:
        blurred = np.asarray(Image.fromarray(sample).filter(ImageFilter.GaussianBlur(sigma)))
    else:
        radius = max(1, int(3*sigma + .5))
        k = np.exp(-.5 * (np.arange(-radius, radius+1)/max(sigma, .01))**2)
        k /= k.sum()
        blurred = sample.astype(np.float64)
        for axis in (0, 1):
            blurred = np.apply_along_axis(lambda a: np.convolve(
                np.pad(a, (radius, radius), mode="edge"), k, mode="valid"), axis, blurred)
    return blurred[y-t:b-t, x-l:r-l]


def apply_native(data, width, height, fmt, bands, settings, *, full=False, matrix=""):
    """Modify only the selected native Y/U/V samples; leave all others intact."""
    import numpy as np
    if not bands or not (settings.strength or settings.opacity):
        return data
    shapes, sx, sy, depth = _layout(width, height, fmt)
    dtype = np.uint8 if depth == 8 else np.dtype("<u2")
    raw = np.frombuffer(data, dtype=dtype).copy()
    planes, offset = [], 0
    for h, w in shapes:
        planes.append(raw[offset:offset+h*w].reshape(h, w))
        offset += h*w
    colors = _color_yuv(settings.color, depth, full, matrix)
    alpha = settings.opacity / 100
    for x, y, bw, bh in bands:
        l, t = max(0, round(x*width/100)), max(0, round(y*height/100))
        r, b = min(width, round((x+bw)*width/100)), min(height, round((y+bh)*height/100))
        if r <= l or b <= t:
            continue
        sigma = max(3, min(64, round(min(r-l, b-t)*.18))) * max(10, min(200, settings.strength))/100
        for i, plane in enumerate(planes):
            dx, dy = (1, 1) if i == 0 else (sx, sy)
            px, py, pr, pb = l//dx, t//dy, (r+dx-1)//dx, (b+dy-1)//dy
            patch = (_blur_patch(plane, px, py, pr, pb, sigma/max(dx, dy))
                     if settings.strength else plane[py:pb, px:pr])
            values = np.rint(patch*(1-alpha) + colors[i]*alpha)
            plane[py:pb, px:pr] = np.clip(values, 0, (1 << depth)-1).astype(dtype)
    return raw.tobytes()


def _native_frames(source, stream):
    w, h, fmt = int(stream["width"]), int(stream["height"]), stream["pix_fmt"]
    shapes, _, _, depth = _layout(w, h, fmt)
    size = sum(a*b for a, b in shapes) * (1 if depth == 8 else 2)
    cmd = [_binary("ffmpeg"), "-nostdin", "-v", "error", "-noautorotate", "-i", str(source),
           "-map", "0:v:0", "-an", "-sn", "-dn", "-fps_mode", "passthrough",
           "-pix_fmt", fmt, "-f", "rawvideo", "pipe:1"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=FLAGS)
    try:
        while True:
            data = proc.stdout.read(size)
            if not data:
                break
            if len(data) != size:
                raise RuntimeError("Thiếu dữ liệu khung hình gốc.")
            yield data
        if proc.wait():
            raise RuntimeError("Không giải mã được video gốc.")
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.stdout.close()
        proc.wait()


def _rgb_frames(source, w, h):
    import numpy as np
    cmd = [_binary("ffmpeg"), "-nostdin", "-v", "error", "-noautorotate", "-i", str(source),
           "-map", "0:v:0", "-an", "-sn", "-dn", "-fps_mode", "passthrough",
           "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=FLAGS)
    try:
        while True:
            data = proc.stdout.read(w*h*3)
            if not data:
                break
            if len(data) != w*h*3:
                raise RuntimeError("Thiếu khung hình nhận diện.")
            yield np.frombuffer(data, dtype=np.uint8).reshape(h, w, 3)
        if proc.wait():
            raise RuntimeError("Không đọc được khung hình nhận diện.")
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.stdout.close()
        proc.wait()


def render_gaussian(source, destination, regions, settings, progress, stop, pause, statistics):
    from haizflow.pipeline.cleanframe_regions import probe_media
    from haizflow.pipeline.gaussian_gate import confirmed_frames, restrict_bands
    from haizflow.pipeline.huaha_pro_gpu import ProDetectorPool
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination or destination.exists():
        raise ValueError("Hãy chọn tệp đầu ra mới để giữ nguyên video gốc.")
    info = probe_media(source)
    stream = next(s for s in info["streams"] if s["codec_type"] == "video")
    fmt = stream.get("pix_fmt")
    if fmt not in FORMATS or stream.get("color_transfer") in ("smpte2084", "arib-std-b67"):
        raise ValueError("Định dạng màu/HDR này chưa hỗ trợ xuất không mất dữ liệu. Video gốc được giữ nguyên.")
    if stream.get("field_order", "progressive") not in ("progressive", "unknown"):
        raise ValueError("Video xen kẽ chưa được hỗ trợ xuất không mất dữ liệu.")
    if (any(abs(float(s.get("rotation", 0))) > .01 for s in stream.get("side_data_list", []))
            or abs(float(stream.get("tags", {}).get("rotate", 0))) > .01):
        raise ValueError("Video có phép xoay hiển thị chưa được hỗ trợ xuất không mất dữ liệu.")
    if abs(float(info["format"].get("start_time") or 0)) > .001:
        raise ValueError("Video có mốc bắt đầu container chưa được hỗ trợ xuất bảo toàn.")
    time_base = Fraction(stream["time_base"])
    start_pts = int(stream.get("start_pts") or 0)
    if start_pts < 0:
        raise ValueError("Video có dấu thời gian đầu âm chưa được hỗ trợ xuất bảo toàn.")
    w, h = int(stream["width"]), int(stream["height"])
    rate = Fraction(stream["avg_frame_rate"])
    if rate <= 0 or rate > 120:
        raise ValueError("Tốc độ khung hình không được hỗ trợ.")

    def check():
        if stop and stop.is_set():
            raise InterruptedError()
        while pause and pause.is_set():
            if stop and stop.is_set():
                raise InterruptedError()
            time.sleep(.1)

    if statistics:
        statistics({"stage": "checking", "frame": 0, "total": 0, "percent": 0,
                    "fps": 0, "remaining": None, "detected": 0, "skipped": 0, "backend": "Gaussian Blur"})
    total = _check_cfr(source, stream, rate, check, statistics)
    if regions and all(isinstance(r, dict) and r.get("automatic") for r in regions):
        regions = []
    fd, tmp = tempfile.mkstemp(prefix=".gaussian-", suffix=".mp4", dir=destination.parent)
    os.close(fd)
    proc = native = rgb = None
    try:
        color_args = []
        for key, flag in (("color_range", "-color_range"), ("color_space", "-colorspace"),
                          ("color_transfer", "-color_trc"), ("color_primaries", "-color_primaries")):
            value = stream.get(key)
            if value and value not in ("unknown", "unspecified", "reserved"):
                color_args += [flag, value]
        chroma = stream.get("chroma_location")
        if chroma in ("left", "center", "topleft", "top", "bottomleft", "bottom"):
            color_args += ["-chroma_sample_location", chroma]
        from haizflow.services.full_hd_export import AUDIO_ARGS, VIDEO_ARGS, VIDEO_FILTER
        # Raw video has no headers. Tag it on input as well as output, otherwise
        # FFmpeg can insert a color conversion across the entire frame.
        cmd = [_binary("ffmpeg"), "-nostdin", "-v", "error", "-y", "-copyts", "-f", "rawvideo",
               "-pix_fmt", fmt, "-s:v", f"{w}x{h}", "-r", str(rate), *color_args, "-i", "pipe:0",
               "-i", str(source), "-map", "0:v:0", "-map", "1:a?", "-map_metadata", "1",
               *VIDEO_ARGS, *AUDIO_ARGS, "-movflags", "+faststart", "-fps_mode", "passthrough",
               "-enc_time_base", str(time_base), "-video_track_timescale", str(time_base.denominator)]
        cmd += color_args
        sar = stream.get("sample_aspect_ratio", "1:1")
        filters = [f"settb=expr={time_base}", f"setpts=PTS+{start_pts}"]
        if sar and sar not in ("N/A", "0:1", "1:1"):
            filters.append("setsar=" + sar.replace(":", "/"))
        filters.append(VIDEO_FILTER)
        cmd += ["-vf", ",".join(filters)]
        cmd.append(tmp)
        with tempfile.TemporaryFile() as errors:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=errors, creationflags=FLAGS)
            native, rgb = _native_frames(source, stream), _rgb_frames(source, w, h)
            started, last, count, detected = time.monotonic(), 0, 0, 0
            with ProDetectorPool() as pool:
                for frame, bands in confirmed_frames(pool.ordered(rgb, check)):
                    check()
                    data = next(native, None)
                    if data is None:
                        raise RuntimeError("Số khung hình giải mã không khớp.")
                    bands = restrict_bands(bands, regions, count/float(rate), w, h)
                    if bands:
                        detected += 1
                    data = apply_native(data, w, h, fmt, bands, settings,
                                        full=stream.get("color_range") == "pc", matrix=stream.get("color_space", ""))
                    try:
                        proc.stdin.write(data)
                    except BrokenPipeError as exc:
                        errors.seek(0)
                        raise RuntimeError("FFmpeg xuất video thất bại: " + errors.read().decode("utf-8", "replace")[-1000:]) from exc
                    count += 1
                    now = time.monotonic()
                    if now-last > .3:
                        elapsed = max(.001, now-started)
                        speed = count/elapsed
                        if statistics:
                            statistics({"stage": "processing", "frame": count, "total": total,
                                        "percent": min(99, 10 + 89*count/total), "fps": speed,
                                        "remaining": max(0, total-count)/speed,
                                        "detected": detected, "skipped": count-detected, "backend": pool.detail})
                        progress(count, min(99, int(10 + 89*count/total)))
                        last = now
            if next(native, None) is not None or count != total:
                raise RuntimeError("Số khung hình đầu ra không khớp video gốc.")
            if statistics:
                statistics({"stage": "finalizing", "frame": count, "total": total, "percent": 99,
                            "fps": 0, "remaining": None, "detected": detected,
                            "skipped": count-detected, "backend": pool.detail})
            proc.stdin.close()
            if proc.wait():
                errors.seek(0)
                raise RuntimeError("FFmpeg xuất video thất bại: " + errors.read().decode("utf-8", "replace")[-1000:])
        check()
        if destination.exists():
            raise FileExistsError(str(destination))
        os.rename(tmp, destination)
        progress(0, 100)
    finally:
        if rgb is not None:
            rgb.close()
        if native is not None:
            native.close()
        if proc and proc.poll() is None:
            proc.terminate()
            proc.wait()
        Path(tmp).unlink(missing_ok=True)
