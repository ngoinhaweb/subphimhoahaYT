"""Isolated Gaussian preview worker. Native media/OCR failures stay outside the UI."""
import json
import subprocess
import sys
import time
from pathlib import Path


def make_preview(request):
    from PIL import Image
    from haizflow.pipeline.cleanframe_regions import read_frame, normalize_regions
    from haizflow.pipeline.huaha_gaussian import apply_bands, detect_bands, settings_from_mode
    from haizflow.pipeline.huaha_pro import expand_bounds
    from haizflow.pipeline.lama_removal import region_box

    source, seconds, mode = request['source'], request['seconds'], request['mode']
    regions, processed, target = request['regions'], request['processed'], request['target']
    if regions and all(isinstance(r, dict) and r.get('automatic') for r in regions):
        regions = []
    frame = read_frame(source, seconds)
    height, width = frame.shape[:2]
    detected, error = [], ''
    if not processed and not regions:
        try:
            detected = [list(band) for band in detect_bands(frame)]
            # Validate before sending coordinates to QML.
            for band in detected:
                region_box(band, width, height)
        except Exception as exc:
            detected = []
            error = 'Không nhận diện được phụ đề. Kiểm tra gói tài nguyên. ' + str(exc)
    if processed:
        Image.fromarray(frame).save(target + '.source.png', 'PNG')
        if not regions:
            boxes = [region_box(band, width, height) for band in detect_bands(frame)]
        else:
            boxes = []
            for item in regions:
                normalized = normalize_regions([item], width, height, 1e12)[0]
                if normalized['start'] <= seconds < normalized['end']:
                    box = normalized['box']
                    boxes.append(box if isinstance(item, dict) and item.get('padded')
                                 else expand_bounds(box, width, height))
        bands = [(100*x/width, 100*y/height, 100*(r-x)/width, 100*(b-y)/height)
                 for x,y,r,b in boxes]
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
