"""Qt bridge for the standalone local LaMa workspace."""
from pathlib import Path
import threading
from PySide6.QtCore import QObject, Property, Signal, Slot, QThread
from PySide6.QtWidgets import QFileDialog


class _Worker(QObject):
    progress = Signal(int, int)
    finished = Signal(str, bool)

    def __init__(self, args, stop, pause):
        super().__init__()
        self.args, self.stop, self.pause = args, stop, pause

    @Slot()
    def run(self):
        try:
            from haizflow.core.paths import models_dir
            from haizflow.services.resource_packs import ResourcePackManager
            from haizflow.pipeline.lama_removal import remove_video
            ResourcePackManager().verify_installed("model-lama-inpainting")
            remove_video(*self.args, models_dir() / "lama/lama_fp32.onnx",
                         self.progress.emit, self.stop, self.pause)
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


class LamaController(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread = self._worker = None
        self._stop, self._pause = threading.Event(), threading.Event()
        self._busy, self._paused, self._percent, self._message = False, False, 0, ""
        self._suggestions = []
        self._suggesting = False

    @Property(bool, notify=changed)
    def busy(self): return self._busy
    @Property(bool, notify=changed)
    def paused(self): return self._paused
    @Property(int, notify=changed)
    def percent(self): return self._percent
    @Property(str, notify=changed)
    def message(self): return self._message
    @Property("QVariantList", notify=changed)
    def suggestions(self): return self._suggestions
    @Property(bool, notify=changed)
    def suggesting(self): return self._suggesting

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

    @Slot(result=bool)
    def ready(self):
        from haizflow.services.resource_packs import ResourcePackManager
        return ResourcePackManager().status("model-lama-inpainting") == "installed"

    @Slot(str, str, str, "QVariantList", result=bool)
    def start(self, source, destination, mode, region):
        if self._busy or not source or not destination: return False
        if not self.ready():
            self._message = "Hãy cài LaMa trong Cài đặt → Gói tài nguyên."
            self.changed.emit()
            return False
        self._stop.clear(); self._pause.clear()
        self._busy, self._paused, self._percent, self._message = True, False, 0, "Đang xử lý"
        self._thread = QThread(self)
        self._worker = _Worker((source,destination,mode,list(region)), self._stop, self._pause)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._progress)
        self._worker.finished.connect(self._finish)
        self._worker.finished.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._cleanup)
        self._thread.start()
        self.changed.emit()
        return True

    @Slot(int, int)
    def _progress(self, frame, percent):
        self._percent, self._message = percent, f"Đang xử lý · {frame} khung hình"
        self.changed.emit()

    @Slot(str, bool)
    def _finish(self, message, ok):
        self._message = message
        if ok: self._percent = 100
        self.changed.emit()

    @Slot()
    def _cleanup(self):
        self._thread.deleteLater()
        self._thread = self._worker = None
        self._busy, self._paused = False, False
        self._suggesting = False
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
