"""Modular DecoderRegistry with magic-byte sniffing and format support tiers."""

from __future__ import annotations

import gzip
import time
from pathlib import Path

from prismview.core.decoders.hdr_dec import (
    HDR_EXTENSIONS,
    IMAGECODECS_AVAILABLE,
    IMAGEIO_AVAILABLE,
    OPENEXR_AVAILABLE,
    decode_hdr,
)
from prismview.core.decoders.heif_dec import HEIF_AVAILABLE, HEIF_EXTENSIONS, decode_heif
from prismview.core.decoders.jxl_dec import JXL_AVAILABLE, JXL_EXTENSIONS, decode_jxl
from prismview.core.decoders.pillow_dec import PILLOW_EXTENSIONS, decode_pillow
from prismview.core.decoders.psd_xcf_dec import (
    PSD_EXTENSIONS,
    PSD_TOOLS_AVAILABLE,
    XCF_EXTENSIONS,
    decode_psd,
    decode_xcf,
)
from prismview.core.decoders.qt_dec import decode_qt
from prismview.core.decoders.raw_dec import RAWPY_AVAILABLE, RAW_EXTENSIONS, decode_raw
from prismview.core.decoders.svg_dec import SVG_EXTENSIONS, decode_svg
from prismview.core.models import DecodedImage, DecodeError, FormatSpec, FormatSupportTier

SUPPORTED_FORMATS: tuple[FormatSpec, ...] = (
    FormatSpec("JPEG", (".jpg", ".jpeg", ".jpe", ".jfif"), ("image/jpeg",), FormatSupportTier.FULL, "Pillow (libjpeg-turbo)"),
    FormatSpec("PNG", (".png",), ("image/png",), FormatSupportTier.FULL, "Pillow"),
    FormatSpec("APNG", (".apng", ".png"), ("image/apng",), FormatSupportTier.FULL, "Pillow", "Animated PNG"),
    FormatSpec("WebP", (".webp",), ("image/webp",), FormatSupportTier.FULL, "Pillow", "Static & animated"),
    FormatSpec("GIF", (".gif",), ("image/gif",), FormatSupportTier.FULL, "Pillow", "Static & animated"),
    FormatSpec("BMP", (".bmp", ".dib"), ("image/bmp",), FormatSupportTier.FULL, "Pillow"),
    FormatSpec("TIFF", (".tif", ".tiff"), ("image/tiff",), FormatSupportTier.FULL, "Pillow (libtiff)"),
    FormatSpec("SVG", (".svg", ".svgz"), ("image/svg+xml",), FormatSupportTier.FULL, "QtSvg (QSvgRenderer)", "Vector, rasterized on load"),
    FormatSpec("ICO / CUR", (".ico", ".cur"), ("image/x-icon", "image/vnd.microsoft.icon"), FormatSupportTier.FULL, "Pillow"),
    FormatSpec("ICNS", (".icns",), ("image/x-icns",), FormatSupportTier.FULL, "Pillow"),
    FormatSpec(
        "AVIF",
        (".avif", ".avifs"),
        ("image/avif",),
        FormatSupportTier.FULL if HEIF_AVAILABLE else FormatSupportTier.OPTIONAL,
        "pillow-heif (libheif)",
    ),
    FormatSpec(
        "HEIC / HEIF",
        (".heic", ".heif", ".hif"),
        ("image/heic", "image/heif"),
        FormatSupportTier.FULL if HEIF_AVAILABLE else FormatSupportTier.OPTIONAL,
        "pillow-heif (libheif)",
    ),
    FormatSpec(
        "JPEG XL",
        (".jxl",),
        ("image/jxl",),
        FormatSupportTier.FULL if JXL_AVAILABLE else FormatSupportTier.OPTIONAL,
        "pillow-jxl-plugin (libjxl)",
        "Native codestream & container, animated",
    ),
    FormatSpec("TGA", (".tga", ".icb", ".vda", ".vst"), ("image/x-tga",), FormatSupportTier.FULL, "Pillow"),
    FormatSpec("DDS", (".dds",), ("image/vnd-ms.dds",), FormatSupportTier.FULL, "Pillow"),
    FormatSpec(
        "EXR",
        (".exr",),
        ("image/x-exr",),
        FormatSupportTier.FULL if (OPENEXR_AVAILABLE or IMAGEIO_AVAILABLE or IMAGECODECS_AVAILABLE) else FormatSupportTier.OPTIONAL,
        "OpenEXR (tone-mapped to sRGB)",
        "Half/float HDR, tone-mapped",
    ),
    FormatSpec(
        "HDR",
        (".hdr", ".rgbe", ".pic"),
        ("image/vnd.radiance",),
        FormatSupportTier.FULL,
        "Native Radiance RGBE (tone-mapped to sRGB)",
        "Radiance RGBE HDR, RLE & flat, tone-mapped",
    ),
    FormatSpec(
        "Camera RAW",
        tuple(sorted(RAW_EXTENSIONS)),
        (
            "image/x-dcraw",
            "image/x-adobe-dng",
            "image/x-canon-cr2",
            "image/x-canon-cr3",
            "image/x-nikon-nef",
            "image/x-sony-arw",
            "image/x-fuji-raf",
            "image/x-olympus-orf",
            "image/x-panasonic-rw2",
        ),
        FormatSupportTier.FULL if RAWPY_AVAILABLE else FormatSupportTier.OPTIONAL,
        "rawpy (LibRaw)",
        "Demosaiced to sRGB; embedded preview used for thumbnails",
    ),
    FormatSpec(
        "PSD",
        (".psd", ".psb"),
        ("image/vnd.adobe.photoshop",),
        FormatSupportTier.FULL if PSD_TOOLS_AVAILABLE else FormatSupportTier.PARTIAL,
        "psd-tools / Pillow",
        "Merged composite; layers flattened",
    ),
    FormatSpec("JPEG 2000", (".jp2", ".j2k", ".j2c", ".jpc", ".jpf", ".jpx"), ("image/jp2",), FormatSupportTier.FULL, "Pillow (OpenJPEG)"),
    FormatSpec("PNM / PBM / PGM / PPM", (".pnm", ".pbm", ".pgm", ".ppm"), ("image/x-portable-anymap",), FormatSupportTier.FULL, "Pillow"),
    FormatSpec("XCF", (".xcf",), ("image/x-xcf",), FormatSupportTier.PARTIAL, "Native XCF", "8-bit RGB/Gray/Indexed, layers composited (normal mode)"),
    FormatSpec("QOI", (".qoi",), ("image/qoi",), FormatSupportTier.FULL, "Pillow"),
    FormatSpec("PCX", (".pcx",), ("image/x-pcx",), FormatSupportTier.FULL, "Pillow"),
    FormatSpec("SGI", (".sgi", ".rgb", ".bw"), ("image/x-sgi",), FormatSupportTier.FULL, "Pillow"),
    FormatSpec("XBM / XPM", (".xbm", ".xpm"), ("image/x-xbitmap", "image/x-xpixmap"), FormatSupportTier.FULL, "Pillow"),
)

