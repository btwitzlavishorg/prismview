"""Hardware-friendly image canvas with zoom, pan, checkerboard, animation, and DnD."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QImage,
    QPainter,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QLabel,
    QVBoxLayout,
)

from prismview.core.models import ImageFrame


def _make_checkerboard_brush(size: int = 16) -> QBrush:
    tile = QPixmap(size * 2, size * 2)
    painter = QPainter(tile)
    light = QColor("#cccccc")
    dark = QColor("#999999")
    painter.fillRect(0, 0, size, size, light)
    painter.fillRect(size, 0, size, size, dark)
    painter.fillRect(0, size, size, size, dark)
    painter.fillRect(size, size, size, size, light)
    painter.end()
    return QBrush(tile)


class ImageCanvas(QGraphicsView):
    """Primary image viewport supporting smooth zoom, pan, animation, and drop."""

    zoom_changed = Signal(float)
    files_dropped = Signal(list)  # list[Path]
    context_menu_requested = Signal(QPointF)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap_item = QGraphicsPixmapItem()
        self._pixmap_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene.addItem(self._pixmap_item)

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setAcceptDrops(True)

        self._fit_mode = True
        self._zoom_factor = 1.0
        self._bg_mode = "checkerboard"
        self._custom_bg = QColor("#1e1e1e")
        self._checker_brush = _make_checkerboard_brush(14)

        self._frames: list[ImageFrame] = []
        self._frame_idx = 0
        self._anim_timer = QTimer(self)
        self._anim_timer.setSingleShot(True)
        self._anim_timer.timeout.connect(self._advance_frame)

        # Overlay label for empty / loading / error states
        self._overlay = QLabel(self.viewport())
        self._overlay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._overlay.setWordWrap(True)
        self._overlay.setStyleSheet(
            "QLabel { color: #9aa3b2; font-size: 15px; padding: 24px; background: transparent; }"
        )
        layout = QVBoxLayout(self.viewport())
        layout.addWidget(self._overlay)
        self.show_message("Open an image or drop files here\nCtrl+O to open • Space/Arrows to browse")

    def set_background_mode(self, mode: str, custom_color: str = "#1e1e1e") -> None:
        self._bg_mode = mode
        self._custom_bg = QColor(custom_color)
        if mode == "dark":
            self.setBackgroundBrush(QBrush(QColor("#141619")))
        elif mode == "light":
            self.setBackgroundBrush(QBrush(QColor("#f0f2f5")))
        elif mode == "custom":
            self.setBackgroundBrush(QBrush(self._custom_bg))
        else:
            # Dark canvas around image; checkerboard drawn behind image item
            self.setBackgroundBrush(QBrush(QColor("#141619")))
        self.viewport().update()

    def drawBackground(self, painter: QPainter, rect) -> None:
        super().drawBackground(painter, rect)
        if self._bg_mode == "checkerboard" and not self._pixmap_item.pixmap().isNull():
            img_rect = self._pixmap_item.boundingRect()
            painter.fillRect(img_rect, self._checker_brush)

    def show_message(self, text: str, *, is_error: bool = False) -> None:
        self._anim_timer.stop()
        self._frames = []
        self._pixmap_item.setPixmap(QPixmap())
        color = "#f87171" if is_error else "#9aa3b2"
        self._overlay.setStyleSheet(
            f"QLabel {{ color: {color}; font-size: 15px; padding: 24px; background: transparent; }}"
        )
        self._overlay.setText(text)
        self._overlay.show()

    def set_frames(self, frames: list[ImageFrame], *, reset_view: bool = True) -> None:
        self._anim_timer.stop()
        self._frames = frames
        self._frame_idx = 0
        self._overlay.hide()
        if not frames:
            self.show_message("No frames to display.", is_error=True)
            return

        self._display_qimage(frames[0].image)
        if reset_view:
            self.fit_to_window()
        if len(frames) > 1:
            self._anim_timer.start(max(16, frames[0].duration_ms))

    def set_single_image(self, qimg: QImage, *, reset_view: bool = False) -> None:
        self._anim_timer.stop()
        self._frames = [ImageFrame(image=qimg)]
        self._frame_idx = 0
        self._overlay.hide()
        self._display_qimage(qimg)
        if reset_view:
            self.fit_to_window()

    def _display_qimage(self, qimg: QImage) -> None:
        pm = QPixmap.fromImage(qimg)
        self._pixmap_item.setPixmap(pm)
        self._scene.setSceneRect(self._pixmap_item.boundingRect())

    def _advance_frame(self) -> None:
        if len(self._frames) <= 1:
            return
        self._frame_idx = (self._frame_idx + 1) % len(self._frames)
        frame = self._frames[self._frame_idx]
        self._display_qimage(frame.image)
        self._anim_timer.start(max(16, frame.duration_ms))

    @property
    def zoom_factor(self) -> float:
        return self._zoom_factor

    def fit_to_window(self) -> None:
        if self._pixmap_item.pixmap().isNull():
            return
        self._fit_mode = True
        self.resetTransform()
        rect = self._pixmap_item.boundingRect()
        if rect.isEmpty():
            return
        vw = max(1, self.viewport().width() - 16)
        vh = max(1, self.viewport().height() - 16)
        scale = min(vw / rect.width(), vh / rect.height(), 1.0 if (rect.width() <= vw and rect.height() <= vh) else 100.0)
        # Allow upscaling small icons/images slightly or fitting large images cleanly
        scale = min(vw / rect.width(), vh / rect.height())
        if rect.width() < vw and rect.height() < vh:
            scale = 1.0
        self.scale(scale, scale)
        self._zoom_factor = scale
        self.zoom_changed.emit(self._zoom_factor)

    def actual_size(self) -> None:
        if self._pixmap_item.pixmap().isNull():
            return
        self._fit_mode = False
        self.resetTransform()
        self._zoom_factor = 1.0
        self.zoom_changed.emit(self._zoom_factor)

    def zoom_by(self, factor: float) -> None:
        if self._pixmap_item.pixmap().isNull():
            return
        new_zoom = self._zoom_factor * factor
        if new_zoom < 0.02 or new_zoom > 40.0:
            return
        self._fit_mode = False
        self.scale(factor, factor)
        self._zoom_factor = new_zoom
        self.zoom_changed.emit(self._zoom_factor)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._pixmap_item.pixmap().isNull():
            super().wheelEvent(event)
            return
        delta = event.angleDelta().y()
        if delta > 0:
            self.zoom_by(1.15)
        elif delta < 0:
            self.zoom_by(1.0 / 1.15)
        event.accept()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._fit_mode and not self._pixmap_item.pixmap().isNull():
            self.fit_to_window()

    def contextMenuEvent(self, event) -> None:
        self.context_menu_requested.emit(event.globalPos())

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
            if paths:
                self.files_dropped.emit(paths)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)
