"""Hoa Ha project preset and resumable manual-tool orchestration."""
import json
import os
import shutil
import subprocess
from pathlib import Path

MARKER = ".haizflow-huaha.json"


def discover(folder):
    root = Path(folder)
    videos = sorted(p for p in root.iterdir() if p.is_file() and p.suffix.lower() == ".mp4")
    subtitles = sorted(p for p in root.iterdir() if p.is_file() and p.suffix.lower() == ".srt")
    if len(videos) != 1 or len(subtitles) != 1:
        raise ValueError("Thư mục cần đúng một file MP4 và một file SRT.")
    return videos[0].resolve(), subtitles[0].resolve()


def mark_project(project, video, subtitle):
    from haizflow.utils.atomic_file import atomic_json

    atomic_json(Path(project["project_root"]) / MARKER,
                {"version": 1, "video": str(video), "subtitle": str(subtitle),
                 "output_directory": str(Path(project["project_directory"]))}, indent=2)


def project_settings(key):
    from haizflow.services import project_store

    project = project_store.get_project(key) if key else None
    if not project:
        return None
    try:
        data = json.loads((Path(project["project_root"]) / MARKER).read_text(encoding="utf-8"))
        return data if data.get("version") == 1 else None
    except (OSError, ValueError, TypeError, KeyError):
        return None


def preset(config):
    return config.model_copy(update={
        "project_type": "manual", "target_language": "vi", "tts_provider": "vieneu-gpu",
        "tts_voice": "vieneu:Hải Đăng", "speaker_mode": "multiple",
        "remove_original_subtitles": True, "original_subtitle_removal_mode": "blur",
        "enable_audio_separation": True, "original_video_volume": 60, "tts_volume": 100,
        "watermark_kind": "text", "watermark_text": "thuvientruyentranh.com",
        "watermark_moving": True, "watermark_opacity_percent": 20, "watermark_bold": True,
        "watermark_italic": True, "watermark_outline_percent": 0,
        "watermark_text_color": "#FFFFFF", "watermark_scale_percent": 145,
    })


def run(video_id, on_translation_published=None):
    from haizflow.pipeline import manual_tools
    from haizflow.services import video_store, subtitle_import
    from haizflow.utils.ffmpeg import _binary, get_video_duration
    from haizflow.pipeline.process_registry import check_cancellation

    video = video_store.get_video(video_id)
    settings = project_settings(video.project_key) if video else None
    if not settings:
        raise ValueError("Không tìm thấy cấu hình dự án Hoa Hạ.")
    # Input extraction is owned by the project, never overwrite the input video.
    directory = Path(video_store.get_video_dir(video_id)) / "input"
    directory.mkdir(parents=True, exist_ok=True)
    mp3 = directory / "source-audio.mp3"
    if not mp3.is_file():
        temporary = directory / "source-audio.part.mp3"
        try:
            subprocess.run([_binary("ffmpeg"), "-nostdin", "-v", "error", "-y", "-i",
                            manual_tools._video_input(video), "-vn", "-codec:a", "libmp3lame",
                            "-q:a", "2", str(temporary)], check=True, capture_output=True)
            os.replace(temporary, mp3)
        finally:
            temporary.unlink(missing_ok=True)
    video_store.update_video(video_id, status="manual_ready", manual_target_tool="")
    video = video_store.get_video(video_id)
    if not subtitle_import.has_import(video):
        subtitle_import.import_srt(video_id, settings["subtitle"],
                                  duration_ms=round(get_video_duration(
                                      manual_tools._video_input(video)) * 1000))
    video = video_store.get_video(video_id)
    video_store.update_video(video_id, files={**(video.files or {}), "huaha_source_mp3": str(mp3)})
    from haizflow.services.subtitle_import import detect_language, load_segments
    tools = ("translation", "subtitle") if detect_language(load_segments(video)) != "vi" else ("subtitle",)
    for tool in tools:
        check_cancellation(video_id)
        manual_tools.run_manual_tool_sync(video_id, tool,
            **({"on_translation_published": on_translation_published} if tool == "translation" else {}))
        current = video_store.get_video(video_id)
        if not current or current.status in {"failed", "error", "paused", "cancelled"}:
            return
    check_cancellation(video_id)
    # Importing a Chinese SRT may temporarily select a multilingual voice.
    # The translated Vietnamese output always uses the requested preset.
    video_store.update_video(video_id, tts_provider="vieneu-gpu", tts_voice="vieneu:Hải Đăng",
                             speaker_mode="multiple", subtitle_language="vi")
    from haizflow.pipeline.huaha_masks import prepare_masks
    prepare_masks(video_id)
    for tool in ("separation", "voice"):
        check_cancellation(video_id)
        manual_tools.run_manual_tool_sync(video_id, tool)
        current = video_store.get_video(video_id)
        if not current or current.status in {"failed", "error", "paused", "cancelled"}:
            return
    from haizflow.services import editor_documents
    current = video_store.get_video(video_id)
    editor_documents.replace_separated_source_audio_layer(current)
    # Add the separated bed as an independent, non-looping audio layer once.
    add_separated_bed(current)
    for tool in ("audio", "export"):
        check_cancellation(video_id)
        manual_tools.run_manual_tool_sync(video_id, tool)
        current = video_store.get_video(video_id)
        if not current or current.status in {"failed", "error", "paused", "cancelled"}:
            return
    source = Path((current.files or {})["final_video"])
    folder = Path(settings["output_directory"])
    stem = Path(settings["video"]).stem + "-HoaHa"
    destination = folder / (stem + ".mp4")
    number = 2
    while destination.exists():
        destination = folder / f"{stem} ({number}).mp4"
        number += 1
    # Exclusive creation avoids overwriting existing user files.
    with source.open("rb") as src:
        dst = destination.open("xb")
        try:
            with dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
    video_store.log_to_video(video_id, f"Đã lưu video Hoa Hạ: {destination}")


