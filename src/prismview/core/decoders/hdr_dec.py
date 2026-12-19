"""OpenEXR and Radiance HDR (.hdr/.rgbe/.pic) decoders with tone mapping."""

from __future__ import annotations

from pathlib import Path
import warnings

import numpy as np

from prismview.core.decoders.common import ndarray_to_qimage
from prismview.core.models import (
    DecodedImage,
    DecodeError,
    FormatSupportTier,
    ImageFrame,
    ImageMetadata,
)

HDR_EXTENSIONS = {".exr", ".hdr", ".rgbe", ".pic"}

OPENEXR_AVAILABLE = False
OPENEXR_IMPORT_ERROR: str | None = None
try:
    import OpenEXR

    OPENEXR_AVAILABLE = True
except Exception as exc:  # pragma: no cover - optional dependency
    OpenEXR = None  # type: ignore[assignment]
    OPENEXR_IMPORT_ERROR = str(exc)

IMAGEIO_AVAILABLE = False
try:
    import imageio.v3 as iio

    IMAGEIO_AVAILABLE = True
except Exception:  # pragma: no cover
    iio = None  # type: ignore[assignment]

IMAGECODECS_AVAILABLE = False
try:
    import imagecodecs

    IMAGECODECS_AVAILABLE = True
except Exception:  # pragma: no cover
    imagecodecs = None  # type: ignore[assignment]


def _exr_channels_to_array(channels) -> np.ndarray:
    """Flatten an OpenEXR channel mapping into an HxWxC numpy array."""
    if not channels:
        raise ValueError("EXR file has no channels")

    def find(suffix: str):
        for name, channel in channels.items():
            base = str(name).rsplit(".", 1)[-1].upper()
            if base == suffix:
                return channel.pixels
        return None

    def as_2d(px) -> np.ndarray:
        arr = np.asarray(px)
        if arr.ndim == 3 and arr.shape[2] == 1:
            arr = arr[..., 0]
        return arr

    # Grouped RGB / RGBA channels (the common OpenEXR Python representation).
    group = None
    group_pixels = None
    for name, channel in channels.items():
        base = str(name).rsplit(".", 1)[-1].upper()
        px = as_2d(channel.pixels)
        if base in ("RGB", "RGBA") and px.ndim == 3 and px.shape[2] >= 3:
            group, group_pixels = base, px
            break
    if group_pixels is not None:
        arr = group_pixels.astype(np.float32, copy=False)
        if arr.shape[2] >= 4:
            return arr[..., :4]
        alpha = find("A")
        if alpha is not None:
            a = as_2d(alpha).astype(np.float32, copy=False)
            if a.ndim == 2 and a.shape == arr.shape[:2]:
                return np.concatenate([arr[..., :3], a[..., None]], axis=-1)
        return arr[..., :3]

    r, g, b, a = find("R"), find("G"), find("B"), find("A")
    if r is not None and g is not None and b is not None:
        planes = [
            as_2d(r).astype(np.float32, copy=False),
            as_2d(g).astype(np.float32, copy=False),
            as_2d(b).astype(np.float32, copy=False),
        ]
        if a is not None:
            planes.append(as_2d(a).astype(np.float32, copy=False))
        return np.stack(planes, axis=-1)

    y = find("Y")
    if y is not None:
        y_arr = as_2d(y).astype(np.float32, copy=False)
        rgb = np.stack([y_arr, y_arr, y_arr], axis=-1)
        if a is not None:
            rgb = np.concatenate([rgb, as_2d(a).astype(np.float32, copy=False)[..., None]], axis=-1)
        return rgb

    # Last resort: use the first channel as grayscale.
    first = next(iter(channels.values()))
    px = as_2d(first.pixels).astype(np.float32, copy=False)
    if px.ndim == 3:
        return px[..., :3]
    return np.stack([px, px, px], axis=-1)


def _decode_exr(file_path: Path) -> tuple[np.ndarray, str]:
    errors: list[str] = []
    if OPENEXR_AVAILABLE:
        try:
            with OpenEXR.File(str(file_path)) as exr:
                try:
                    channels = exr.channels()
                except Exception:
                    # Multi-part EXR: use the first part.
                    parts = getattr(exr, "parts", None)
                    if not parts:
                        raise
                    channels = parts[0].channels()
                arr = _exr_channels_to_array(channels)
            return arr, "OpenEXR"
        except Exception as exc:
            errors.append(f"OpenEXR: {exc}")

    if IMAGECODECS_AVAILABLE and hasattr(imagecodecs, "exr_decode"):
        try:
            arr = imagecodecs.exr_decode(file_path.read_bytes())
            return np.asarray(arr), "imagecodecs (OpenEXR)"
        except Exception as exc:
            errors.append(f"imagecodecs: {exc}")

    if IMAGEIO_AVAILABLE:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                arr = iio.imread(file_path)
            return np.asarray(arr), "imageio"
        except Exception as exc:
            errors.append(f"imageio: {exc}")

    if not OPENEXR_AVAILABLE and not IMAGEIO_AVAILABLE and not IMAGECODECS_AVAILABLE:
        raise DecodeError(
            f"Cannot decode {file_path.name}: no OpenEXR/HDR decoding library is installed.",
            "Install OpenEXR (Python package) or imagecodecs/imageio.",
            is_unsupported=True,
            missing_dependency="OpenEXR",
        )
    raise DecodeError(
        f"Failed to decode EXR image {file_path.name}: the file appears to be corrupted.",
        "; ".join(errors),
    )


