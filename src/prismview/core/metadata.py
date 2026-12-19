"""EXIF, DPI, and image metadata extraction utilities."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import exifread
from PIL import ExifTags, Image, ImageOps

# ExifRead logs noisy warnings for formats it does not understand (PNG/WebP/etc.)
# through the standard logging module. PrismView reports decode problems through
# its own DecodeError/metadata warnings, so keep the library logger quiet.
logging.getLogger("exifread").setLevel(logging.CRITICAL)


_ORIENTATION_TRANSPOSE = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


def apply_orientation_value(pil_img: Image.Image, orientation: int | None) -> Image.Image:
    """Apply an explicit EXIF orientation value (1-8) to pixel data."""
    method = _ORIENTATION_TRANSPOSE.get(int(orientation or 1))
    if method is None:
        return pil_img
    return pil_img.transpose(method)


def apply_exif_orientation(pil_img: Image.Image) -> Image.Image:
    """Apply EXIF orientation tag (1-8) to pixel data and clear orientation tag."""
    try:
        orientation = pil_img.getexif().get(274)
        if orientation in (None, 1):
            return pil_img
        return ImageOps.exif_transpose(pil_img)
    except Exception:
        return pil_img


def _format_exif_value(val: Any) -> str:
    if isinstance(val, bytes):
        try:
            decoded = val.decode("utf-8", errors="replace").strip("\x00").strip()
            return decoded[:160] if decoded else ""
        except Exception:
            return f"<{len(val)} bytes>"
    text = str(val).strip()
    if len(text) > 160:
        return text[:157] + "..."
    return text


def _extract_dpi(pil_img: Image.Image) -> tuple[float, float] | None:
    """Return (x_dpi, y_dpi) from JPEG JFIF density / PNG pHYs / TIFF resolution."""
    try:
        dpi = pil_img.info.get("dpi")
    except Exception:
        dpi = None
    if isinstance(dpi, (tuple, list)) and len(dpi) == 2:
        try:
            x, y = float(dpi[0]), float(dpi[1])
            if x > 0 and y > 0 and x < 100000 and y < 100000:
                return (x, y)
        except (TypeError, ValueError):
            pass
    return None


def extract_exif_dict(file_path: Path, pil_img: Image.Image | None = None) -> dict[str, str]:
    """Extract readable EXIF tags from a file or PIL image.

    ExifRead is used for camera/TIFF/JPEG/RAW files (it understands MakerNotes),
    while Pillow's EXIF reader supplements formats such as PNG/WebP/HEIF/JXL.
    """
    result: dict[str, str] = {}

    # 1. Pillow EXIF (fast, works for most containers).
    if pil_img is not None:
        try:
            exif = pil_img.getexif()
            if exif:
                for tag_id, val in exif.items():
                    tag_name = ExifTags.TAGS.get(tag_id, f"Tag_{tag_id}")
                    formatted = _format_exif_value(val)
                    if formatted:
                        result[str(tag_name)] = formatted
                if hasattr(exif, "get_ifd"):
                    try:
                        exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
                    except Exception:
                        exif_ifd = {}
                    for tag_id, val in exif_ifd.items():
                        tag_name = ExifTags.TAGS.get(tag_id, f"Exif_{tag_id}")
                        if tag_name not in result:
                            formatted = _format_exif_value(val)
                            if formatted:
                                result[str(tag_name)] = formatted
        except Exception:
            pass

    # 2. ExifRead on the file stream for richer tags and RAW support.
    #    Only run it for formats that can actually contain TIFF-structured EXIF.
    ext = file_path.suffix.lower()
    if ext in {
        ".jpg", ".jpeg", ".jpe", ".jfif", ".tif", ".tiff", ".heic", ".heif",
        ".hif", ".avif", ".jxl", ".cr2", ".cr3", ".nef", ".nrw", ".arw",
        ".srf", ".sr2", ".dng", ".raf", ".orf", ".rw2", ".rwl", ".pef",
        ".srw", ".mrw", ".erf", ".3fr", ".kdc", ".dcr",
    }:
        try:
            with file_path.open("rb") as fh:
                tags = exifread.process_file(fh, details=False)
            for key, val in tags.items():
                if key in ("JPEGThumbnail", "TIFFThumbnail"):
                    continue
                clean_key = key.replace("EXIF ", "").replace("Image ", "")
                if clean_key in result:
                    continue
                formatted = _format_exif_value(val)
                if formatted:
                    result[clean_key] = formatted
        except Exception:
            pass

    return result


def extract_dpi(file_path: Path, pil_img: Image.Image | None = None) -> tuple[float, float] | None:
    """Best-effort DPI resolution extraction without fully decoding pixels."""
    if pil_img is not None:
        dpi = _extract_dpi(pil_img)
        if dpi:
            return dpi
    try:
        with Image.open(file_path) as probe:
            return _extract_dpi(probe)
    except Exception:
        return None


def format_dpi(dpi: tuple[float, float] | None) -> str:
    if not dpi:
        return "Not specified"
    x, y = dpi
    if abs(x - y) < 0.5:
        return f"{x:.0f} DPI"
    return f"{x:.0f} × {y:.0f} DPI"
