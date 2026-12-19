"""Qt QImageReader fallback decoder."""

from __future__ import annotations

import mimetypes
from pathlib import Path

from PySide6.QtGui import QImageReader

from prismview.core.models import (
    DecodedImage,
    DecodeError,
    FormatSupportTier,
    ImageFrame,
    ImageMetadata,
)


def decode_qt(file_path: Path) -> DecodedImage:
    """Fallback decoder using Qt6's QImageReader."""
    reader = QImageReader(str(file_path))
    reader.setAutoTransform(True)
    if not reader.canRead():
        raise DecodeError(
            f"Unsupported or unreadable image format: {file_path.name}",
            reader.errorString(),
            is_unsupported=True,
        )
    img = reader.read()
    if img.isNull():
        raise DecodeError(
            f"Failed to decode {file_path.name}: {reader.errorString()}",
            reader.errorString(),
        )
    fmt = bytes(reader.format()).decode("ascii", errors="replace").upper() or "IMAGE"
    mime, _ = mimetypes.guess_type(str(file_path))
    meta = ImageMetadata(
        file_path=file_path,
        file_size=file_path.stat().st_size,
        format_name=fmt,
        mime_type=mime or "application/octet-stream",
        width=img.width(),
        height=img.height(),
        bit_depth=8,
        color_space="sRGB",
        has_alpha=img.hasAlphaChannel(),
        decoder_backend="Qt6 QImageReader",
        support_tier=FormatSupportTier.PARTIAL,
    )
    return DecodedImage(frames=[ImageFrame(image=img)], metadata=meta)