def add_separated_bed(video):
    from haizflow.services import editor_documents, video_store
    from haizflow.pipeline.manual_tools import _separated_background
    from haizflow.schemas.editor import EditorAsset, EditorClip, EditorTrack
    from haizflow.utils.ffmpeg import _binary

    separated = _separated_background(video)
    if not separated:
        raise ValueError("Chưa có âm thanh nền đã tách hợp lệ.")
    wav = separated["resolved_outputs"]["no_vocals"]
    path = Path(video_store.get_video_dir(video.video_id)) / "input" / "huaha-background.mp3"
    if not path.exists():
        temporary = path.with_suffix(".part.mp3")
        try:
            subprocess.run([_binary("ffmpeg"), "-nostdin", "-v", "error", "-y", "-i", wav,
                            "-codec:a", "libmp3lame", "-q:a", "2", str(temporary)],
                           check=True, capture_output=True)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    document = editor_documents.ensure(video)
    if any(c.clip_id == "huaha-bed-1" for c in document.clips):
        return
    def add(doc):
        doc.clips = [c for c in doc.clips if not (c.track_id == "source-audio"
                     and c.clip_id in {"source-audio-1", "separated-background-1"})]
        if not any(c.track_id == "source-audio" for c in doc.clips):
            doc.tracks = [t for t in doc.tracks if t.track_id != "source-audio"]
        doc.assets.append(EditorAsset(asset_id="huaha-bed", kind="audio", path=str(path),
            name="Nhạc và hiệu ứng", duration_ms=doc.sequence.duration_ms))
        doc.tracks.append(EditorTrack(track_id="manual-audio-huaha", kind="music",
            name="Nhạc và hiệu ứng", order=max(t.order for t in doc.tracks) + 1))
        doc.clips.append(EditorClip(clip_id="huaha-bed-1", track_id="manual-audio-huaha",
            kind="audio", asset_id="huaha-bed", name="Nhạc và hiệu ứng",
            duration_ms=doc.sequence.duration_ms, source_out_ms=doc.sequence.duration_ms,
            volume_percent=30, loop=False, metadata={"duck_with_voice": True, "asset_duration_ms": doc.sequence.duration_ms}))
        doc.audio_ducking_enabled = True
        doc.audio_ducking_reduction_db = -12
    editor_documents.mutate(video, add)
