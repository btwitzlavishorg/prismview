"""Pillow-based decoder for standard raster formats and animations."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageFile, ImageSequence

from prismview.core.color import convert_pil_to_srgb
from prismview.core.decoders.common import pil_to_qimage
from prismview.core.metadata import (
    apply_exif_orientation,
    extract_dpi,
    extract_exif_dict,
)
from prismview.core.models import (
    DecodedImage,
    DecodeError,
    FormatSupportTier,
    ImageFrame,
    ImageMetadata,
)

# Never silently display corrupted/truncated images as if they were valid.
ImageFile.LOAD_TRUNCATED_IMAGES = False

# Formats handled by Pillow. Includes all essential raster formats plus a set of
# additional formats that Pillow supports natively out of the box.
PILLOW_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".jpe",
    ".jfif",
    ".png",
    ".apng",
    ".webp",
    ".gif",
    ".bmp",
    ".dib",
    ".tif",
    ".tiff",
    ".ico",
    ".cur",
    ".icns",
    ".tga",
    ".icb",
    ".vda",
    ".vst",
    ".dds",
    ".pnm",
    ".pbm",
    ".pgm",
    ".ppm",
    ".jp2",
    ".j2k",
    ".j2c",
    ".jpc",
    ".jpf",
    ".jpx",
    ".xbm",
    ".xpm",
    ".qoi",
    ".pcx",
    ".sgi",
    ".rgb",
    ".rgba",
    ".bw",
    ".mpo",
}

_PILLOW_MIME = {
    "JPEG": "image/jpeg",
    "MPO": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "GIF": "image/gif",
    "BMP": "image/bmp",
    "DIB": "image/bmp",
    "TIFF": "image/tiff",
    "ICO": "image/x-icon",
    "CUR": "image/x-icon",
    "ICNS": "image/x-icns",
    "TGA": "image/x-tga",
    "DDS": "image/vnd-ms.dds",
    "JPEG2000": "image/jp2",
    "PPM": "image/x-portable-pixmap",
    "XBM": "image/x-xbitmap",
    "XPM": "image/x-xpixmap",
    "QOI": "image/qoi",
    "PCX": "image/x-pcx",
    "SGI": "image/x-sgi",
    "PSD": "image/vnd.adobe.photoshop",
    "EPS": "application/postscript",
}

# Max dimension kept for filmstrip thumbnail hints (large enough for HiDPI 2x).
THUMB_DECODE_MAX = 512


def _pillow_bit_depth(mode: str) -> int:
    if mode in ("I;16", "I;16L", "I;16B", "I;16N"):
        return 16
    if mode == "F":
        return 32
    if mode == "I":
        return 32
    if mode == "1":
        return 1
    return 8


def _pillow_color_space(mode: str, icc_name: str | None) -> str:
    base = (
        "Grayscale"
        if mode in ("L", "LA", "1", "I;16", "I;16L", "I;16B", "I;16N")
        else ("CMYK" if mode == "CMYK" else "sRGB")
    )
    if icc_name:
        return f"sRGB (ICC-managed from {icc_name})"
    return base


def _frame_to_qimage(pil_frame: Image.Image):
    converted, icc_name, warn = convert_pil_to_srgb(pil_frame)
    qimg, has_alpha = pil_to_qimage(converted)
    return qimg, has_alpha, icc_name, warn


def decode_pillow(
    file_path: Path,
    *,
    max_frames: int = 500,
    thumbnail_hint: bool = False,
) -> DecodedImage:
    """Decode an image using Pillow, preserving animation, EXIF orientation, and ICC.

    When ``thumbnail_hint`` is True the decoder optimises for small preview
    output: JPEGs use DCT draft scaling, only the first animation frame is
    decoded, EXIF parsing is skipped, and the result is reduced to at most
    ``THUMB_DECODE_MAX`` pixels in either dimension.
    """
    try:
        with Image.open(file_path) as img:
            fmt_name = (img.format or file_path.suffix.lstrip(".") or "UNKNOWN").upper()

            if thumbnail_hint and fmt_name == "JPEG":
                try:
                    img.draft("RGB", (THUMB_DECODE_MAX, THUMB_DECODE_MAX))
                except Exception:
                    pass

            img.load()

            n_frames = int(getattr(img, "n_frames", 1) or 1)
            is_animated = bool(getattr(img, "is_animated", False) and n_frames > 1)
            orig_mode = img.mode
            exif_dict = {} if thumbnail_hint else extract_exif_dict(file_path, img)
            dpi = None if thumbnail_hint else extract_dpi(file_path, img)

            frames: list[ImageFrame] = []
            warnings: list[str] = []
            icc_name: str | None = None
            has_alpha = False

            if is_animated and not thumbnail_hint:
                for idx, frame in enumerate(ImageSequence.Iterator(img)):
                    if idx >= max_frames:
                        warnings.append(f"Animation truncated at {max_frames} frames.")
                        break
                    f_copy = frame.copy()
                    try:
                        duration = int(f_copy.info.get("duration", 100) or 100)
                    except (TypeError, ValueError):
                        duration = 100
                    if duration <= 0:
                        duration = 100
                    qimg, f_alpha, f_icc, f_warn = _frame_to_qimage(f_copy)
                    if f_icc and not icc_name:
                        icc_name = f_icc
                    warnings.extend(w for w in f_warn if w not in warnings)
                    has_alpha = has_alpha or f_alpha
                    frames.append(ImageFrame(image=qimg, duration_ms=duration))
            else:
                work = img.copy()
                work = apply_exif_orientation(work)
                if thumbnail_hint:
                    w, h = work.size
                    if max(w, h) > THUMB_DECODE_MAX:
                        scale = THUMB_DECODE_MAX / float(max(w, h))
                        work.thumbnail(
                            (max(1, int(w * scale)), max(1, int(h * scale))),
                            Image.Resampling.LANCZOS,
                        )
                qimg, has_alpha, icc_name, c_warn = _frame_to_qimage(work)
                warnings.extend(c_warn)
                frames.append(ImageFrame(image=qimg, duration_ms=100))

            if not frames:
                raise DecodeError("Image contains no decodable frames.", str(file_path))

            if is_animated and not thumbnail_hint:
                is_animated_out = len(frames) > 1
            else:
                is_animated_out = False

            mime = _PILLOW_MIME.get(fmt_name) or "application/octet-stream"
            if fmt_name == "PNG" and is_animated_out:
                # Animated PNG is stored as PNG with acTL chunk.
                mime = "image/apng"

            meta = ImageMetadata(
                file_path=file_path,
                file_size=file_path.stat().st_size,
                format_name=fmt_name,
                mime_type=mime,
                width=frames[0].width,
                height=frames[0].height,
                bit_depth=_pillow_bit_depth(orig_mode),
                color_space=_pillow_color_space(orig_mode, icc_name),
                icc_profile_name=icc_name,
                has_alpha=has_alpha,
                is_animated=is_animated_out,
                frame_count=len(frames),
                decoder_backend="Pillow",
                support_tier=FormatSupportTier.FULL,
                exif=exif_dict,
                warnings=warnings,
                dpi=dpi,
            )
            return DecodedImage(frames=frames, metadata=meta)
    except DecodeError:
        raise
    except Image.DecompressionBombError as exc:
        raise DecodeError(
            f"Refusing to decode {file_path.name}: image dimensions exceed safety limits.",
            str(exc),
        ) from exc
    except Exception as exc:
        raise DecodeError(
            f"Failed to decode {file_path.name}: file may be corrupted or invalid.",
            f"{type(exc).__name__}: {exc}",
        ) from exc
