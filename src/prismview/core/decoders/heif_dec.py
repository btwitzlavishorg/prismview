"""HEIC / HEIF / AVIF decoder via pillow-heif (libheif)."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageSequence

from prismview.core.color import convert_pil_to_srgb
from prismview.core.decoders.common import pil_to_qimage
from prismview.core.metadata import (
    apply_exif_orientation,
    apply_orientation_value,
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

HEIF_EXTENSIONS = {".heic", ".heif", ".hif", ".avif", ".avifs"}

HEIF_IMPORT_ERROR: str | None = None
try:
    import pillow_heif

    # In pillow-heif >= 1.0 a single opener registers both HEIF and AVIF.
    pillow_heif.register_heif_opener()
    HEIF_AVAILABLE = True
except Exception as exc:  # pragma: no cover - depends on optional install
    pillow_heif = None  # type: ignore[assignment]
    HEIF_AVAILABLE = False
    HEIF_IMPORT_ERROR = str(exc)

THUMB_DECODE_MAX = 512


def _orientation_from_heif_info(heif_image) -> int | None:
    try:
        raw = heif_image.info.get("exif")
    except Exception:
        raw = None
    if not raw:
        return None
    try:
        if raw.startswith(b"Exif\x00\x00"):
            raw = raw[6:]
        exif = Image.Exif()
        exif.load(raw)
        orient = exif.get(274)
        return int(orient) if orient else None
    except Exception:
        return None


def _load_heif_thumbnail(file_path: Path) -> Image.Image | None:
    """Return libheif's embedded thumbnail (if the file has one) without full decode."""
    if pillow_heif is None:
        return None
    try:
        heif_file = pillow_heif.open_heif(str(file_path), convert_hdr_to_8bit=True)
        try:
            primary = heif_file[0]
        except Exception:
            primary = heif_file
        thumbs = primary.info.get("thumbnails") or []
        if not thumbs:
            return None
        thumb = primary.get_thumbnail(0)
        pil_thumb = thumb.to_pillow()
        orient = _orientation_from_heif_info(primary)
        if orient and orient != 1:
            pil_thumb = apply_orientation_value(pil_thumb, orient)
        return pil_thumb
    except Exception:
        return None


def decode_heif(
    file_path: Path,
    *,
    max_frames: int = 300,
    thumbnail_hint: bool = False,
) -> DecodedImage:
    """Decode HEIC/HEIF/AVIF images via libheif with EXIF orientation awareness."""
    if not HEIF_AVAILABLE:
        detail = (
            f"Missing optional dependency: pillow-heif ({HEIF_IMPORT_ERROR})"
            if HEIF_IMPORT_ERROR
            else "Missing optional dependency: pillow-heif"
        )
        raise DecodeError(
            f"Cannot decode {file_path.name}: pillow-heif is not installed.",
            detail,
            is_unsupported=True,
            missing_dependency="pillow-heif",
        )

    try:
        # Fast path for filmstrip thumbnails: use the embedded HEIF thumbnail.
        if thumbnail_hint:
            pil_thumb = _load_heif_thumbnail(file_path)
            if pil_thumb is not None:
                pil_thumb, icc_name, warn = convert_pil_to_srgb(pil_thumb)
                w, h = pil_thumb.size
                if max(w, h) > THUMB_DECODE_MAX:
                    scale = THUMB_DECODE_MAX / float(max(w, h))
                    pil_thumb.thumbnail(
                        (max(1, int(w * scale)), max(1, int(h * scale))),
                        Image.Resampling.LANCZOS,
                    )
                qimg, has_alpha = pil_to_qimage(pil_thumb)
                meta = ImageMetadata(
                    file_path=file_path,
                    file_size=file_path.stat().st_size,
                    format_name="HEIF",
                    mime_type="image/heic",
                    width=qimg.width(),
                    height=qimg.height(),
                    bit_depth=8,
                    color_space="sRGB",
                    icc_profile_name=icc_name,
                    has_alpha=has_alpha,
                    decoder_backend="pillow-heif (libheif embedded thumbnail)",
                    support_tier=FormatSupportTier.FULL,
                    warnings=warn,
                )
                return DecodedImage(frames=[ImageFrame(image=qimg)], metadata=meta)

        with Image.open(file_path) as img:
            fmt_name = (img.format or file_path.suffix.lstrip(".") or "HEIF").upper()
            img.load()
            n_frames = int(getattr(img, "n_frames", 1) or 1)
            is_animated = bool(getattr(img, "is_animated", False) and n_frames > 1)
            exif_dict = {} if thumbnail_hint else extract_exif_dict(file_path, img)
            dpi = None if thumbnail_hint else extract_dpi(file_path, img)
            # pillow-heif clears EXIF Orientation and stores the original value here.
            base_orientation = img.info.get("original_orientation")
            warnings: list[str] = []
            frames: list[ImageFrame] = []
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
                    if base_orientation and base_orientation != 1:
                        f_copy = apply_orientation_value(f_copy, base_orientation)
                    f_copy, f_icc, f_warn = convert_pil_to_srgb(f_copy)
                    if f_icc and not icc_name:
                        icc_name = f_icc
                    warnings.extend(w for w in f_warn if w not in warnings)
                    qimg, f_alpha = pil_to_qimage(f_copy)
                    has_alpha = has_alpha or f_alpha
                    frames.append(ImageFrame(image=qimg, duration_ms=duration))
            else:
                work = img.copy()
                if base_orientation and base_orientation != 1:
                    work = apply_orientation_value(work, base_orientation)
                else:
                    work = apply_exif_orientation(work)
                if thumbnail_hint:
                    w, h = work.size
                    if max(w, h) > THUMB_DECODE_MAX:
                        scale = THUMB_DECODE_MAX / float(max(w, h))
                        work.thumbnail(
                            (max(1, int(w * scale)), max(1, int(h * scale))),
                            Image.Resampling.LANCZOS,
                        )
                converted, icc_name, c_warn = convert_pil_to_srgb(work)
                warnings.extend(c_warn)
                qimg, has_alpha = pil_to_qimage(converted)
                frames.append(ImageFrame(image=qimg, duration_ms=100))

            mime = "image/heic"
            fmt_out = fmt_name
            if fmt_name in ("AVIF", "AVIFS"):
                mime, fmt_out = "image/avif", "AVIF"
            elif fmt_name in ("HEIF", "HEIC"):
                mime, fmt_out = "image/heic" if fmt_name == "HEIC" else "image/heif", "HEIC" if fmt_name == "HEIC" else "HEIF"

            meta = ImageMetadata(
                file_path=file_path,
                file_size=file_path.stat().st_size,
                format_name=fmt_out,
                mime_type=mime,
                width=frames[0].width,
                height=frames[0].height,
                bit_depth=8,
                color_space="sRGB",
                icc_profile_name=icc_name,
                has_alpha=has_alpha,
                is_animated=bool(len(frames) > 1),
                frame_count=len(frames),
                decoder_backend="pillow-heif (libheif)",
                support_tier=FormatSupportTier.FULL,
                exif=exif_dict,
                warnings=warnings,
                dpi=dpi,
            )
            return DecodedImage(frames=frames, metadata=meta)
    except DecodeError:
        raise
    except Exception as exc:
        raise DecodeError(
            f"Failed to decode {file_path.name}: invalid or corrupted HEIF/AVIF data.",
            f"{type(exc).__name__}: {exc}",
        ) from exc
