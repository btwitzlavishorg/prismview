"""Asynchronous QThreadPool workers for image decoding and thumbnail generation."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal
from PySide6.QtGui import QImage

from prismview.core.cache import DecodedImageCache, ThumbnailCache
from prismview.core.models import DecodedImage, DecodeError
from prismview.core.registry import decode_image


class DecodeSignals(QObject):
    finished = Signal(int, Path, object)  # generation_id, path, DecodedImage
    failed = Signal(int, Path, object)    # generation_id, path, DecodeError


class DecodeWorker(QRunnable):
    """Background worker for decoding a full image or prefetching a neighbor."""

    def __init__(
        self,
        path: Path,
        mtime: float,
        generation_id: int,
        cache: DecodedImageCache,
        *,
        is_prefetch: bool = False,
    ) -> None:
        super().__init__()
        self.path = path
        self.mtime = mtime
        self.generation_id = generation_id
        self.cache = cache
        self.is_prefetch = is_prefetch
        self.signals = DecodeSignals()

    def run(self) -> None:
        cached = self.cache.get(self.path, self.mtime)
        if cached is not None:
            if not self.is_prefetch:
                self.signals.finished.emit(self.generation_id, self.path, cached)
            return

        try:
            decoded = decode_image(self.path, thumbnail_hint=False)
            self.cache.put(self.path, self.mtime, decoded)
            if not self.is_prefetch:
                self.signals.finished.emit(self.generation_id, self.path, decoded)
        except DecodeError as err:
            if not self.is_prefetch:
                self.signals.failed.emit(self.generation_id, self.path, err)
        except Exception as exc:
            if not self.is_prefetch:
                self.signals.failed.emit(
                    self.generation_id,
                    self.path,
                    DecodeError(f"Unexpected error decoding {self.path.name}", str(exc)),
                )


class ThumbnailSignals(QObject):
    ready = Signal(Path, QImage)


class ThumbnailWorker(QRunnable):
    """Background worker for generating and caching filmstrip thumbnails."""

    def __init__(self, path: Path, mtime: float, thumb_cache: ThumbnailCache) -> None:
        super().__init__()
        self.path = path
        self.mtime = mtime
        self.thumb_cache = thumb_cache
        self.signals = ThumbnailSignals()

    def run(self) -> None:
        cached = self.thumb_cache.get(self.path, self.mtime)
        if cached is not None:
            self.signals.ready.emit(self.path, cached)
            return
        try:
            decoded = decode_image(self.path, thumbnail_hint=True)
            thumb = self.thumb_cache.put_from_image(self.path, self.mtime, decoded.primary_image)
            self.signals.ready.emit(self.path, thumb)
        except Exception:
            pass
