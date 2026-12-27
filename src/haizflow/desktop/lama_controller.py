"""Qt bridge for the standalone local LaMa workspace."""
from pathlib import Path
import threading
import json
import tempfile
from PySide6.QtCore import QObject, Property, Signal, Slot, QThread
from PySide6.QtWidgets import QFileDialog


class _Worker(QObject):
    progress = Signal(int, int)
    statistics = Signal(object)
    finished = Signal(str, bool)

    def __init__(self, args, stop, pause, protect=False):
        super().__init__()
        self.args, self.stop, self.pause = args, stop, pause
        self.protect = protect

    @Slot()
    def run(self):
        try:
            if self.args[2].startswith("sub-gaussian"):
                from haizflow.pipeline.huaha_blur import render_blur
                from haizflow.pipeline.huaha_gaussian import settings_from_mode
                render_blur(self.args[0], self.args[1], self.args[3], self.progress.emit, self.stop, self.pause,
                            gaussian=settings_from_mode(self.args[2]), statistics=self.statistics.emit)
                self.finished.emit("Đã xuất video.", True)
                return
            if self.args[2] == "sub-blur":
                from haizflow.pipeline.huaha_blur import render_blur
                render_blur(self.args[0], self.args[1], self.args[3], self.progress.emit, self.stop, self.pause)
                self.finished.emit("Đã xuất video.", True)
                return
            from haizflow.core.paths import models_dir
            from haizflow.services.resource_packs import ResourcePackManager
            from haizflow.pipeline.lama_removal import remove_video
            ResourcePackManager().verify_installed("model-lama-inpainting")
            remove_video(*self.args, models_dir() / "lama/lama_fp32.onnx",
                         self.progress.emit, self.stop, self.pause, self.protect, self.statistics.emit)
            self.finished.emit("Đã xuất video.", True)
        except InterruptedError:
            self.finished.emit("Đã hủy xử lý.", False)
        except Exception as exc:
            self.finished.emit(str(exc), False)


class _SuggestWorker(QObject):
    finished = Signal(object, str)

    def __init__(self, source, mode):
        super().__init__()
        self.source, self.mode = source, mode

    @Slot()
    def run(self):
        try:
            from haizflow.pipeline.lama_removal import suggest_regions
            boxes = suggest_regions(self.source, self.mode)
            self.finished.emit(boxes, "Hãy kiểm tra và chỉnh vùng gợi ý trước khi xóa." if boxes
                               else "Không tìm thấy vùng ổn định. Hãy nhập tọa độ thủ công.")
        except Exception as exc:
            self.finished.emit([], str(exc))


