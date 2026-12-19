"""SVG / SVGZ vector image decoder via QtSvg."""

from __future__ import annotations

import gzip
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from prismview.core.models import (
    DecodedImage,
    DecodeError,
    FormatSupportTier,
    ImageFrame,
    ImageMetadata,
)

SVG_EXTENSIONS = {".svg", ".svgz"}


def decode_svg(file_path: Path, *, target_max_dim: int = 2048) -> DecodedImage:
    """Rasterize SVG or SVGZ vector graphics at crisp display resolution."""
    try:
        raw = file_path.read_bytes()
        if file_path.suffix.lower() == ".svgz" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)

        renderer = QSvgRenderer(QByteArray(raw))
        if not renderer.isValid():
            raise DecodeError(
                f"Failed to parse SVG {file_path.name}: invalid XML or SVG markup.",
                "QSvgRenderer.isValid() returned False",
            )

        default_size = renderer.defaultSize()
        if default_size.isEmpty() or default_size.width() <= 0 or default_size.height() <= 0:
            default_size = QSize(1024, 1024)

        w, h = default_size.width(), default_size.height()
        # Rasterize at the requested target (thumbnail vs. full view), while
        # upscaling small vectors to a crisp working resolution.
        max_dim = max(w, h)
        target = max(1, int(target_max_dim))
        upscale_floor = min(1024, target)
        if max_dim < upscale_floor:
            scale = upscale_floor / float(max_dim)
        elif max_dim > target:
            scale = target / float(max_dim)
        else:
            scale = 1.0
        if scale != 1.0:
            w = max(1, int(round(w * scale)))
            h = max(1, int(round(h * scale)))

        img = QImage(w, h, QImage.Format.Format_RGBA8888)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        renderer.render(painter)
        painter.end()

        meta = ImageMetadata(
            file_path=file_path,
            file_size=file_path.stat().st_size,
            format_name="SVG",
            mime_type="image/svg+xml",
            width=w,
            height=h,
            bit_depth=8,
            color_space="sRGB (Vector)",
            has_alpha=True,
            is_animated=False,
            frame_count=1,
            decoder_backend="QtSvg (QSvgRenderer)",
            support_tier=FormatSupportTier.FULL,
            exif={"SVG ViewBox": f"{default_size.width()}x{default_size.height()}"},
        )
        return DecodedImage(frames=[ImageFrame(image=img)], metadata=meta)
    except DecodeError:
        raise
    except Exception as exc:
        raise DecodeError(
            f"Failed to decode SVG {file_path.name}.",
            str(exc),
        ) from exc
