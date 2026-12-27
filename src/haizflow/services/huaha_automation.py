"""Hoa Ha project preset and resumable manual-tool orchestration."""
import json
import os
import shutil
import subprocess
from pathlib import Path

MARKER = ".haizflow-huaha.json"


def voice_progress_detail(current, total, elapsed):
    """Use completed clips to estimate remaining time after a warm-up."""
    current = max(0, min(current, total))
    elapsed = max(0, elapsed)
    def clock(seconds):
        minutes, seconds = divmod(round(seconds), 60)
        return f"{minutes}:{seconds:02d}"
    eta = round(elapsed * (total - current) / current) if current >= 3 else None
    detail = f"Đang tạo giọng · {current}/{total} câu · đã chạy {clock(elapsed)}"
    if eta is not None:
        detail += f" · còn ~{clock(eta)}"
    return detail, eta


def discover(folder):
    root = Path(folder)
    videos = sorted(p for p in root.iterdir() if p.is_file() and p.suffix.lower() == ".mp4")
    subtitles = sorted(p for p in root.iterdir() if p.is_file() and p.suffix.lower() in {".srt", ".str"})
    if len(videos) != 1 or len(subtitles) != 1:
        raise ValueError("Thư mục cần đúng một file MP4 và một file SRT.")
    return videos[0].resolve(), subtitles[0].resolve()


