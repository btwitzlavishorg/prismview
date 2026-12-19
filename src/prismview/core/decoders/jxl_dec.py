"""JPEG XL (JXL) decoder via pillow-jxl-plugin (libjxl)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageSequence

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

JXL_EXTENSIONS = {".jxl"}

JXL_IMPORT_ERROR: str | None = None
try:
    import pillow_jxl  # noqa: F401  (import registers the Pillow plugin)

    JXL_AVAILABLE = True
except Exception as exc:  # pragma: no cover - depends on optional install
    JXL_AVAILABLE = False
    JXL_IMPORT_ERROR = str(exc)

THUMB_DECODE_MAX = 512


def decode_jxl(
    file_path: Path,
    *,
    max_frames: int = 300,
    thumbnail_hint: bool = False,
) -> DecodedImage:
    """Decode JPEG XL (.jxl) images via libjxl."""
    if not JXL_AVAILABLE:
        detail = (
            f"Missing optional dependency: pillow-jxl-plugin ({JXL_IMPORT_ERROR})"
            if JXL_IMPORT_ERROR
            else "Missing optional dependency: pillow-jxl-plugin"
        )
        raise DecodeError(
            f"Cannot decode {file_path.name}: pillow-jxl-plugin is not installed.",
            detail,
            is_unsupported=True,
            missing_dependency="pillow-jxl-plugin",
        )
    try:
        with Image.open(file_path) as img:
            if thumbnail_hint:
                try:
                    img.draft("RGB", (THUMB_DECODE_MAX, THUMB_DECODE_MAX))
                except Exception:
                    pass
            img.load()
            n_frames = int(getattr(img, "n_frames", 1) or 1)
            is_animated = bool(getattr(img, "is_animated", False) and n_frames > 1)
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
                    f_copy_frame = frame.copy()
                    try:
                        duration = int(f_copy_frame.info.get("duration", 100) or 100)
                    except (TypeError, ValueError):
                        duration = 100
                    if duration <= 0:
                        duration = 100
                    f_copy, f_icc, f_warn = convert_pil_to_srgb(f_copy_frame)
                    if f_icc and not icc_name:
                        icc_name = f_icc
                    warnings.extend(w for w in f_warn if w not in warnings)
                    qimg, f_alpha = pil_to_qimage(f_copy)
                    has_alpha = has_alpha or f_alpha
                    frames.append(ImageFrame(image=qimg, duration_ms=duration))
            else:
                work = apply_exif_orientation(img.copy())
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

            meta = ImageMetadata(
                file_path=file_path,
                file_size=file_path.stat().st_size,
                format_name="JXL",
                mime_type="image/jxl",
                width=frames[0].width,
                height=frames[0].height,
                bit_depth=8,
                color_space="sRGB",
                icc_profile_name=icc_name,
                has_alpha=has_alpha,
                is_animated=bool(len(frames) > 1),
                frame_count=len(frames),
                decoder_backend="pillow-jxl (libjxl)",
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
            f"Failed to decode {file_path.name}: invalid or corrupted JPEG XL data.",
            f"{type(exc).__name__}: {exc}",
        ) from exc
