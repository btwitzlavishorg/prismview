"""Bottom thumbnail filmstrip with lazy asynchronous thumbnail generation."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QWidget

from prismview.core.cache import ThumbnailCache
from prismview.core.directory import DirectoryEntry
from prismview.core.workers import ThumbnailWorker


class FilmstripWidget(QListWidget):
    """Horizontal thumbnail strip supporting thousands of images smoothly."""

    image_selected = Signal(Path)

    def __init__(self, thumb_cache: ThumbnailCache, thread_pool: QThreadPool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._thumb_cache = thumb_cache
        self._pool = thread_pool
        self._entries: list[DirectoryEntry] = []
        self._path_to_row: dict[Path, int] = {}
        self._requested: set[Path] = set()
        self._suppress_signal = False

        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setFlow(QListWidget.Flow.LeftToRight)
        self.setWrapping(False)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMovement(QListWidget.Movement.Static)
        self.setIconSize(QSize(96, 72))
        self.setGridSize(QSize(112, 98))
        self.setFixedHeight(118)
        self.setHorizontalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setUniformItemSizes(True)

        self.currentRowChanged.connect(self._on_row_changed)
        self.horizontalScrollBar().valueChanged.connect(self._request_visible_thumbnails)

    def set_entries(self, entries: list[DirectoryEntry], current_path: Path | None = None) -> None:
        self._suppress_signal = True
        self.clear()
        self._entries = entries
        self._path_to_row.clear()
        self._requested.clear()

        placeholder = QPixmap(96, 72)
        placeholder.fill(Qt.GlobalColor.darkGray)
        placeholder_icon = QIcon(placeholder)

        selected_row = -1
        for idx, entry in enumerate(entries):
            item = QListWidgetItem(placeholder_icon, entry.name)
            item.setData(Qt.ItemDataRole.UserRole, entry.path)
            item.setToolTip(entry.name)
            self.addItem(item)
            self._path_to_row[entry.path] = idx
            if current_path is not None and entry.path == current_path:
                selected_row = idx

        if selected_row >= 0:
            self.setCurrentRow(selected_row)
            self.scrollToItem(self.item(selected_row))
        self._suppress_signal = False
        self._request_visible_thumbnails()

    def select_path(self, path: Path) -> None:
        row = self._path_to_row.get(path)
        if row is not None and row != self.currentRow():
            self._suppress_signal = True
            self.setCurrentRow(row)
            self.scrollToItem(self.item(row))
            self._suppress_signal = False
            self._request_visible_thumbnails()

    def _on_row_changed(self, row: int) -> None:
        if self._suppress_signal or row < 0 or row >= len(self._entries):
            return
        self.image_selected.emit(self._entries[row].path)
        self._request_visible_thumbnails()

    def _request_visible_thumbnails(self) -> None:
        if not self._entries:
            return
        cur = max(0, self.currentRow())
        # Determine approximate visible window around scroll position + current selection
        first_visible = self.indexAt(self.viewport().rect().topLeft()).row()
        last_visible = self.indexAt(self.viewport().rect().bottomRight()).row()
        if first_visible < 0:
            first_visible = max(0, cur - 8)
        if last_visible < 0:
            last_visible = min(len(self._entries) - 1, first_visible + 16)

        start = max(0, min(first_visible, cur) - 6)
        end = min(len(self._entries) - 1, max(last_visible, cur) + 10)

        for idx in range(start, end + 1):
            entry = self._entries[idx]
            if entry.path in self._requested:
                continue
            self._requested.add(entry.path)
            worker = ThumbnailWorker(entry.path, entry.mtime, self._thumb_cache)
            worker.signals.ready.connect(self._on_thumbnail_ready)
            self._pool.start(worker)

    def _on_thumbnail_ready(self, path: Path, qimg: QImage) -> None:
        row = self._path_to_row.get(path)
        if row is None or row >= self.count():
            return
        item = self.item(row)
        if item is not None:
            item.setIcon(QIcon(QPixmap.fromImage(qimg)))