def _decode_rgbe_scanline(blob: bytes, pos: int, width: int) -> tuple[np.ndarray, int]:
    """Decode one scanline of a Radiance RGBE stream.

    Supports the modern adaptive-RLE (new-style) scanline encoding as well as
    flat and old-style run-length pixels. Returns an (width, 4) uint8 array and
    the new stream offset.
    """
    if pos + 4 > len(blob):
        raise ValueError("unexpected end of HDR pixel data")
    first = blob[pos : pos + 4]
    is_new_rle = (
        first[0] == 2
        and first[1] == 2
        and (first[2] & 0x80) == 0
        and ((first[2] << 8) | first[3]) == width
        and 8 <= width <= 0x7FFF
    )
    if is_new_rle:
        pos += 4
        channels = np.empty((4, width), dtype=np.uint8)
        for ch in range(4):
            out = bytearray()
            while len(out) < width:
                if pos >= len(blob):
                    raise ValueError("truncated HDR RLE scanline")
                code = blob[pos]
                pos += 1
                if code > 128:
                    run = code - 128
                    if pos >= len(blob):
                        raise ValueError("truncated HDR RLE run")
                    val = blob[pos]
                    pos += 1
                    if len(out) + run > width:
                        raise ValueError("HDR RLE run exceeds scanline width")
                    out.extend(bytes((val,)) * run)
                else:
                    run = code
                    if run == 0 or pos + run > len(blob):
                        raise ValueError("invalid or truncated HDR RLE literal")
                    if len(out) + run > width:
                        raise ValueError("HDR RLE literal exceeds scanline width")
                    out.extend(blob[pos : pos + run])
                    pos += run
            channels[ch] = np.frombuffer(bytes(out), dtype=np.uint8)
        return channels.T.copy(), pos

    # Old/plain encoding: 4 bytes per pixel, with optional legacy RLE markers.
    row = np.empty((width, 4), dtype=np.uint8)
    row[0] = np.frombuffer(first, dtype=np.uint8)
    pos += 4
    x = 1
    rshift = 0
    while x < width:
        if pos + 4 > len(blob):
            raise ValueError("unexpected end of HDR pixel data")
        px = blob[pos : pos + 4]
        pos += 4
        if px[0] == 1 and px[1] == 1 and px[2] == 1 and x > 0:
            run = int(px[3]) << rshift
            rshift += 8
            if x + run > width:
                raise ValueError("legacy HDR RLE run exceeds scanline width")
            row[x : x + run] = row[x - 1]
            x += run
        else:
            row[x] = np.frombuffer(px, dtype=np.uint8)
            x += 1
            rshift = 0
    return row, pos