ALL_SUPPORTED_EXTENSIONS: frozenset[str] = frozenset().union(
    PILLOW_EXTENSIONS,
    HEIF_EXTENSIONS,
    JXL_EXTENSIONS,
    RAW_EXTENSIONS,
    HDR_EXTENSIONS,
    SVG_EXTENSIONS,
    PSD_EXTENSIONS,
    XCF_EXTENSIONS,
)


def supported_extensions() -> list[str]:
    """Return all supported file extensions with a leading dot, sorted."""
    return sorted(ALL_SUPPORTED_EXTENSIONS)


def file_dialog_filter() -> str:
    """Build a QFileDialog name filter covering every supported format."""
    patterns = " ".join(f"*{ext}" for ext in supported_extensions())
    individual = " ".join(f"*{ext}" for ext in sorted(HEIF_EXTENSIONS | JXL_EXTENSIONS | RAW_EXTENSIONS))
    return (
        f"All Supported Images ({patterns});;"
        f"Common Images (*.jpg *.jpeg *.png *.webp *.gif *.bmp *.tif *.tiff *.svg *.avif *.heic *.jxl);;"
        f"Next-Gen & RAW ({individual});;"
        "All Files (*)"
    )


def _sniff_magic_category(head: bytes) -> str | None:
    """Detect the format family from magic bytes."""
    if head.startswith(b"gimp xcf "):
        return "xcf"
    if head.startswith(b"8BPS"):
        return "psd"
    if head.startswith(b"\x76\x2f\x31\x01"):
        return "exr"
    if head.startswith((b"#?RADIANCE", b"#?RGBE")):
        return "hdr"
    if head.startswith(b"\xff\x0a") or head.startswith(b"\x00\x00\x00\x0cJXL \r\n\x87\n"):
        return "jxl"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"avif", b"avis"):
            return "avif"
        if brand in (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"heim", b"heis", b"hevm", b"hevs"):
            return "heif"
        if brand in (b"crx ",):
            return "raw"
    head_lower = head[:1024].lower()
    if (head.lstrip().startswith((b"<svg", b"<?xml")) or b"<svg" in head_lower) and b"<svg" in head_lower:
        return "svg"
    if head.startswith(b"\x1f\x8b"):
        # Gzip-compressed SVG (.svgz) — decompress a small prefix to sniff.
        try:
            import zlib

            decomp = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(head, 2048)
            if b"<svg" in decomp.lower():
                return "svg"
        except Exception:
            pass
        return None
    if head.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a", b"qoif", b"icns")):
        return "pillow"
    if head.startswith(b"DDS "):
        return "pillow"
    if head.startswith(b"BM") and len(head) >= 14:
        return "pillow"
    if head.startswith((b"II*\x00", b"MM\x00*")):
        # TIFF-based; some camera RAWs (CR2/NEF/ARW/DNG/ORF/RW2) share this magic.
        return "tiff"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "pillow"
    if head.startswith((b"\x00\x00\x01\x00", b"\x00\x00\x02\x00")):
        return "pillow"  # ICO / CUR
    if len(head) >= 12 and head[:12] == b"\x00\x00\x00\x0cjP  \r\n\x87\n":
        return "pillow"  # JPEG 2000 boxed
    if len(head) >= 2 and head[0:1] == b"P" and head[1:2] in b"123456fF":
        return "pillow"  # PNM
    if len(head) >= 4 and head[0] == 0x0A and head[1] in (0, 2, 3, 4, 5):
        return "pillow"  # PCX
    return None


