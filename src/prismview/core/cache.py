"""Thread-safe byte-bounded LRU image cache and XDG disk thumbnail cache."""

from __future__ import annotations

import hashlib
import os
import threading
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from prismview.core.models import DecodedImage


class DecodedImageCache:
    """Thread-safe byte-bounded LRU cache for full decoded images."""

    def __init__(self, max_bytes: int = 512 * 1024 * 1024) -> None:
        self._max_bytes = max_bytes
        self._current_bytes = 0
        self._lock = threading.Lock()
        self._entries: OrderedDict[tuple[str, float], DecodedImage] = OrderedDict()

    @staticmethod
    def _estimate_bytes(decoded: DecodedImage) -> int:
        return sum(f.image.sizeInBytes() for f in decoded.frames)

    def get(self, path: Path, mtime: float) -> DecodedImage | None:
        key = (str(path), mtime)
        with self._lock:
            item = self._entries.get(key)
            if item is not None:
                self._entries.move_to_end(key)
            return item

    def put(self, path: Path, mtime: float, decoded: DecodedImage) -> None:
        size = self._estimate_bytes(decoded)
        if size > self._max_bytes:
            return
        key = (str(path), mtime)
        with self._lock:
            old = self._entries.pop(key, None)
            if old is not None:
                self._current_bytes -= self._estimate_bytes(old)
            self._entries[key] = decoded
            self._current_bytes += size
            while self._current_bytes > self._max_bytes and self._entries:
                _, evicted = self._entries.popitem(last=False)
                self._current_bytes -= self._estimate_bytes(evicted)

    def invalidate(self, path: Path) -> None:
        prefix = str(path)
        with self._lock:
            keys = [k for k in self._entries if k[0] == prefix]
            for k in keys:
                evicted = self._entries.pop(k)
                self._current_bytes -= self._estimate_bytes(evicted)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._current_bytes = 0


class ThumbnailCache:
    """In-memory + XDG disk cache for fast directory filmstrip thumbnails."""

    def __init__(self, thumb_size: int = 160, max_mem_items: int = 1500) -> None:
        self.thumb_size = thumb_size
        self._max_mem_items = max_mem_items
        self._lock = threading.Lock()
        self._mem: OrderedDict[tuple[str, float], QImage] = OrderedDict()

        xdg_cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        self._disk_dir = xdg_cache / "prismview" / "thumbnails"
        try:
            self._disk_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            self._disk_dir = Path("/tmp/prismview-thumbnails")
            self._disk_dir.mkdir(parents=True, exist_ok=True)

    def _disk_path(self, path: Path, mtime: float) -> Path:
        digest = hashlib.sha256(f"{path.resolve()}::{mtime:.6f}::{self.thumb_size}".encode()).hexdigest()
        return self._disk_dir / f"{digest}.png"

    def get(self, path: Path, mtime: float) -> QImage | None:
        key = (str(path), mtime)
        with self._lock:
            img = self._mem.get(key)
            if img is not None:
                self._mem.move_to_end(key)
                return img

        disk = self._disk_path(path, mtime)
        if disk.exists():
            img = QImage(str(disk))
            if not img.isNull():
                with self._lock:
                    self._mem[key] = img
                    if len(self._mem) > self._max_mem_items:
                        self._mem.popitem(last=False)
                return img
        return None

    def put_from_image(self, path: Path, mtime: float, source: QImage) -> QImage:
        thumb = source.scaled(
            self.thumb_size,
            self.thumb_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        key = (str(path), mtime)
        with self._lock:
            self._mem[key] = thumb
            self._mem.move_to_end(key)
            if len(self._mem) > self._max_mem_items:
                self._mem.popitem(last=False)

        disk = self._disk_path(path, mtime)
        try:
            thumb.save(str(disk), "PNG")
        except Exception:
            pass
        return thumb
