import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from haizflow.pipeline.gaussian_gate import confirmed_frames, plausible, restrict_bands
from haizflow.pipeline.gaussian_lossless import apply_native, _layout
from haizflow.pipeline.huaha_gaussian import GaussianSettings


def scene(text=True, paper=False):
    im = Image.new('RGB', (640, 360), (105, 90, 80) if not paper else (220, 205, 180))
    if text:
        draw = ImageDraw.Draw(im)
        font = ImageFont.truetype('arial.ttf', 27)
        draw.text((190, 305), 'A subtitle line', font=font,
                  fill='black' if paper else 'white', stroke_width=2,
                  stroke_fill='black')
    return np.asarray(im).copy()

BAND = (29, 84, 32, 12)


def test_no_extrapolation_and_no_single_frame_false_positive():
    on, off = scene(), scene(False)
    result = list(confirmed_frames([(off, [BAND]), (on, [BAND]), (on.copy(), [BAND]),
                                    (off, []), (off, [BAND])]))
    assert [bool(b) for _, b in result] == [False, True, True, False, False]


def test_paper_and_top_half_rejected():
    assert not plausible(scene(paper=True), BAND)
    assert not plausible(scene(), (29, 50, 32, 12))
    assert plausible(scene(), BAND)


def test_cut_does_not_confirm_across_shots():
    a = scene()
    b = 255 - a
    assert not any(bands for _, bands in confirmed_frames([(a, [BAND]), (b, [BAND])]))


def test_manual_region_never_creates_a_mask():
    assert restrict_bands([], [{'box': [20, 85, 50, 10]}], 0, 640, 360) == []


def test_native_planes_unchanged_outside_mask_and_ten_bit():
    for fmt, dtype in [('yuv420p', np.uint8), ('yuv420p10le', np.dtype('<u2'))]:
        shapes, _, _, depth = _layout(64, 48, fmt)
        rng = np.random.default_rng(2)
        data = rng.integers(0, 1 << depth, sum(h*w for h,w in shapes), dtype=dtype)
        original = data.tobytes()
        assert apply_native(original, 64, 48, fmt, [], GaussianSettings()) == original
        out = np.frombuffer(apply_native(original, 64, 48, fmt, [(25, 75, 50, 20)],
                                        GaussianSettings()), dtype=dtype)
        y = out[:64*48].reshape(48,64)
        old = data[:64*48].reshape(48,64)
        assert np.array_equal(y[:36], old[:36])
        assert np.array_equal(y[:, :16], old[:, :16])
        assert not np.array_equal(y[36:46,16:48], old[36:46,16:48])

def test_full_hd_render_roundtrip(monkeypatch, tmp_path):
    import subprocess
    from haizflow.pipeline import huaha_pro_gpu
    from haizflow.pipeline.gaussian_lossless import render_gaussian, _native_frames
    from haizflow.pipeline.cleanframe_regions import probe_media, FLAGS
    from haizflow.utils.ffmpeg import _binary

    ff = _binary('ffmpeg')
    source, output = tmp_path/'source.mp4', tmp_path/'output.mp4'
    frames = [scene(False), scene(), scene(), scene(False)]
    subprocess.run([ff, '-nostdin', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                    '-s:v', '640x360', '-r', '12', '-i', 'pipe:0',
                    '-f', 'lavfi', '-i', 'sine=frequency=440:duration=0.333333',
                    '-c:v', 'libx264', '-qp', '0', '-pix_fmt', 'yuv420p',
                    '-c:a', 'aac', str(source)],
                   input=b''.join(f.tobytes() for f in frames), check=True, creationflags=FLAGS)

    class Pool:
        detail = 'test'
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def ordered(self, frames, check):
            for i, f in enumerate(frames):
                yield f, [BAND] if i in (1, 2) else []
    monkeypatch.setattr(huaha_pro_gpu, 'ProDetectorPool', Pool)
    render_gaussian(source, output, [], GaussianSettings(), lambda *_: None, None, None, None)
    def native(path):
        stream = next(s for s in probe_media(path)['streams'] if s['codec_type'] == 'video')
        return list(_native_frames(path, stream))
    # The final export is lossy H.264. Pixel-exact assertions apply to
    # apply_native above, before the final scale and encode.
    stream = next(s for s in probe_media(output)['streams'] if s['codec_type'] == 'video')
    assert (stream['width'], stream['height'], stream['codec_name'], stream['pix_fmt']) == (1920, 1080, 'h264', 'yuv420p')
    assert int(stream['nb_frames']) == len(frames)
    assert [s['codec_name'] for s in probe_media(output)['streams'] if s['codec_type']=='audio'] == ['aac']

@pytest.mark.parametrize('fmt', ['yuv420p', 'yuv420p10le'])
def test_video_start_offset_preserved(monkeypatch, tmp_path, fmt):
    import subprocess
    from fractions import Fraction
    from haizflow.pipeline import huaha_pro_gpu
    from haizflow.pipeline.gaussian_lossless import render_gaussian, _native_frames
    from haizflow.pipeline.cleanframe_regions import probe_media, FLAGS
    from haizflow.utils.ffmpeg import _binary
    source, output = tmp_path/'offset.mp4', tmp_path/'out.mp4'
    subprocess.run([_binary('ffmpeg'), '-nostdin', '-v', 'error',
        '-f', 'lavfi', '-i', 'testsrc2=size=128x96:rate=30:duration=0.3',
        '-f', 'lavfi', '-i', 'sine=duration=0.4',
        '-vf', 'settb=1/90000,setpts=PTS+2970', '-enc_time_base', '1/90000',
        '-fps_mode', 'passthrough', '-video_track_timescale', '90000',
        '-c:v', 'libx264', '-qp', '0', '-pix_fmt', fmt, '-color_range', 'tv', '-colorspace', 'bt709',
        '-color_trc', 'bt709', '-color_primaries', 'bt709', '-c:a', 'aac', str(source)],
        check=True, creationflags=FLAGS)
    class Pool:
        detail = 'test'
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def ordered(self, frames, check):
            for frame in frames: yield frame, []
    monkeypatch.setattr(huaha_pro_gpu, 'ProDetectorPool', Pool)
    render_gaussian(source, output, [], GaussianSettings(), lambda *_:None, None, None, None)
    def video(path):
        return next(s for s in probe_media(path)['streams'] if s['codec_type']=='video')
    a, b = video(source), video(output)
    assert Fraction(a['time_base'])*int(a['start_pts']) == Fraction(b['time_base'])*int(b['start_pts'])
    assert int(a['start_pts']) > 0
    for key in ('color_range', 'color_space', 'color_transfer', 'color_primaries'):
        assert a.get(key) == b.get(key)
    assert (b['width'], b['height'], b['pix_fmt']) == (1920, 1080, 'yuv420p')
    assert a['nb_frames'] == b['nb_frames']
