"""Shared conversion helpers for turning decoded pixel buffers into QImage."""

from __future__ import annotations

import numpy as np
from PIL import Image
from PySide6.QtGui import QImage


def pil_has_alpha(img: Image.Image) -> bool:
    """Return True if the PIL image has an alpha channel or transparency."""
    if "A" in img.getbands():
        return True
    if "transparency" in img.info:
        return True
    return False


def high_bit_grayscale_to_uint8(img: Image.Image) -> np.ndarray:
    """Map 16/32-bit integer or float grayscale mode to a display-ready uint8 array.

    Pillow's generic ``convert("RGB")`` clamps values above 255, which turns a
    16-bit gradient into a mostly white image. Scale high-bit-depth samples
    down to 8 bits instead (high byte for uint16).
    """
    arr = np.asarray(img)
    if arr.dtype == np.uint16:
        return (arr >> 8).astype(np.uint8)
    if arr.dtype.kind in ("u", "i"):
        ai = arr.astype(np.int64, copy=False)
        vmax = int(ai.max()) if ai.size else 0
        if vmax <= 255:
            return np.clip(ai, 0, 255).astype(np.uint8)
        if vmax <= 65535:
            return (np.clip(ai, 0, 65535) >> 8).astype(np.uint8)
        # 32-bit integer grayscale: scale relative to the peak value.
        return np.clip(ai * (255.0 / float(vmax)), 0, 255).astype(np.uint8)
    if arr.dtype.kind == "f":
        af = np.nan_to_num(arr.astype(np.float32, copy=False), nan=0.0, posinf=1.0, neginf=0.0)
        vmax = float(af.max()) if af.size else 0.0
        if vmax <= 1.0:
            return np.clip(af * 255.0 + 0.5, 0, 255).astype(np.uint8)
        return np.clip(af, 0, 255).astype(np.uint8)
    return np.clip(arr, 0, 255).astype(np.uint8)


def pil_to_qimage(img: Image.Image) -> tuple[QImage, bool]:
    """Convert a PIL Image to an owned QImage, returning (qimage, has_alpha)."""
    if img.mode in ("I;16", "I;16L", "I;16B", "I;16N", "I", "F"):
        gray = high_bit_grayscale_to_uint8(img)
        rgb = np.repeat(gray[..., None], 3, axis=2)
        h, w = rgb.shape[:2]
        qimg = QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888).copy()
        return qimg, False

    has_alpha = pil_has_alpha(img)
    if has_alpha:
        if img.mode != "RGBA":
            img = img.convert("RGBA")
        w, h = img.size
        buf = img.tobytes("raw", "RGBA")
        qimg = QImage(buf, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
        return qimg, True

    if img.mode != "RGB":
        img = img.convert("RGB")
    w, h = img.size
    buf = img.tobytes("raw", "RGB")
    qimg = QImage(buf, w, h, w * 3, QImage.Format.Format_RGB888).copy()
    return qimg, False


def ndarray_to_qimage(arr: np.ndarray) -> tuple[QImage, bool]:
    """Convert a 2D/3D numpy array (uint8, uint16, or float HDR) to QImage."""
    if arr.ndim == 2:
        arr = np.stack([arr, arr, arr], axis=-1)

    if arr.dtype in (np.float16, np.float32, np.float64):
        # Reinhard tone mapping + sRGB gamma for linear HDR/EXR data
        rgb = arr[..., :3].astype(np.float32)
        rgb = np.nan_to_num(rgb, nan=0.0, posinf=65504.0, neginf=0.0)
        rgb = np.maximum(rgb, 0.0)
        mapped = rgb / (1.0 + rgb)
        gamma = np.power(np.clip(mapped, 0.0, 1.0), 1.0 / 2.2)
        out_rgb = (gamma * 255.0 + 0.5).astype(np.uint8)
        if arr.shape[2] >= 4:
            alpha = np.clip(arr[..., 3], 0.0, 1.0)
            out_a = (alpha * 255.0 + 0.5).astype(np.uint8)[..., None]
            arr = np.concatenate([out_rgb, out_a], axis=-1)
        else:
            arr = out_rgb
    elif arr.dtype == np.uint16:
        arr = (arr >> 8).astype(np.uint8)
    elif arr.dtype != np.uint8:
        arr = np.clip(arr, 0, 255).astype(np.uint8)

    h, w, c = arr.shape
    arr = np.ascontiguousarray(arr)
    if c >= 4:
        rgba = np.ascontiguousarray(arr[..., :4])
        qimg = QImage(rgba.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
        return qimg, True
    if c == 3:
        qimg = QImage(arr.data, w, h, w * 3, QImage.Format.Format_RGB888).copy()
        return qimg, False
    raise ValueError(f"Unsupported channel count: {c}")
