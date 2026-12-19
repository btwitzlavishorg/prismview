"""Core data models for PrismView decoding, metadata, and error reporting."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from PySide6.QtGui import QImage


class FormatSupportTier(str, Enum):
    """Explicit support classification for image formats."""

    FULL = "full"
    PARTIAL = "partial"
    OPTIONAL = "optional"


@dataclass(frozen=True)
class FormatSpec:
    """Descriptor for a supported image format."""

    name: str
    extensions: tuple[str, ...]
    mime_types: tuple[str, ...]
    tier: FormatSupportTier
    backend: str
    notes: str = ""


@dataclass
class ImageFrame:
    """Single decoded frame stored as a thread-safe QImage."""

    image: QImage
    duration_ms: int = 100

    @property
    def width(self) -> int:
        return self.image.width()

    @property
    def height(self) -> int:
        return self.image.height()


@dataclass
class ImageMetadata:
    """Comprehensive image properties and EXIF/color metadata."""

    file_path: Path
    file_size: int
    format_name: str
    mime_type: str
    width: int
    height: int
    bit_depth: int = 8
    color_space: str = "sRGB"
    icc_profile_name: str | None = None
    has_alpha: bool = False
    is_animated: bool = False
    frame_count: int = 1
    decoder_backend: str = ""
    support_tier: FormatSupportTier = FormatSupportTier.FULL
    exif: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    dpi: tuple[float, float] | None = None
    decode_time_ms: float = 0.0


@dataclass
class DecodedImage:
    """Decoded image container holding one or more frames and metadata."""

    frames: list[ImageFrame]
    metadata: ImageMetadata

    @property
    def primary_image(self) -> QImage:
        return self.frames[0].image

    @property
    def is_animated(self) -> bool:
        return len(self.frames) > 1


class DecodeError(Exception):
    """Raised when an image cannot be decoded cleanly."""

    def __init__(
        self,
        user_message: str,
        technical_detail: str = "",
        *,
        is_unsupported: bool = False,
        missing_dependency: str | None = None,
    ) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.technical_detail = technical_detail
        self.is_unsupported = is_unsupported
        self.missing_dependency = missing_dependency
