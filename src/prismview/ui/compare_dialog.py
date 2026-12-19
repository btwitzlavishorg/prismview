"""Side-by-side image comparison dialog with synchronized zoom and pan."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from prismview.core.models import DecodedImage, DecodeError
from prismview.core.registry import decode_image, file_dialog_filter
from prismview.ui.canvas import ImageCanvas

_EXT_LABELS = {
    "jpg": "JPEG",
    "jpeg": "JPEG",
    "jpe": "JPEG",
    "jfif": "JPEG",
    "tif": "TIFF",
    "tiff": "TIFF",
    "svg": "SVG",
    "svgz": "SVGZ",
    "psd": "PSD",
    "psb": "PSD",
    "exr": "EXR",
    "hdr": "HDR",
    "rgbe": "HDR",
    "heif": "HEIF",
    "hif": "HEIF",
    "avifs": "AVIF",
    "dng": "RAW (DNG)",
}


class _CompareSignals(QObject):
    loaded = Signal(bool, int, Path, object)


class _CompareDecodeWorker(QRunnable):
    """Background decode worker for one comparison pane."""

    def __init__(self, path: Path, is_left: bool, generation: int) -> None:
        super().__init__()
        self.path = path
        self.is_left = is_left
        self.generation = generation
        self.signals = _CompareSignals()

    def run(self) -> None:
        try:
            result: object = decode_image(self.path)
        except DecodeError as err:
            result = err
        except Exception as exc:  # pragma: no cover - defensive
            result = DecodeError(
                f"Failed to decode {self.path.name}.",
                f"{type(exc).__name__}: {exc}",
            )
        self.signals.loaded.emit(self.is_left, self.generation, self.path, result)


class CompareDialog(QDialog):
    """Side-by-side comparison of two images with optional synchronized zoom/pan.

    Images are decoded asynchronously on the global thread pool so the dialog is
    immediately interactive and can be closed safely while a large image is
    still loading. Stale results from superseded loads are discarded.
    """

    def __init__(self, left_path: Path | None = None, right_path: Path | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Compare Images — Side-by-Side")
        self.resize(1100, 700)
        self._pool = QThreadPool.globalInstance()
        self._generation_left = 0
        self._generation_right = 0
        self._pending_workers: set[_CompareDecodeWorker] = set()
        self._closed = False

        root = QVBoxLayout(self)

        top = QHBoxLayout()
        self._left_btn = QPushButton("Open Left Image...")
        self._right_btn = QPushButton("Open Right Image...")
        self._sync_chk = QCheckBox("Synchronize Zoom & Pan")
        self._sync_chk.setChecked(True)
        self._fit_btn = QPushButton("Fit Both")
        self._100_btn = QPushButton("100%")

        top.addWidget(self._left_btn)
        top.addWidget(self._right_btn)
        top.addStretch()
        top.addWidget(self._sync_chk)
        top.addWidget(self._fit_btn)
        top.addWidget(self._100_btn)
        root.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._left_pane, self._left_label, self._left_canvas = self._make_pane("Left")
        self._right_pane, self._right_label, self._right_canvas = self._make_pane("Right")
        splitter.addWidget(self._left_pane)
        splitter.addWidget(self._right_pane)
        root.addWidget(splitter, 1)

        self._syncing = False
        self._left_btn.clicked.connect(lambda: self._pick_image(is_left=True))
        self._right_btn.clicked.connect(lambda: self._pick_image(is_left=False))
        self._fit_btn.clicked.connect(self._fit_both)
        self._100_btn.clicked.connect(self._actual_both)

        self._wire_sync()

        if left_path:
            self._load_side(left_path, is_left=True)
        if right_path:
            self._load_side(right_path, is_left=False)

    @staticmethod
    def _make_pane(title: str) -> tuple[QWidget, QLabel, ImageCanvas]:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel(f"{title}: (none)")
        lbl.setStyleSheet("padding: 4px 8px; font-weight: bold;")
        canvas = ImageCanvas()
        v.addWidget(lbl)
        v.addWidget(canvas, 1)
        return w, lbl, canvas

    def _wire_sync(self) -> None:
        def sync_scroll(src: ImageCanvas, dst: ImageCanvas) -> None:
            src.horizontalScrollBar().valueChanged.connect(
                lambda v: self._sync_bar(dst.horizontalScrollBar(), v)
            )
            src.verticalScrollBar().valueChanged.connect(
                lambda v: self._sync_bar(dst.verticalScrollBar(), v)
            )
            src.zoom_changed.connect(lambda z: self._sync_zoom(src, dst, z))

        sync_scroll(self._left_canvas, self._right_canvas)
        sync_scroll(self._right_canvas, self._left_canvas)

    def _sync_bar(self, bar, value: int) -> None:
        if self._syncing or not self._sync_chk.isChecked():
            return
        self._syncing = True
        bar.setValue(value)
        self._syncing = False

    def _sync_zoom(self, src: ImageCanvas, dst: ImageCanvas, z: float) -> None:
        if self._syncing or not self._sync_chk.isChecked() or dst.zoom_factor <= 0:
            return
        self._syncing = True
        dst.setTransform(src.transform())
        dst._zoom_factor = z
        self._syncing = False

    def _pick_image(self, *, is_left: bool) -> None:
        path_str, _ = QFileDialog.getOpenFileName(self, "Select Image", "", file_dialog_filter())
        if path_str:
            self._load_side(Path(path_str), is_left=is_left)

    def _load_side(self, path: Path, *, is_left: bool) -> None:
        canvas = self._left_canvas if is_left else self._right_canvas
        label = self._left_label if is_left else self._right_label
        if is_left:
            self._generation_left += 1
            generation = self._generation_left
        else:
            self._generation_right += 1
            generation = self._generation_right

        raw_ext = path.suffix.lstrip(".").lower()
        fmt_label = _EXT_LABELS.get(raw_ext, raw_ext.upper() or "IMAGE")
        label.setText(f"{path.name} ({fmt_label} • loading…)")
        canvas.show_message(f"Loading {path.name}…")

        worker = _CompareDecodeWorker(path, is_left, generation)
        self._pending_workers.add(worker)
        worker.signals.loaded.connect(
            lambda side, gen, loaded_path, result, w=worker: self._on_side_loaded(
                side, gen, loaded_path, result, w
            )
        )
        self._pool.start(worker)

    def _on_side_loaded(
        self,
        is_left: bool,
        generation: int,
        path: Path,
        result: object,
        worker: _CompareDecodeWorker,
    ) -> None:
        self._pending_workers.discard(worker)
        current = self._generation_left if is_left else self._generation_right
        if self._closed or generation != current:
            return
        canvas = self._left_canvas if is_left else self._right_canvas
        label = self._left_label if is_left else self._right_label
        if isinstance(result, DecodedImage):
            canvas.set_frames(result.frames, reset_view=True)
            m = result.metadata
            label.setText(f"{path.name} ({m.width}×{m.height} {m.format_name})")
        elif isinstance(result, DecodeError):
            canvas.show_message(result.user_message, is_error=True)
            label.setText(f"{path.name} (error: {result.user_message})")
        else:  # pragma: no cover - defensive
            canvas.show_message(f"Failed to load {path.name}", is_error=True)
            label.setText(f"{path.name} (error)")

    def _fit_both(self) -> None:
        self._left_canvas.fit_to_window()
        self._right_canvas.fit_to_window()

    def _actual_both(self) -> None:
        self._left_canvas.actual_size()
        self._right_canvas.actual_size()

    def closeEvent(self, event) -> None:
        # Invalidate in-flight decodes so late results are ignored.
        self._closed = True
        self._generation_left += 1
        self._generation_right += 1
        super().closeEvent(event)
