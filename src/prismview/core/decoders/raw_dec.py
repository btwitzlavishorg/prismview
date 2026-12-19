"""Camera RAW decoder via rawpy (LibRaw) with fast embedded-preview support."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image

from prismview.core.color import convert_pil_to_srgb
from prismview.core.decoders.common import ndarray_to_qimage, pil_to_qimage
from prismview.core.metadata import apply_exif_orientation, extract_exif_dict
from prismview.core.models import (
    DecodedImage,
    DecodeError,
    FormatSupportTier,
    ImageFrame,
    ImageMetadata,
)

RAW_EXTENSIONS = {
    ".cr2",
    ".cr3",
    ".nef",
    ".nrw",
    ".arw",
    ".srf",
    ".sr2",
    ".dng",
    ".raf",
    ".orf",
    ".rw2",
    ".rwl",
    ".pef",
    ".srw",
    ".mos",
    ".mrw",
    ".erf",
    ".3fr",
    ".kdc",
    ".dcr",
    ".x3f",
    ".iiq",
    ".rwz",
}

RAWPY_AVAILABLE = False
RAWPY_IMPORT_ERROR: str | None = None
try:
    import rawpy

    RAWPY_AVAILABLE = True
except Exception as exc:  # pragma: no cover - optional dependency
    rawpy = None  # type: ignore[assignment]
    RAWPY_IMPORT_ERROR = str(exc)

THUMB_DECODE_MAX = 512


def _embedded_preview(file_path: Path) -> Image.Image | None:
    """Extract LibRaw's embedded JPEG/bitmap preview without unpacking sensor data."""
    if rawpy is None:
        return None
    try:
        with rawpy.imread(str(file_path)) as raw:
            thumb = raw.extract_thumb()
        if thumb.format == rawpy.ThumbFormat.JPEG:
            with Image.open(io.BytesIO(thumb.data)) as tim:
                tim.load()
                return tim.convert("RGB")
        if thumb.format == rawpy.ThumbFormat.BITMAP:
            qimg, _ = ndarray_to_qimage(thumb.data)
            qimg = qimg.convertToFormat(qimg.Format.Format_RGB888 if qimg.hasAlphaChannel() else qimg.Format.Format_RGB888)
            # Convert via PIL to reuse the shared pipeline
            from prismview.core.transforms import qimage_to_pil

            return qimage_to_pil(qimg).convert("RGB")
    except Exception:
        return None
    return None


def _downscale_pil(img: Image.Image, max_dim: int = THUMB_DECODE_MAX) -> Image.Image:
    w, h = img.size
    if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    return img


def _finish_from_pil(
    file_path: Path,
    pil_img: Image.Image,
    *,
    backend: str,
    support_tier: FormatSupportTier,
    warnings: list[str],
    thumbnail_hint: bool,
) -> DecodedImage:
    pil_img, icc_name, icc_warn = convert_pil_to_srgb(pil_img)
    warnings.extend(icc_warn)
    if thumbnail_hint:
        pil_img = _downscale_pil(pil_img)
    qimg, has_alpha = pil_to_qimage(pil_img)
    ext = file_path.suffix.lstrip(".").upper() or "RAW"
    exif = {} if thumbnail_hint else extract_exif_dict(file_path)
    meta = ImageMetadata(
        file_path=file_path,
        file_size=file_path.stat().st_size,
        format_name=f"RAW ({ext})",
        mime_type=f"image/x-{ext.lower()}",
        width=qimg.width(),
        height=qimg.height(),
        bit_depth=8 if thumbnail_hint else 16,
        color_space="sRGB (rendered from RAW)",
        icc_profile_name=icc_name,
        has_alpha=has_alpha,
        is_animated=False,
        frame_count=1,
        decoder_backend=backend,
        support_tier=support_tier,
        exif=exif,
        warnings=warnings,
    )
    return DecodedImage(frames=[ImageFrame(image=qimg)], metadata=meta)


def decode_raw(
    file_path: Path,
    *,
    half_size: bool = False,
    thumbnail_hint: bool = False,
) -> DecodedImage:
    """Decode camera RAW files via LibRaw.

    * Thumbnail hints and neighbor prefetches use the embedded preview when
      available (milliseconds instead of seconds) and half-size demosaicing.
    * Full decodes use LibRaw's sRGB post-processing. If the sensor data is
      corrupted but an embedded preview exists, the preview is shown with an
      explicit warning instead of silently presenting it as a full decode.
    """
    if not RAWPY_AVAILABLE:
        detail = (
            f"Missing optional dependency: rawpy ({RAWPY_IMPORT_ERROR})"
            if RAWPY_IMPORT_ERROR
            else "Missing optional dependency: rawpy"
        )
        raise DecodeError(
            f"Cannot decode {file_path.name}: rawpy (LibRaw) is not installed.",
            detail,
            is_unsupported=True,
            missing_dependency="rawpy",
        )

    if thumbnail_hint:
        preview = _embedded_preview(file_path)
        if preview is not None:
            return _finish_from_pil(
                file_path,
                preview,
                backend="LibRaw embedded preview",
                support_tier=FormatSupportTier.FULL,
                warnings=[],
                thumbnail_hint=True,
            )

    warnings: list[str] = []
    try:
        with rawpy.imread(str(file_path)) as raw:
            rgb = raw.postprocess(
                use_camera_wb=True,
                half_size=bool(half_size or thumbnail_hint),
                no_auto_bright=False,
                output_bps=8,
                output_color=rawpy.ColorSpace.sRGB,
            )
            qimg, has_alpha = ndarray_to_qimage(rgb)
            if thumbnail_hint:
                from prismview.core.transforms import qimage_to_pil

                pil_small = _downscale_pil(qimage_to_pil(qimg))
                qimg, has_alpha = pil_to_qimage(pil_small)
            exif = {} if thumbnail_hint else extract_exif_dict(file_path)
            ext = file_path.suffix.lstrip(".").upper() or "RAW"
            meta = ImageMetadata(
                file_path=file_path,
                file_size=file_path.stat().st_size,
                format_name=f"RAW ({ext})",
                mime_type=f"image/x-{ext.lower()}",
                width=qimg.width(),
                height=qimg.height(),
                bit_depth=8 if thumbnail_hint else 16,
                color_space="sRGB (rendered from RAW via LibRaw)",
                icc_profile_name=None,
                has_alpha=has_alpha,
                is_animated=False,
                frame_count=1,
                decoder_backend="rawpy (LibRaw)",
                support_tier=FormatSupportTier.FULL,
                exif=exif,
                warnings=warnings,
            )
            return DecodedImage(frames=[ImageFrame(image=qimg)], metadata=meta)
    except DecodeError:
        raise
    except Exception as exc:
        # Full sensor decode failed. Try LibRaw's embedded preview so the user
        # still sees something useful, but clearly flag that it is a preview.
        if not thumbnail_hint:
            preview = _embedded_preview(file_path)
            if preview is not None:
                warnings.append(
                    "RAW sensor data could not be decoded (file may be truncated/corrupted or the "
                    "camera model is unsupported by LibRaw); displaying the embedded JPEG preview "
                    "instead of a full RAW render."
                )
                return _finish_from_pil(
                    file_path,
                    preview,
                    backend="LibRaw embedded preview (sensor decode failed)",
                    support_tier=FormatSupportTier.PARTIAL,
                    warnings=warnings,
                    thumbnail_hint=False,
                )
        raise DecodeError(
            f"Failed to decode RAW file {file_path.name}: unsupported camera model or corrupted data.",
            f"{type(exc).__name__}: {exc}",
        ) from exc
