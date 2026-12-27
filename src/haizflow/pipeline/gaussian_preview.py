"""Isolated Gaussian preview worker. Native media/OCR failures stay outside the UI."""
import json
import subprocess
import sys
import time
from pathlib import Path


def preview_bands(source, seconds, frame, regions):
    """Use the same adjacent-frame confirmation as export."""
    from fractions import Fraction
    from haizflow.pipeline.cleanframe_regions import probe_media, read_frame
    from haizflow.pipeline.huaha_gaussian import detect_bands
    from haizflow.pipeline.gaussian_gate import confirmed_frames, restrict_bands
    info = probe_media(source)
    stream = next(s for s in info['streams'] if s['codec_type'] == 'video')
    rate = float(Fraction(stream['avg_frame_rate']))
    if rate <= 0:
        raise ValueError('Tốc độ khung hình không hợp lệ.')
    neighbors = []
    if seconds >= 1/rate:
        neighbors.append(read_frame(source, max(0, seconds - 1/rate)))
    neighbors.append(frame)
    try:
        neighbors.append(read_frame(source, seconds + 1/rate))
    except ValueError:
        pass  # Last frame.
    height, width = frame.shape[:2]
    candidates = ((f, detect_bands(f)) for f in neighbors)
    for f, bands in confirmed_frames(candidates):
        if f is frame:
            return restrict_bands(bands, regions, seconds, width, height)
    return []


def make_preview(request):
    from PIL import Image
    from haizflow.pipeline.cleanframe_regions import read_frame
    from haizflow.pipeline.huaha_gaussian import apply_bands, settings_from_mode
    from haizflow.pipeline.lama_removal import region_box

    source, seconds, mode = request['source'], request['seconds'], request['mode']
    regions, processed, target = request['regions'], request['processed'], request['target']
    if regions and all(isinstance(r, dict) and r.get('automatic') for r in regions):
        regions = []
    frame = read_frame(source, seconds)
    height, width = frame.shape[:2]
    detected, error = [], ''
    try:
        bands = preview_bands(source, seconds, frame, regions)
        detected = [list(band) for band in bands]
        for band in detected:
            region_box(band, width, height)
    except Exception as exc:
        bands, detected = [], []
        error = 'Không nhận diện được phụ đề. Kiểm tra gói tài nguyên. ' + str(exc)
        if processed:
            raise RuntimeError(error) from exc
    if processed:
        Image.fromarray(frame).save(target + '.source.png', 'PNG')
        frame = apply_bands(frame, bands, settings_from_mode(mode))
    Image.fromarray(frame).save(target, 'PNG')
    return {'kind': 'preview', 'path': target, 'processed': processed,
            'detected': detected, 'mask': False, 'error': error}


def run_isolated_preview(source, seconds, mode, regions, protect, processed, target, stop):
    """Run even frozen builds in a separate process and report abnormal exits safely."""
    import tempfile

    with tempfile.TemporaryDirectory(prefix='worker-', dir=str(Path(target).parent)) as directory:
        request_path = Path(directory) / 'request.json'
        result_path = Path(directory) / 'result.json'
        request_path.write_text(json.dumps(dict(source=source, seconds=seconds, mode=mode,
            regions=regions, processed=processed, target=target)), encoding='utf-8')
        command = ([sys.executable, '--gaussian-preview-worker'] if getattr(sys, 'frozen', False)
                   else [sys.executable, '-m', 'haizflow.pipeline.gaussian_preview'])
        with (Path(directory) / 'stderr.log').open('w+b') as errors:
            proc = subprocess.Popen([*command, str(request_path), str(result_path)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errors,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            try:
                deadline = time.monotonic() + 180
                while proc.poll() is None:
                    if stop.is_set():
                        raise InterruptedError()
                    if time.monotonic() > deadline:
                        raise TimeoutError('Xem trước Gaussian Blur quá thời gian chờ.')
                    time.sleep(.05)
                if proc.returncode or not result_path.is_file():
                    errors.seek(0)
                    detail = errors.read().decode('utf-8', 'replace')[-1200:].strip()
                    raise RuntimeError('Bộ xử lý Gaussian Blur đã dừng '
                                       f'(mã 0x{proc.returncode & 0xffffffff:08X}). '
                                       'Ứng dụng vẫn hoạt động. ' + detail)
                result = json.loads(result_path.read_text(encoding='utf-8'))
                if result.get('fatal'):
                    raise RuntimeError(result['fatal'])
                return result
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


def main(args=None):
    args = sys.argv[1:] if args is None else args
    request_path, result_path = map(Path, args)
    try:
        result = make_preview(json.loads(request_path.read_text(encoding='utf-8')))
    except Exception as exc:
        result = {'fatal': str(exc)}
    result_path.write_text(json.dumps(result), encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