def mark_project(project, video, subtitle, *, pro=False, gian_the_viet=False):
    from haizflow.utils.atomic_file import atomic_json

    atomic_json(Path(project["project_root"]) / MARKER,
                {"version": 1, "variant": "gian-the-viet" if gian_the_viet else "pro" if pro else "autovn", "video": str(video), "subtitle": str(subtitle),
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


def is_pro(key):
    settings = project_settings(key)
    return bool(settings and settings.get("variant") == "pro")


def is_gian_the_viet(key):
    settings = project_settings(key)
    return bool(settings and settings.get("variant") == "gian-the-viet")


def uses_pro_audio(key):
    settings = project_settings(key)
    return bool(settings and settings.get("variant") in {"pro", "gian-the-viet"})


def preset(config, *, variant=None):
    style = config.subtitle_style.model_copy(update={
        "font_size": 84, "position_x_percent": 50, "position_y_percent": 92,
        "box_height_percent": 12, "letter_spacing": 1, "word_spacing": 0.5,
        "letter_spacing_em": 0, "word_spacing_em": 0,
    })
    return config.model_copy(update={
        "project_type": "manual", "target_language": "vi", "tts_provider": "vieneu-gpu",
        "subtitle_style": style, "subtitle_layout_override": True,
        "tts_voice": "vieneu:Hải Đăng", "speaker_mode": "multiple",
        "remove_original_subtitles": variant != "gian-the-viet", "original_subtitle_removal_mode": "blur",
        "enable_audio_separation": True, "original_video_volume": 60, "tts_volume": 100,
        "watermark_kind": "text", "watermark_text": "thuvientruyentranh.com",
        "watermark_moving": True, "watermark_opacity_percent": 20, "watermark_bold": True,
        "watermark_italic": True, "watermark_outline_percent": 0,
        "watermark_text_color": "#FFFFFF", "watermark_scale_percent": 145,
    })


def run(video_id, on_subtitle_published=None):
    from haizflow.pipeline import manual_tools
    from haizflow.services import video_store
    from haizflow.utils.ffmpeg import _binary
    from haizflow.pipeline.process_registry import check_cancellation

    video = video_store.get_video(video_id)
    settings = project_settings(video.project_key) if video else None
    if not settings:
        raise ValueError("Không tìm thấy cấu hình dự án Hoa Hạ.")
    migrate_layout(video)
    video_store.update_video(video_id, status="manual_ready", manual_target_tool="",
                             step="huaha_import", step_detail="Đang nhập phụ đề SRT")
    video = video_store.get_video(video_id)
    if not _import_subtitle_if_needed(video, settings["subtitle"], manual_tools._video_input(video)):
        raise RuntimeError("Không thể nhập phụ đề SRT vào dự án.")
    video = video_store.get_video(video_id)
    video_store.log_to_video(video_id, "Đã nhập SRT trực tiếp, bỏ qua dịch phụ đề.")
    if on_subtitle_published is not None:
        on_subtitle_published(video_id)
    # Input extraction is owned by the project, never overwrite the input video.
    directory = Path(video_store.get_video_dir(video_id)) / "input"
    directory.mkdir(parents=True, exist_ok=True)
    mp3 = directory / "source-audio.mp3"
    if not mp3.is_file() or mp3.stat().st_size == 0:
        temporary = directory / "source-audio.part.mp3"
        try:
            subprocess.run([_binary("ffmpeg"), "-nostdin", "-v", "error", "-y", "-i",
                            manual_tools._video_input(video), "-vn", "-codec:a", "libmp3lame",
                            "-q:a", "2", str(temporary)], check=True, capture_output=True)
            os.replace(temporary, mp3)
        finally:
            temporary.unlink(missing_ok=True)
    video = video_store.get_video(video_id)
    video = video_store.get_video(video_id)
    video_store.update_video(video_id, files={**(video.files or {}), "huaha_source_mp3": str(mp3)})
    # import_srt already publishes the editable subtitle document. Never invoke
    # recognition or translation for this preset.
    from haizflow.services.subtitle_import import load_segments, detect_language
    if detect_language(load_segments(video)) == "zh":
        raise ValueError("SRT đang chứa tiếng Trung. Hãy chọn SRT tiếng Việt để tạo giọng VieNeu; dự án không tự dịch.")
    check_cancellation(video_id)
    video_store.update_video(video_id, tts_provider="vieneu-gpu", tts_voice="vieneu:Hải Đăng",
                             speaker_mode="multiple", subtitle_language="vi")
    if settings.get("variant") != "gian-the-viet":
        from haizflow.pipeline.huaha_masks import prepare_masks
        mask_path = prepare_masks(video_id)
        publish_mask_layer(video_id, mask_path)
    for tool in ("separation", "voice"):
        check_cancellation(video_id)
        manual_tools.run_manual_tool_sync(video_id, tool)
        current = video_store.get_video(video_id)
        if not current or current.status in {"failed", "error", "paused", "cancelled"}:
            return
        if tool == "separation" and settings.get("variant") in {"pro", "gian-the-viet"}:
            configure_pro_audio(current, settings)
    from haizflow.services import editor_documents
    current = video_store.get_video(video_id)
    if settings.get("variant") not in {"pro", "gian-the-viet"}:
        editor_documents.replace_separated_source_audio_layer(current)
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


def discover_pro_mp3(video_path):
    """Find an MP3 beside the source video, in stable alphabetical order."""
    folder = Path(video_path).parent
    candidates = sorted(
        (path for path in folder.iterdir() if path.is_file() and path.suffix.casefold() == ".mp3"),
        key=lambda path: (path.name.casefold(), path.name),
    )
    return candidates[0] if candidates else None


def configure_pro_audio(video, settings):
    """Configure only the Pro timeline after a successful separation."""
    from haizflow.pipeline.manual_tools import _separated_background
    from haizflow.services import editor_documents, manual_media_layers, video_store

    if settings.get("variant") not in {"pro", "gian-the-viet"} or not uses_pro_audio(video.project_key):
        return
    if not _separated_background(video):
        raise ValueError("Chưa có kết quả tách âm thanh hợp lệ.")

    def remove_automatic_audio(doc):
        doc.clips = [clip for clip in doc.clips if not (
            (clip.clip_id == "source-audio-1" and clip.track_id == "source-audio"
             and clip.asset_id == "source")
            or (clip.clip_id == "huaha-bed-1" and clip.track_id == "manual-audio-huaha"
                and clip.asset_id == "huaha-bed")
            or (clip.clip_id == "separated-background-1" and clip.track_id == "source-audio"
                and clip.asset_id == "separated-background")
        )]
        occupied = {clip.track_id for clip in doc.clips}
        doc.tracks = [track for track in doc.tracks if not (
            track.track_id in {"source-audio", "manual-audio-huaha"} and track.track_id not in occupied
        )]
        doc.huaha_pro_source_removed = True

    document, _, _ = editor_documents.mutate(video, remove_automatic_audio)
    if document.huaha_pro_audio_initialized:
        return
    path = discover_pro_mp3(settings["video"])
    if path is None:
        raise ValueError("Không tìm thấy MP3 trong thư mục video. Hãy đặt một file .mp3 vào đó rồi tiếp tục dự án.")
    if sum(track.track_id.startswith(manual_media_layers.AUDIO_PREFIX) for track in document.tracks) >= manual_media_layers.MAX_AUDIO_LAYERS:
        raise ValueError("Đã đạt giới hạn lớp âm thanh thêm. Hãy xóa một lớp rồi tiếp tục.")
    asset, _ = manual_media_layers.import_media(video.video_id, path, "audio")

    def add_mp3(doc):
        if doc.huaha_pro_audio_initialized:
            return
        track_id = manual_media_layers.add_audio(doc, asset, 0)
        if not track_id:
            raise ValueError("Không thể thêm MP3 vào dòng thời gian.")
        clip = next(clip for clip in doc.clips if clip.track_id == track_id)
        clip.volume_percent = 30
        clip.loop = False
        clip.metadata["duck_with_voice"] = True
        clip.metadata["huaha_pro_auto"] = True
        doc.audio_ducking_enabled = True
        doc.audio_ducking_reduction_db = -12
        doc.huaha_pro_audio_initialized = True

    editor_documents.mutate(video, add_mp3)
    video_store.log_to_video(video.video_id, f"Đã thêm MP3 vào Âm thanh thêm: {path.name} · 30%")


def publish_mask_layer(video_id, path):
    """Expose the generated per-frame masks in the editable project timeline."""
    from haizflow.services import editor_documents, video_store

    video = video_store.get_video(video_id)
    if not video or not project_settings(video.project_key):
        return
    if not Path(path).is_file():
        raise ValueError("Chưa có dữ liệu che phụ đề.")

    pro = is_pro(video.project_key)
    def configure(doc):
        configure_mask_layer(doc)
        if pro:
            from haizflow.services import ocr_layers
            clip = next(c for c in doc.clips if c.clip_id == ocr_layers.PRIMARY_CLIP)
            if "band_opacity" not in clip.metadata:
                clip.metadata["band_opacity"] = 20
                if clip.metadata.get("band_color", "#FFFFFF").upper() == "#FFFFFF":
                    clip.metadata["band_color"] = "#000000"
            clip.metadata.setdefault("band_color", "#000000")
            clip.metadata["huaha_color_band"] = True
            clip.metadata.setdefault("blur_strength", 200)
    editor_documents.mutate(video, configure)


def configure_mask_layer(doc):
    from haizflow.services import ocr_layers

    ocr_layers.ensure_primary(doc)
    track = next(t for t in doc.tracks if t.track_id == ocr_layers.PRIMARY_TRACK)
    clip = next(c for c in doc.clips if c.clip_id == ocr_layers.PRIMARY_CLIP)
    track.name = clip.name = "Che phụ đề"
    if track.order == -1:
        track.order = 35
    clip.metadata = {**clip.metadata, "huaha_dynamic": True}
    clip.metadata.setdefault("blur_strength", 200)


def migrate_layout(video):
    """Upgrade the old Hoa Ha default once, preserving custom styles."""
    from haizflow.services import editor_documents, video_store

    style = video.subtitle_style
    old_spacing = (style.letter_spacing, style.word_spacing)
    if (style.position_y_percent not in (89, 92) or old_spacing not in ((0, 0), (4, 4))
            or style.letter_spacing_em != .2 or style.word_spacing_em != .2):
        return
    updated = style.model_copy(update={"position_y_percent": 92, "letter_spacing": 1, "word_spacing": .5,
                                       "letter_spacing_em": 0, "word_spacing_em": 0})
    def update(doc):
        for item in doc.styles:
            if (item.style_id == doc.default_subtitle_style_id and item.position_y_percent in (89, 92)
                    and (item.letter_spacing, item.word_spacing) == old_spacing
                    and item.letter_spacing_em == .2 and item.word_spacing_em == .2):
                item.position_y_percent = 92
                item.letter_spacing, item.word_spacing = 1, .5
                item.letter_spacing_em = item.word_spacing_em = 0
    if editor_documents.load(video.video_id) is not None:
        editor_documents.mutate(video, update)
    video_store.update_video(video.video_id, subtitle_style=updated, subtitle_layout_override=True)


def _import_subtitle_if_needed(video, path, source):
    """Reuse an intact project copy only when it matches the selected SRT."""
    from haizflow.services import subtitle_import
    from haizflow.utils.ffmpeg import get_video_duration

    record = (video.files or {}).get("imported_source_srt") or {}
    try:
        subtitle_import.load_segments(video)  # Also verifies the source identity.
        saved = Path(record["segments"]).parent / "source.srt"
        if saved.read_bytes() == Path(path).read_bytes():
            return True
    except (OSError, ValueError, KeyError, TypeError):
        pass
    subtitle_import.import_srt(video.video_id, path,
                               duration_ms=round(get_video_duration(source) * 1000), language="vi")
    return True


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
