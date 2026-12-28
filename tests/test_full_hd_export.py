"""Scoped Full HD encoding, including real FFmpeg output."""
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from haizflow.services import full_hd_export, huaha_automation
from haizflow.utils.ffmpeg import _binary
from haizflow.schemas.video import CropSettings, SubtitleStyle
from haizflow.pipeline import render


def test_profile_scope(monkeypatch):
    monkeypatch.setattr(huaha_automation, "project_settings",
                        lambda key: {"variant": key} if key else None)
    for key in ("pro", "autovn", "", "other"):
        assert not full_hd_export.applies_to_project(SimpleNamespace(project_key=key))
    assert full_hd_export.applies_to_project(SimpleNamespace(project_key="gian-the-viet"))


@pytest.mark.parametrize("size", ["640x360", "360x640", "720x576"])
def test_full_hd_picture_and_audio(tmp_path, size):
    source, out = tmp_path / "source.mp4", tmp_path / "out.mp4"
    ff = _binary("ffmpeg")
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i",
                    f"testsrc2=size={size}:rate=12:duration=0.25",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=0.25",
                    "-c:v", "libx264", "-c:a", "aac", str(source)], check=True)
    subprocess.run([ff, "-v", "error", "-i", str(source), "-vf", full_hd_export.VIDEO_FILTER,
                    *full_hd_export.VIDEO_ARGS, *full_hd_export.AUDIO_ARGS, str(out)], check=True)
    streams = json.loads(subprocess.check_output([_binary("ffprobe"), "-v", "error",
                         "-show_streams", "-of", "json", str(out)]))["streams"]
    v, a = streams
    assert (v["width"], v["height"], v["codec_name"], v["pix_fmt"], v["sample_aspect_ratio"]) == (
        1920, 1080, "h264", "yuv420p", "1:1")
    assert v["avg_frame_rate"] == "12/1"
    assert a["codec_name"] == "aac"
    assert full_hd_export.AUDIO_ARGS[-1] == "128k"


def test_project_render_full_hd_single_pass(tmp_path, monkeypatch):
    ff = _binary("ffmpeg")
    source, voice, subs, out = (tmp_path / n for n in ("source.mp4", "voice.wav", "subs.srt", "out.mp4"))
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i",
                    "color=blue:size=192x108:rate=12:duration=0.25",
                    "-c:v", "libx264", str(source)], check=True)
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=0.25", str(voice)], check=True)
    subs.write_text("1\n00:00:00,000 --> 00:00:00,240\nTest\n", encoding="utf-8")
    monkeypatch.setattr(render, "log_to_video", Mock())
    commands, original = [], subprocess.Popen
    def capture(command, **kwargs):
        commands.append(command)
        return original(command, **kwargs)
    monkeypatch.setattr(render.subprocess, "Popen", capture)
    render.render_video(str(source), str(voice), str(subs), str(out), "keep_ratio",
                        SubtitleStyle(), CropSettings(), "test", full_hd_profile=True,
                        export_preset="720p")
    command = next(c for c in commands if "-c:v" in c)
    assert command[command.index("-c:v")+1] == "libx264"
    assert command[command.index("-crf")+1] == "23"
    assert command[command.index("-b:a")+1] == "128k"
    streams = json.loads(subprocess.check_output([_binary("ffprobe"), "-v", "error",
                         "-show_streams", "-of", "json", str(out)]))["streams"]
    assert (streams[0]["width"], streams[0]["height"]) == (1920, 1080)