class _WorkspaceWorker(QObject):
    result = Signal(object)
    finished = Signal(str, bool)

    def __init__(self, kind, args, stop):
        super().__init__()
        self.kind, self.args, self.stop = kind, args, stop

    @Slot()
    def run(self):
        try:
            if self.kind == "preview" and self.args[2].startswith("sub-gaussian"):
                from haizflow.pipeline.gaussian_preview import run_isolated_preview
                result = run_isolated_preview(*self.args, self.stop)
                self.result.emit(result)
                self.finished.emit(result.get("error") or "Đã cập nhật xem trước.", not bool(result.get("error")))
                return
            from haizflow.pipeline.cleanframe_regions import extract_mp3, read_frame, normalize_regions
            if self.kind == "audio":
                outputs, errors = [], []
                for path in self.args:
                    if self.stop.is_set(): break
                    try: outputs.append(extract_mp3(path))
                    except Exception as exc: errors.append(f"{Path(path).name}: {exc}")
                self.result.emit({"kind": "audio", "outputs": outputs})
                self.finished.emit(f"Đã xuất {len(outputs)} MP3." +
                                   (" Lỗi: " + "; ".join(errors) if errors else ""), not errors)
                return
            source, seconds, mode, regions, protect, processed, target = self.args
            gaussian_mode = mode.startswith("sub-gaussian")
            gaussian_settings = None
            if gaussian_mode:
                from haizflow.pipeline.huaha_gaussian import settings_from_mode
                gaussian_settings = settings_from_mode(mode)
                if regions and all(isinstance(r, dict) and r.get("automatic") for r in regions):
                    regions = []
            blur_only = mode == "sub-blur" or gaussian_mode
            if processed and not blur_only:
                from haizflow.services.resource_packs import ResourcePackManager
                manager = ResourcePackManager()
                if manager.status("model-lama-inpainting") != "installed":
                    self.finished.emit("Thiếu hoặc hỏng model LaMa. Mở Cài đặt → Gói tài nguyên → LaMa để cài hoặc sửa.", False)
                    return
                if mode == "sub" and manager.status("engine-lama-cuda") != "installed":
                    self.finished.emit("Hãy cài LaMa CUDA trong Cài đặt → Gói tài nguyên.", False)
                    return
            if blur_only:
                mode = "sub"
            frame = read_frame(source, seconds)
            detected, detection_error = [], ""
            tracked_boxes = None
            if not processed and not blur_only and mode == "sub" and regions and any(item.get("track") for item in regions):
                from haizflow.pipeline.huaha_lama_tracking import tracked_subtitle_boxes
                height, width = frame.shape[:2]
                tracked_boxes, tracked_frame = tracked_subtitle_boxes(source, seconds, regions, width, height)
                if tracked_frame is not None:
                    frame = tracked_frame
                if not processed:
                    detected = [[100*x/width, 100*y/height, 100*(r-x)/width, 100*(b-y)/height]
                                for x, y, r, b in tracked_boxes]
            if mode == "sub" and not processed and not regions:
                try:
                    if gaussian_mode:
                        from haizflow.pipeline.huaha_gaussian import detect_bands
                        from haizflow.pipeline.lama_removal import region_box
                        h, w = frame.shape[:2]
                        detected = [list(band) for band in detect_bands(frame)]
                        boxes = [region_box(band, w, h) for band in detected]
                    elif blur_only:
                        from haizflow.pipeline.huaha_detector import detect_region, expand_subtitle_box
                        box = detect_region(frame)
                        if box:
                            h, w = frame.shape[:2]
                            detected.append(list(expand_subtitle_box(box, w, h)))
                    else:
                        from haizflow.pipeline.huaha_lama_inpainting import subtitle_box
                        box = subtitle_box(frame)
                        if box:
                            x, y, r, b = box
                            h, w = frame.shape[:2]
                            detected.append([100*x/w, 100*y/h, 100*(r-x)/w, 100*(b-y)/h])
                except Exception as exc:
                    detection_error = "Không nhận diện được phụ đề. Kiểm tra gói tài nguyên. " + str(exc)
            if processed:
                from PIL import Image
                Image.fromarray(frame).save(target + ".source.png", "PNG")
                from haizflow.core.paths import models_dir
                from haizflow.services.resource_packs import ResourcePackManager
                from haizflow.pipeline.lama_removal import LamaInpainter, region_box
                from haizflow.pipeline.huaha_lama_inpainting import SubtitleInpainter, subtitle_box, subtitle_mask
                from haizflow.pipeline.huaha_detector import detect_region
                if not blur_only:
                    ResourcePackManager().verify_installed("model-lama-inpainting")
                height, width = frame.shape[:2]
                found = detect_region(frame) if protect else None
                protected = region_box(found, width, height) if found and protect and mode in ("watermark", "logo") else None
                if tracked_boxes is not None:
                    boxes = tracked_boxes
                elif gaussian_mode and not regions:
                    from haizflow.pipeline.huaha_gaussian import detect_bands
                    boxes = [region_box(band, width, height) for band in detect_bands(frame)]
                elif mode == "sub" and not regions:
                    if blur_only:
                        from haizflow.pipeline.huaha_detector import expand_subtitle_box
                        found = detect_region(frame)
                        boxes = [region_box(expand_subtitle_box(found, width, height), width, height)] if found else []
                    else:
                        found = subtitle_box(frame)
                        boxes = [found] if found else []
                else:
                    boxes = [item["box"] for item in normalize_regions(regions, width, height, 1e12)
                             if item["start"] <= seconds < item["end"]]
                if gaussian_mode:
                    from haizflow.pipeline.huaha_gaussian import apply_bands
                    from haizflow.pipeline.huaha_pro import expand_bounds
                    expanded = []
                    for box in boxes:
                        index = len(expanded)
                        padded = regions and index < len(regions) and regions[index].get("padded", False)
                        x,y,r,b = expand_bounds(box, width, height) if regions and not padded else box
                        expanded.append((100*x/width,100*y/height,100*(r-x)/width,100*(b-y)/height))
                    frame = apply_bands(frame, expanded, gaussian_settings)
                elif blur_only:
                    from haizflow.pipeline.huaha_blur import blur_frame
                    for box in boxes:
                        x,y,r,b = box
                        frame = blur_frame(frame, (100*x/width,100*y/height,100*(r-x)/width,100*(b-y)/height))
                else:
                    use_subtitle_inpainting = mode == "sub" and (not regions or tracked_boxes is not None)
                    if mode == "sub":
                        from haizflow.pipeline.lama_cuda import LamaCuda
                        from haizflow.core.model_integrity import verify_subtitle_ocr_models
                        directory = verify_subtitle_ocr_models(models_dir() / "subtitle-ocr")
                        with LamaCuda(models_dir() / "lama/lama_fp32.onnx", directory / "subtitle-det.onnx") as cuda:
                            subtitle_inpainter = SubtitleInpainter(cuda.lama)
                            if regions:
                                boxes = []
                                for item in normalize_regions(regions, width, height, 1e12):
                                    if item["start"] <= seconds < item["end"]:
                                        box = subtitle_box(frame, item["box"], cuda.detector)
                                        if box and not item["track"]:
                                            a, c, d, e = item["box"]
                                            box = (max(a, box[0]), max(c, box[1]), min(d, box[2]), min(e, box[3]))
                                            if box[0] >= box[2] or box[1] >= box[3]:
                                                box = None
                                        if box:
                                            boxes.append(box)
                            else:
                                found = subtitle_box(frame, session=cuda.detector)
                                boxes = [found] if found else []
                            mask = subtitle_mask((width, height), boxes)
                            overlay = Image.new("RGBA", (width, height), (255, 55, 55, 0))
                            overlay.putalpha(mask.point(lambda value: round(value * .45)))
                            overlay.save(target + ".mask.png", "PNG")
                            for box in boxes:
                                frame = subtitle_inpainter.apply(frame, box)
                    else:
                        inpainter = LamaInpainter(models_dir() / "lama/lama_fp32.onnx")
                        for box in boxes:
                            frame = inpainter.apply(frame, box, protected)
            from PIL import Image
            Image.fromarray(frame).save(target, "PNG")
            self.result.emit({"kind": "preview", "path": target, "processed": processed, "detected": detected,
                              "mask": bool(processed and Path(target + ".mask.png").exists())})
            self.finished.emit(detection_error or "Đã cập nhật xem trước.", not bool(detection_error))
        except Exception as exc:
            self.finished.emit(str(exc), False)


