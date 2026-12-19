"""Save As, Export, format conversion, and batch processing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image
from PySide6.QtGui import QImage

from prismview.core.registry import decode_image
from prismview.core.transforms import qimage_to_pil, resize_qimage

EXPORT_FORMATS: dict[str, str] = {
    "PNG (.png)": ".png",
    "JPEG (.jpg)": ".jpg",
    "WebP (.webp)": ".webp",
    "TIFF (.tiff)": ".tiff",
    "BMP (.bmp)": ".bmp",
    "AVIF (.avif)": ".avif",
    "HEIC (.heic)": ".heic",
    "JPEG XL (.jxl)": ".jxl",
    "TGA (.tga)": ".tga",
    "ICO (.ico)": ".ico",
    "PPM (.ppm)": ".ppm",
}


def save_qimage(qimg: QImage, dest_path: Path, *, quality: int = 92) -> None:
    """Save a QImage to disk in the format implied by dest_path's extension."""
    pil_img = qimage_to_pil(qimg)
    ext = dest_path.suffix.lower()
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    # Formats that do not support alpha channel
    if ext in (".jpg", ".jpeg", ".jpe", ".bmp", ".ppm", ".pbm", ".pgm") and pil_img.mode == "RGBA":
        bg = Image.new("RGB", pil_img.size, (255, 255, 255))
        bg.paste(pil_img, mask=pil_img.split()[3])
        pil_img = bg

    save_kwargs: dict = {}
    if ext in (".jpg", ".jpeg", ".jpe", ".webp", ".avif", ".heic", ".jxl"):
        save_kwargs["quality"] = max(1, min(100, quality))

    pil_img.save(dest_path, **save_kwargs)


@dataclass
class BatchResult:
    succeeded: int = 0
    failed: list[tuple[Path, str]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.failed is None:
            self.failed = []


def run_batch_convert(
    files: list[Path],
    output_dir: Path,
    target_ext: str,
    *,
    quality: int = 92,
    resize_width: int | None = None,
    resize_height: int | None = None,
    keep_aspect: bool = True,
    on_progress: Callable[[int, int, Path], None] | None = None,
) -> BatchResult:
    """Convert and optionally resize a batch of image files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ext = target_ext if target_ext.startswith(".") else f".{target_ext}"
    result = BatchResult()
    total = len(files)

    for idx, src in enumerate(files, start=1):
        if on_progress:
            on_progress(idx, total, src)
        try:
            decoded = decode_image(src)
            img = decoded.primary_image
            if resize_width or resize_height:
                tw = resize_width or img.width()
                th = resize_height or img.height()
                img = resize_qimage(img, tw, th, keep_aspect=keep_aspect)
            out_path = output_dir / f"{src.stem}{ext}"
            save_qimage(img, out_path, quality=quality)
            result.succeeded += 1
        except Exception as exc:
            result.failed.append((src, str(exc)))
    return result