def decode_radiance_rgbe_native(blob: bytes) -> np.ndarray:
    """Decode a Radiance RGBE (.hdr/.pic) file into a float32 HxWx3 array."""
    if not blob.startswith((b"#?RADIANCE", b"#?RGBE")):
        raise ValueError("not a Radiance HDR file (missing #?RADIANCE header)")

    pos = 0
    fmt = None
    exposure = 1.0
    # Header lines end with an empty line.
    while True:
        nl = blob.find(b"\n", pos)
        if nl < 0:
            raise ValueError("truncated HDR header")
        raw_line = blob[pos:nl].rstrip(b"\r")
        pos = nl + 1
        if raw_line == b"":
            break
        if raw_line.startswith(b"FORMAT="):
            fmt = raw_line[7:].strip().decode("ascii", errors="replace")
        elif raw_line.startswith(b"EXPOSURE="):
            try:
                exposure *= float(raw_line[9:].strip())
            except ValueError:
                pass
    if fmt and "rgbe" not in fmt.lower():
        raise ValueError(f"unsupported HDR format: {fmt}")

    nl = blob.find(b"\n", pos)
    if nl < 0:
        raise ValueError("missing HDR resolution line")
    res_line = blob[pos:nl].decode("ascii", errors="replace").strip()
    pos = nl + 1
    parts = res_line.split()
    if len(parts) != 4 or parts[0] not in ("-Y", "+Y", "-X", "+X"):
        raise ValueError(f"invalid HDR resolution line: {res_line!r}")
    if parts[0] in ("-Y", "+Y"):
        y_axis, height_s = parts[0], parts[1]
        if parts[2] not in ("+X", "-X"):
            raise ValueError(f"unsupported HDR axis order: {res_line!r}")
        x_axis, width_s = parts[2], parts[3]
    else:
        # Rare transposed layout (+X width -Y height). Decode then transpose.
        x_axis, width_s = parts[0], parts[1]
        if parts[2] not in ("-Y", "+Y"):
            raise ValueError(f"unsupported HDR axis order: {res_line!r}")
        y_axis, height_s = parts[2], parts[3]
    try:
        width, height = int(width_s), int(height_s)
    except ValueError as exc:
        raise ValueError(f"invalid HDR dimensions: {res_line!r}") from exc
    if width <= 0 or height <= 0 or width > 65535 or height > 65535:
        raise ValueError(f"invalid HDR dimensions: {width}x{height}")

    rows = np.empty((height, width, 4), dtype=np.uint8)
    for y in range(height):
        rows[y], pos = _decode_rgbe_scanline(blob, pos, width)

    # Axis orientation. Standard files use -Y (top-to-bottom) and +X (L->R).
    if y_axis == "+Y":
        rows = rows[::-1]
    if x_axis == "-X":
        rows = rows[:, ::-1]
    if parts[0] in ("+X", "-X"):
        rows = np.transpose(rows, (1, 0, 2))

    rgb = rows[..., :3].astype(np.float32)
    exponent = rows[..., 3].astype(np.int32)
    nonzero = exponent != 0
    scale = np.zeros((height, width), dtype=np.float32)
    scale[nonzero] = np.ldexp(1.0, exponent[nonzero] - (128 + 8)).astype(np.float32)
    # Use the standard half-LSB mantissa reconstruction.
    rgb = (rgb + 0.5) * scale[..., None]
    if exposure > 0 and abs(exposure - 1.0) > 1e-6:
        rgb = rgb / exposure
    return np.ascontiguousarray(rgb, dtype=np.float32)


def _decode_radiance_hdr(file_path: Path) -> tuple[np.ndarray, str]:
    errors: list[str] = []

    try:
        blob = file_path.read_bytes()
        arr = decode_radiance_rgbe_native(blob)
        if arr.size > 0:
            return arr, "PrismView native Radiance RGBE"
    except Exception as exc:
        errors.append(f"native RGBE: {exc}")

    if IMAGECODECS_AVAILABLE and hasattr(imagecodecs, "rgbe_decode"):
        try:
            blob = file_path.read_bytes()
            arr = imagecodecs.rgbe_decode(blob)
            arr = np.asarray(arr)
            if arr.size > 0:
                return arr, "imagecodecs (Radiance RGBE)"
        except Exception as exc:
            errors.append(f"imagecodecs: {exc}")

    if IMAGEIO_AVAILABLE:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                arr = iio.imread(file_path)
            return np.asarray(arr), "imageio"
        except Exception as exc:
            errors.append(f"imageio: {exc}")

    raise DecodeError(
        f"Failed to decode Radiance HDR image {file_path.name}: the file appears to be corrupted.",
        "; ".join(errors),
    )


def decode_hdr(file_path: Path, *, thumbnail_hint: bool = False) -> DecodedImage:
    """Decode EXR and Radiance HDR images with tone mapping to 8-bit sRGB."""
    ext = file_path.suffix.lower()
    if ext == ".exr":
        arr, backend = _decode_exr(file_path)
        fmt, mime = "EXR", "image/x-exr"
    else:
        arr, backend = _decode_radiance_hdr(file_path)
        fmt, mime = "HDR", "image/vnd.radiance"

    try:
        if thumbnail_hint and isinstance(arr, np.ndarray) and arr.ndim >= 2:
            # Downscale floating-point HDR data before tone mapping to save work.
            arr = arr[..., :4] if arr.ndim == 3 and arr.shape[2] > 4 else arr
        qimg, has_alpha = ndarray_to_qimage(arr)
        meta = ImageMetadata(
            file_path=file_path,
            file_size=file_path.stat().st_size,
            format_name=fmt,
            mime_type=mime,
            width=qimg.width(),
            height=qimg.height(),
            bit_depth=32,
            color_space="Linear HDR (tone-mapped to sRGB)",
            has_alpha=has_alpha,
            is_animated=False,
            frame_count=1,
            decoder_backend=backend,
            support_tier=FormatSupportTier.FULL,
            warnings=["High dynamic range (floating-point) image tone-mapped to 8-bit sRGB for display."],
        )
        return DecodedImage(frames=[ImageFrame(image=qimg)], metadata=meta)
    except DecodeError:
        raise
    except Exception as exc:
        raise DecodeError(
            f"Failed to render HDR/EXR image {file_path.name}.",
            f"{type(exc).__name__}: {exc}",
        ) from exc