class LamaController(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread = self._worker = None
        self._stop, self._pause = threading.Event(), threading.Event()
        self._busy, self._paused, self._percent, self._message = False, False, 0, ""
        self._suggestions = []
        self._suggesting = False
        self._duration = 0.0
        self._width = self._height = 1
        self._preview_url = ""
        self._mask_url = ""
        self._original_url = ""
        self._activity = ""
        self._audio_outputs = []
        self._detected_boxes = []
        self._preview_dir = tempfile.TemporaryDirectory(prefix="haiz-preview-")
        self._preview_number = 0

    @Property(bool, notify=changed)
    def busy(self): return self._busy
    @Property(bool, notify=changed)
    def paused(self): return self._paused
    @Property(float, notify=changed)
    def percent(self): return self._percent
    @Property(str, notify=changed)
    def message(self): return self._message
    @Property("QVariantList", notify=changed)
    def suggestions(self): return self._suggestions
    @Property(bool, notify=changed)
    def suggesting(self): return self._suggesting
    @Property(int, notify=changed)
    def frameWidth(self): return self._width
    @Property(int, notify=changed)
    def frameHeight(self): return self._height
    @Property(float, notify=changed)
    def duration(self): return self._duration
    @Property(str, notify=changed)
    def previewUrl(self): return self._preview_url
    @Property(str, notify=changed)
    def maskUrl(self): return self._mask_url
    @Property("QVariantList", notify=changed)
    def detectedBoxes(self): return self._detected_boxes
    @Property(str, notify=changed)
    def originalUrl(self): return self._original_url
    @Property(str, notify=changed)
    def activity(self): return self._activity
    @Property("QVariantList", notify=changed)
    def audioOutputs(self): return self._audio_outputs

    @Slot(str, result=str)
    def localPath(self, url):
        from PySide6.QtCore import QUrl
        return QUrl(url).toLocalFile()

    @Slot(str, result=bool)
    def loadSource(self, source):
        if self._busy or not source: return False
        try:
            from haizflow.pipeline.cleanframe_regions import probe_media
            data = probe_media(source)
            if not any(s["codec_type"] == "video" for s in data["streams"]):
                raise ValueError("Tệp không có video.")
            stream = next(s for s in data["streams"] if s["codec_type"] == "video")
            self._width, self._height = int(stream["width"]), int(stream["height"])
            self._duration = float(data["format"].get("duration") or 0)
            if self._duration <= 0: raise ValueError("Không xác định được thời lượng.")
            self._preview_url = ""
            self._mask_url = ""
            self._original_url = ""
            self._detected_boxes = []
            self._message = "Đã mở video."
            self.changed.emit()
            return True
        except Exception as exc:
            self._message = str(exc); self.changed.emit(); return False

    def _workspace_task(self, kind, args):
        if self._busy: return False
        self._stop.clear(); self._pause.clear()
        self._busy, self._paused, self._activity = True, False, kind
        self._message = "Đang trích xuất MP3…" if kind == "audio" else "Đang tạo xem trước…"
        self._thread = QThread(self)
        self._worker = _WorkspaceWorker(kind, args, self._stop)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.result.connect(self._workspace_result)
        self._worker.finished.connect(self._finish)
        self._worker.finished.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._cleanup)
        self._thread.start(); self.changed.emit()
        return True

    @Slot(object)
    def _workspace_result(self, result):
        if result["kind"] == "preview":
            from PySide6.QtCore import QUrl
            url = QUrl.fromLocalFile(result["path"]).toString()
            if result["processed"]:
                self._original_url = QUrl.fromLocalFile(result["path"] + ".source.png").toString()
                self._preview_url = url
                self._mask_url = (QUrl.fromLocalFile(result["path"] + ".mask.png").toString()
                                  if result.get("mask") else "")
            else:
                self._original_url = url
                self._mask_url = ""
                self._detected_boxes = result.get("detected", [])
        else:
            self._audio_outputs = result["outputs"]
        self.changed.emit()

    @Slot(str, float, str, "QVariantList", bool, bool, result=bool)
    def preview(self, source, seconds, mode, regions, protect, processed):
        if self._busy or not source: return False
        if processed:
            self._preview_url = ""
            self._mask_url = ""
        self._preview_number += 1
        target = str(Path(self._preview_dir.name) / f"frame-{self._preview_number}.png")
        return self._workspace_task("preview", (source, seconds, mode, regions, protect, processed, target))

    @Slot(result="QVariantList")
    def chooseVideos(self):
        return QFileDialog.getOpenFileNames(None, "Chọn video MP4", "", "MP4 (*.mp4)")[0]

    @Slot("QVariantList", result=bool)
    def extractAudio(self, paths):
        paths = list(dict.fromkeys(str(p) for p in paths if str(p).lower().endswith(".mp4")))
        if not paths or self._busy: return False
        self._audio_outputs = []
        return self._workspace_task("audio", paths)

    @Slot()
    def openAudioFolder(self):
        if self._audio_outputs:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._audio_outputs[-1]).parent)))

    @Slot("QVariantList", result=bool)
    def saveRegions(self, regions):
        path = QFileDialog.getSaveFileName(None, "Lưu mẫu vùng", "regions.json", "JSON (*.json)")[0]
        if not path: return False
        try:
            Path(path).write_text(json.dumps(regions, ensure_ascii=False, indent=2), encoding="utf-8")
            self._message = "Đã lưu mẫu vùng."
        except OSError as exc: self._message = str(exc)
        self.changed.emit()
        return True

    @Slot(result="QVariantList")
    def loadRegions(self):
        path = QFileDialog.getOpenFileName(None, "Mở mẫu vùng", "", "JSON (*.json)")[0]
        if not path: return []
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, list) or not all(isinstance(x, dict) and len(x.get("box", [])) == 4 for x in data):
                raise ValueError("Mẫu vùng không hợp lệ.")
            return data
        except (OSError, ValueError, TypeError) as exc:
            self._message = str(exc); self.changed.emit(); return []

    @Slot()
    def clearSuggestions(self):
        self._suggestions = []
        self.changed.emit()

    @Slot(str, str)
    def suggest(self, source, mode):
        if self._busy or not source: return
        self._busy, self._paused, self._percent = True, False, 0
        self._suggesting = True
        self._message, self._suggestions = "Đang tìm vùng lớp phủ…", []
        self._thread = QThread(self)
        self._worker = _SuggestWorker(source, mode)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._suggested)
        self._worker.finished.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._cleanup)
        self._thread.start()
        self.changed.emit()

    @Slot(object, str)
    def _suggested(self, boxes, message):
        self._suggestions, self._message = boxes, message
        self.changed.emit()

    @Slot(result=str)
    def chooseInput(self):
        return QFileDialog.getOpenFileName(None, "Chọn video", "", "Video (*.mp4 *.mkv *.mov *.webm)")[0]

    @Slot(str, result=str)
    def chooseOutput(self, source):
        path = Path(source) if source else Path.home() / "video.mp4"
        return QFileDialog.getSaveFileName(None, "Lưu video mới", str(path.with_name(path.stem + "-clean.mp4")),
                                           "MP4 (*.mp4)")[0]

    @Slot(str, result=str)
    def defaultOutput(self, source):
        path = Path(source)
        for i in range(10000):
            candidate = path.with_name(path.stem + "-clean" + (f"-{i}" if i else "") + ".mp4")
            if not candidate.exists(): return str(candidate)
        return ""

    renderComplete = Signal(str, str)

    @Slot(result=bool)
    def ready(self):
        from haizflow.services.resource_packs import ResourcePackManager
        return ResourcePackManager().status("model-lama-inpainting") == "installed"

    @Slot(str, str, str, "QVariantList", result=bool)
    def start(self, source, destination, mode, region):
        return self.startProtected(source, destination, mode, region, False)

    @Slot(str, str, str, "QVariantList", bool, result=bool)
    def startProtected(self, source, destination, mode, region, protect):
        if self._busy or not source or not destination: return False
        if mode != "sub-blur" and not mode.startswith("sub-gaussian") and not self.ready():
            self._message = "Hãy cài LaMa trong Cài đặt → Gói tài nguyên."
            self.changed.emit()
            return False
        if mode == "sub":
            from haizflow.services.resource_packs import ResourcePackManager
            if ResourcePackManager().status("engine-lama-cuda") != "installed":
                self._message = "Hãy cài LaMa CUDA trong Cài đặt → Gói tài nguyên."
                self.changed.emit()
                return False
        self._stop.clear(); self._pause.clear()
        self._busy, self._paused, self._percent, self._message = True, False, 0, "Đang xử lý"
        self._render_paths = (source, destination)
        self._activity = "render"
        self._thread = QThread(self)
        self._worker = _Worker((source,destination,mode,list(region)), self._stop, self._pause, protect)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._progress)
        self._worker.statistics.connect(self._statistics)
        self._worker.finished.connect(self._finish)
        self._worker.finished.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._cleanup)
        self._thread.start()
        self.changed.emit()
        return True

    @Slot(int, int)
    def _progress(self, frame, percent):
        self._percent, self._message = percent, f"Đang xử lý · {frame} khung hình · {percent}%"
        self.changed.emit()

    @Slot(object)
    def _statistics(self, data):
        def duration(seconds):
            if seconds is None:
                return "chưa ước tính"
            seconds = max(0, round(seconds))
            hours, remainder = divmod(seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

        self._percent = data["percent"]
        stage = {"checking": "Đang kiểm tra dấu thời gian video",
                 "initializing": "Đang khởi tạo " + data.get("backend", ""),
                 "processing": "Đang xử lý " + data.get("backend", ""), "finalizing": "Đang hoàn tất video",
                 "complete": "Hoàn tất"}.get(data["stage"], "Đang xử lý")
        self._message = (f'{stage} · {data["frame"]:,}/{data["total"]:,} khung hình · '
                         f'{data["percent"]:.2f}% · {data["fps"]:.1f} fps · '
                         f'Còn {duration(data["remaining"])} · '
                         f'Có sub {data["detected"]:,} · Bỏ qua {data["skipped"]:,}')
        self.changed.emit()

    @Slot(str, bool)
    def _finish(self, message, ok):
        self._message = message
        if ok: self._percent = 100
        if ok and self._activity == "render":
            from PySide6.QtCore import QUrl
            self.renderComplete.emit(*(QUrl.fromLocalFile(p).toString() for p in self._render_paths))
        self.changed.emit()

    @Slot()
    def _cleanup(self):
        self._thread.deleteLater()
        self._thread = self._worker = None
        self._busy, self._paused = False, False
        self._suggesting = False
        self._activity = ""
        self.changed.emit()

    @Slot()
    def togglePause(self):
        if not self._busy: return
        self._paused = not self._paused
        self._pause.set() if self._paused else self._pause.clear()
        self.changed.emit()

    @Slot()
    def cancel(self):
        self._stop.set()
        self._pause.clear()

    def shutdown(self):
        """Stop owned threads before the Qt parent is destroyed."""
        self._stop.set()
        self._pause.clear()
        thread = self._thread
        if thread is not None and thread.isRunning():
            thread.quit()
            thread.wait()