def _decode_with_hint(file_path: Path, thumbnail_hint: bool) -> DecodedImage:
    try:
        with file_path.open("rb") as fh:
            head = fh.read(512)
    except OSError as exc:
        raise DecodeError(f"Cannot read {file_path.name}: {exc}", str(exc)) from exc

    ext = file_path.suffix.lower()
    magic = _sniff_magic_category(head)

    # RAW extensions are authoritative for TIFF-based camera RAW files.
    if ext in RAW_EXTENSIONS or magic == "raw":
        return decode_raw(file_path, half_size=False, thumbnail_hint=thumbnail_hint)

    if magic == "xcf":
        return decode_xcf(file_path)
    if magic == "psd":
        return decode_psd(file_path)
    if magic in ("exr", "hdr"):
        return decode_hdr(file_path, thumbnail_hint=thumbnail_hint)
    if magic == "jxl":
        return decode_jxl(file_path, thumbnail_hint=thumbnail_hint)
    if magic in ("heif", "avif"):
        return decode_heif(file_path, thumbnail_hint=thumbnail_hint)
    if magic == "svg":
        return decode_svg(file_path, target_max_dim=512 if thumbnail_hint else 2048)
    if magic == "pillow":
        return decode_pillow(file_path, max_frames=1 if thumbnail_hint else 500, thumbnail_hint=thumbnail_hint)

    # Magic did not identify a container (or it is TIFF, which Pillow handles):
    # consult the extension.
    if ext in XCF_EXTENSIONS:
        return decode_xcf(file_path)
    if ext in PSD_EXTENSIONS:
        return decode_psd(file_path)
    if ext in HDR_EXTENSIONS:
        return decode_hdr(file_path, thumbnail_hint=thumbnail_hint)
    if ext in JXL_EXTENSIONS:
        return decode_jxl(file_path, thumbnail_hint=thumbnail_hint)
    if ext in HEIF_EXTENSIONS:
        return decode_heif(file_path, thumbnail_hint=thumbnail_hint)
    if ext in SVG_EXTENSIONS:
        return decode_svg(file_path, target_max_dim=512 if thumbnail_hint else 2048)
    if ext in PILLOW_EXTENSIONS or magic == "tiff":
        return decode_pillow(file_path, max_frames=1 if thumbnail_hint else 500, thumbnail_hint=thumbnail_hint)

    # Final fallback: try Pillow for unknown extensions, then Qt's QImageReader.
    try:
        return decode_pillow(file_path, max_frames=1 if thumbnail_hint else 500, thumbnail_hint=thumbnail_hint)
    except DecodeError as pil_err:
        try:
            return decode_qt(file_path)
        except DecodeError:
            raise DecodeError(
                f"Unsupported or corrupted image format: {file_path.name}",
                pil_err.technical_detail,
                is_unsupported=True,
            ) from pil_err


def decode_image(file_path: Path, *, thumbnail_hint: bool = False) -> DecodedImage:
    """Decode an image file using the appropriate modular decoder backend."""
    if not file_path.exists():
        raise DecodeError(f"File not found: {file_path}", str(file_path))
    if not file_path.is_file():
        raise DecodeError(f"Not a regular file: {file_path}", str(file_path))

    try:
        size = file_path.stat().st_size
    except OSError as exc:
        raise DecodeError(f"Cannot access {file_path.name}: {exc}", str(exc)) from exc
    if size == 0:
        raise DecodeError(f"File is empty (0 bytes): {file_path.name}", "Empty file")

    t0 = time.perf_counter()
    decoded = _decode_with_hint(file_path, thumbnail_hint)
    decoded.metadata.decode_time_ms = (time.perf_counter() - t0) * 1000.0
    return decoded
