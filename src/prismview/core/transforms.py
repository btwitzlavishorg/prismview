"""Image transformation and adjustment operations on QImage."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageEnhance
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QTransform

from prismview.core.decoders.common import pil_to_qimage


def qimage_to_pil(qimg: QImage) -> Image.Image:
    """Convert a QImage to a PIL Image (RGBA or RGB)."""
    has_alpha = qimg.hasAlphaChannel()
    fmt = QImage.Format.Format_RGBA8888 if has_alpha else QImage.Format.Format_RGB888
    conv = qimg.convertToFormat(fmt)
    w, h = conv.width(), conv.height()
    bpl = conv.bytesPerLine()
    ptr = conv.constBits()
    raw = bytes(ptr)
    if has_alpha:
        return Image.frombytes("RGBA", (w, h), raw, "raw", "RGBA", bpl, 1)
    return Image.frombytes("RGB", (w, h), raw, "raw", "RGB", bpl, 1)


def rotate_qimage(qimg: QImage, degrees: int) -> QImage:
    """Rotate QImage by clockwise degrees (e.g. 90, -90, 180)."""
    transform = QTransform().rotate(degrees)
    return qimg.transformed(transform, Qt.TransformationMode.SmoothTransformation)


def flip_qimage(qimg: QImage, *, horizontal: bool = False, vertical: bool = False) -> QImage:
    """Flip QImage horizontally and/or vertically."""
    if not horizontal and not vertical:
        return qimg.copy()
    if hasattr(qimg, "flipped"):
        orientation = Qt.Orientation(0)
        if horizontal:
            orientation |= Qt.Orientation.Horizontal
        if vertical:
            orientation |= Qt.Orientation.Vertical
        return qimg.flipped(orientation)
    return qimg.mirrored(horizontal, vertical)


def crop_qimage(qimg: QImage, x: int, y: int, width: int, height: int) -> QImage:
    """Crop a rectangular region from QImage, clamped to image bounds."""
    x0 = max(0, min(x, qimg.width() - 1))
    y0 = max(0, min(y, qimg.height() - 1))
    w = max(1, min(width, qimg.width() - x0))
    h = max(1, min(height, qimg.height() - y0))
    return qimg.copy(x0, y0, w, h)


def resize_qimage(qimg: QImage, width: int, height: int, *, keep_aspect: bool = True) -> QImage:
    """Resize QImage smoothly to target dimensions."""
    w = max(1, width)
    h = max(1, height)
    mode = Qt.AspectRatioMode.KeepAspectRatio if keep_aspect else Qt.AspectRatioMode.IgnoreAspectRatio
    return qimg.scaled(w, h, mode, Qt.TransformationMode.SmoothTransformation)


def adjust_bcs_qimage(
    qimg: QImage,
    *,
    brightness: float = 1.0,
    contrast: float = 1.0,
    saturation: float = 1.0,
) -> QImage:
    """Apply brightness, contrast, and saturation adjustments (1.0 = neutral)."""
    if abs(brightness - 1.0) < 1e-3 and abs(contrast - 1.0) < 1e-3 and abs(saturation - 1.0) < 1e-3:
        return qimg

    pil_img = qimage_to_pil(qimg)
    alpha = pil_img.getchannel("A") if pil_img.mode == "RGBA" else None
    work = pil_img.convert("RGB")
    if abs(brightness - 1.0) >= 1e-3:
        work = ImageEnhance.Brightness(work).enhance(max(0.0, brightness))
    if abs(contrast - 1.0) >= 1e-3:
        work = ImageEnhance.Contrast(work).enhance(max(0.0, contrast))
    if abs(saturation - 1.0) >= 1e-3:
        work = ImageEnhance.Color(work).enhance(max(0.0, saturation))
    if alpha is not None:
        work = work.convert("RGBA")
        work.putalpha(alpha)
    out, _ = pil_to_qimage(work)
    return out
