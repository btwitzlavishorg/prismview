"""PSD (Adobe Photoshop) and XCF (GIMP) decoders."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np
from PIL import Image

from prismview.core.color import convert_pil_to_srgb
from prismview.core.decoders.common import ndarray_to_qimage, pil_to_qimage
from prismview.core.models import (
    DecodedImage,
    DecodeError,
    FormatSupportTier,
    ImageFrame,
    ImageMetadata,
)

PSD_EXTENSIONS = {".psd", ".psb"}
XCF_EXTENSIONS = {".xcf"}

try:
    from psd_tools import PSDImage

    PSD_TOOLS_AVAILABLE = True
except Exception:
    PSD_TOOLS_AVAILABLE = False


def _finish_psd(
    file_path: Path,
    pil_img: Image.Image,
    psd,
    *,
    backend: str,
    warnings: list[str],
    support_tier: FormatSupportTier,
) -> DecodedImage:
    converted, icc_name, c_warn = convert_pil_to_srgb(pil_img)
    warnings.extend(c_warn)
    qimg, has_alpha = pil_to_qimage(converted)
    layer_count = 0
    try:
        layer_count = len(list(psd))
    except Exception:
        pass
    color_mode = getattr(psd, "color_mode", None)
    color_mode_name = getattr(color_mode, "name", None) or str(color_mode or "RGB").replace("ColorMode.", "")
    meta = ImageMetadata(
        file_path=file_path,
        file_size=file_path.stat().st_size,
        format_name="PSD",
        mime_type="image/vnd.adobe.photoshop",
        width=qimg.width(),
        height=qimg.height(),
        bit_depth=int(getattr(psd, "depth", 8) or 8),
        color_space=color_mode_name,
        icc_profile_name=icc_name,
        has_alpha=has_alpha,
        decoder_backend=backend,
        support_tier=support_tier,
        exif={"Layers": str(layer_count), "Color Mode": color_mode_name},
        warnings=warnings,
    )
    return DecodedImage(frames=[ImageFrame(image=qimg)], metadata=meta)


def decode_psd(file_path: Path) -> DecodedImage:
    """Decode Adobe Photoshop PSD/PSB files via psd-tools or Pillow fallback."""
    warnings: list[str] = []
    if PSD_TOOLS_AVAILABLE:
        try:
            psd = PSDImage.open(file_path)
            pil_img = None
            # Prefer the stored merged composite (fast); fall back to rendering layers.
            try:
                pil_img = psd.topil()
            except Exception as topil_exc:
                warnings.append(f"Stored PSD composite unavailable ({topil_exc}); rendering layers.")
            if pil_img is None:
                try:
                    pil_img = psd.composite()
                except Exception as comp_exc:
                    warnings.append(f"psd-tools layer composite failed ({comp_exc}); trying Pillow fallback.")
            if pil_img is not None:
                return _finish_psd(
                    file_path,
                    pil_img,
                    psd,
                    backend="psd-tools",
                    warnings=warnings,
                    support_tier=FormatSupportTier.FULL,
                )
        except Exception as exc:
            warnings.append(f"psd-tools failed ({exc}); trying Pillow fallback.")

    # Pillow fallback for flattened/compatible PSDs
    try:
        with Image.open(file_path) as img:
            img.load()
            psd_stub = type("PsdStub", (), {"depth": 8, "color_mode": img.mode})()
            return _finish_psd(
                file_path,
                img.copy(),
                psd_stub,
                backend="Pillow (PSD fallback)",
                warnings=warnings,
                support_tier=FormatSupportTier.PARTIAL,
            )
    except Exception as exc:
        raise DecodeError(
            f"Failed to decode PSD file {file_path.name}: file may be corrupted or use an unsupported PSD feature.",
            f"{type(exc).__name__}: {exc}",
        ) from exc


def _read_xcf_string(data: bytes, offset: int) -> tuple[str, int]:
    length = struct.unpack_from(">I", data, offset)[0]
    offset += 4
    if length == 0:
        return "", offset
    raw = data[offset : offset + length - 1]
    return raw.decode("utf-8", errors="replace"), offset + length


def _decode_xcf_rle_channel(data: bytes, offset: int, pixel_count: int) -> bytes:
    out = bytearray()
    pos = offset
    while len(out) < pixel_count and pos < len(data):
        n = data[pos]
        pos += 1
        if n <= 126:
            run = n + 1
            val = data[pos]
            pos += 1
            out.extend([val] * run)
        elif n == 127:
            run = struct.unpack_from(">H", data, pos)[0]
            pos += 2
            val = data[pos]
            pos += 1
            out.extend([val] * run)
        elif n == 128:
            run = struct.unpack_from(">H", data, pos)[0]
            pos += 2
            out.extend(data[pos : pos + run])
            pos += run
        else:
            run = 256 - n
            out.extend(data[pos : pos + run])
            pos += run
    if len(out) < pixel_count:
        out.extend(b"\x00" * (pixel_count - len(out)))
    return bytes(out[:pixel_count])


def decode_xcf(file_path: Path) -> DecodedImage:
    """Decode GIMP XCF images (8-bit RGB, Grayscale, Indexed; uncompressed/RLE/zlib)."""
    try:
        data = file_path.read_bytes()
        if len(data) < 26 or not data.startswith(b"gimp xcf "):
            raise DecodeError(f"{file_path.name} is not a valid XCF file.", "Invalid XCF magic")

        ver_str = data[9:13].decode("ascii", errors="replace")
        if ver_str == "file":
            ver_num = 0
        elif ver_str.startswith("v") and ver_str[1:].isdigit():
            ver_num = int(ver_str[1:])
        else:
            raise DecodeError(f"{file_path.name} has an unrecognized XCF version header.", ver_str)
        ptr_fmt = ">Q" if ver_num >= 11 else ">I"
        ptr_size = 8 if ver_num >= 11 else 4

        pos = 14
        width, height, base_type = struct.unpack_from(">III", data, pos)
        pos += 12
        if width <= 0 or height <= 0 or width > 131072 or height > 131072:
            raise DecodeError(f"Invalid XCF dimensions in {file_path.name}.", f"{width}x{height}")
        if base_type not in (0, 1, 2):
            raise DecodeError(
                f"Unsupported XCF base type ({base_type}) in {file_path.name}.",
                "Supported XCF image types: RGB, Grayscale, Indexed.",
                is_unsupported=True,
            )
        if ver_num >= 4:
            precision = struct.unpack_from(">I", data, pos)[0]
            pos += 4
            if precision not in (100, 150, 0):  # 8-bit linear / 8-bit gamma
                raise DecodeError(
                    f"Unsupported XCF precision ({precision}) in {file_path.name}.",
                    "Only 8-bit XCF files are currently supported (16/32-bit are not).",
                    is_unsupported=True,
                )

        compression = 1  # default RLE
        colormap: list[tuple[int, int, int]] = []
        while pos + 8 <= len(data):
            prop_type, prop_len = struct.unpack_from(">II", data, pos)
            pos += 8
            if prop_type == 0:  # PROP_END
                break
            prop_data = data[pos : pos + prop_len]
            pos += prop_len
            if prop_type == 17 and len(prop_data) >= 1:
                compression = prop_data[0]
            elif prop_type == 1 and len(prop_data) >= 4:
                n_colors = struct.unpack_from(">I", prop_data, 0)[0]
                for ci in range(n_colors):
                    off = 4 + ci * 3
                    if off + 3 <= len(prop_data):
                        colormap.append((prop_data[off], prop_data[off + 1], prop_data[off + 2]))

        # Layer pointer list (null-terminated)
        layer_offsets: list[int] = []
        while pos + ptr_size <= len(data):
            ptr = struct.unpack_from(ptr_fmt, data, pos)[0]
            pos += ptr_size
            if ptr == 0:
                break
            layer_offsets.append(ptr)

        if not layer_offsets:
            raise DecodeError(f"XCF file {file_path.name} has no layers.", "Empty layer list")

        canvas = np.zeros((height, width, 4), dtype=np.uint8)
        warnings: list[str] = []

        def add_warning(msg: str) -> None:
            if msg not in warnings:
                warnings.append(msg)

        # XCF layers are stored top-to-bottom; composite bottom-to-top
        for l_off in reversed(layer_offsets):
            lw, lh, ltype = struct.unpack_from(">III", data, l_off)
            lpos = l_off + 12
            lname, lpos = _read_xcf_string(data, lpos)

            visible = True
            opacity = 255
            off_x, off_y = 0, 0
            layer_mode = 0
            while lpos + 8 <= len(data):
                pt, pl = struct.unpack_from(">II", data, lpos)
                lpos += 8
                if pt == 0:
                    break
                pd = data[lpos : lpos + pl]
                lpos += pl
                if pt == 8 and len(pd) >= 4:
                    visible = struct.unpack_from(">I", pd, 0)[0] != 0
                elif pt == 6 and len(pd) >= 4:
                    opacity = min(255, max(0, struct.unpack_from(">I", pd, 0)[0]))
                elif pt == 15 and len(pd) >= 8:
                    off_x, off_y = struct.unpack_from(">ii", pd, 0)
                elif pt == 7 and len(pd) >= 4:
                    layer_mode = struct.unpack_from(">I", pd, 0)[0]

            if not visible or lw <= 0 or lh <= 0:
                continue
            if layer_mode != 0:
                add_warning(
                    f"XCF layer '{lname}' uses blend mode {layer_mode}; "
                    "non-normal blend modes are composited as Normal."
                )

            h_ptr = struct.unpack_from(ptr_fmt, data, lpos)[0]
            mask_ptr = struct.unpack_from(ptr_fmt, data, lpos + ptr_size)[0]
            if mask_ptr != 0:
                add_warning(
                    f"XCF layer '{lname}' has a layer mask; masks are currently ignored."
                )
            if h_ptr == 0:
                continue
            hw, hh, bpp = struct.unpack_from(">III", data, h_ptr)
            level_ptr = struct.unpack_from(ptr_fmt, data, h_ptr + 12)[0]
            if level_ptr == 0:
                continue

            # Level header: width, height, followed by tile pointers
            tw, th = struct.unpack_from(">II", data, level_ptr)
            tpos = level_ptr + 8
            tile_ptrs: list[int] = []
            while tpos + ptr_size <= len(data):
                tp = struct.unpack_from(ptr_fmt, data, tpos)[0]
                tpos += ptr_size
                if tp == 0:
                    break
                tile_ptrs.append(tp)

            layer_buf = np.zeros((lh, lw, bpp), dtype=np.uint8)
            cols = (lw + 63) // 64
            for tidx, tp in enumerate(tile_ptrs):
                tx = (tidx % cols) * 64
                ty = (tidx // cols) * 64
                tile_w = min(64, lw - tx)
                tile_h = min(64, lh - ty)
                px_count = tile_w * tile_h

                if bpp not in (1, 2, 3, 4):
                    raise DecodeError(
                        f"Unsupported XCF layer channel count ({bpp}) in {file_path.name}.",
                        "Only 8-bit GRAY/GRAYA/RGB/RGBA/INDEXED layers are supported.",
                        is_unsupported=True,
                    )
                next_tp = tile_ptrs[tidx + 1] if tidx + 1 < len(tile_ptrs) else len(data)
                tile_blob = data[tp:next_tp]

                if compression == 0:  # None
                    raw_tile = tile_blob[: px_count * bpp]
                    if len(raw_tile) < px_count * bpp:
                        raise DecodeError(
                            f"Truncated XCF tile data in {file_path.name}.",
                            f"tile {tidx}: need {px_count * bpp} bytes, got {len(raw_tile)}",
                        )
                    tile_arr = np.frombuffer(raw_tile, dtype=np.uint8).reshape((tile_h, tile_w, bpp))
                elif compression == 1:  # RLE
                    # XCF RLE stores each channel's planar run-length stream sequentially.
                    channels = []
                    c_off = 0
                    for _ch in range(bpp):
                        out = bytearray()
                        p = c_off
                        while len(out) < px_count and p < len(tile_blob):
                            n = tile_blob[p]
                            p += 1
                            try:
                                if n <= 126:
                                    run = n + 1
                                    val = tile_blob[p]
                                    p += 1
                                    out.extend([val] * run)
                                elif n == 127:
                                    run = struct.unpack_from(">H", tile_blob, p)[0]
                                    p += 2
                                    val = tile_blob[p]
                                    p += 1
                                    out.extend([val] * run)
                                elif n == 128:
                                    run = struct.unpack_from(">H", tile_blob, p)[0]
                                    p += 2
                                    out.extend(tile_blob[p : p + run])
                                    p += run
                                else:
                                    run = 256 - n
                                    out.extend(tile_blob[p : p + run])
                                    p += run
                            except (IndexError, struct.error) as exc:
                                raise DecodeError(
                                    f"Corrupted XCF RLE data in {file_path.name}.",
                                    f"tile {tidx} channel {_ch}: {exc}",
                                ) from exc
                        c_off = p
                        if len(out) < px_count:
                            out.extend(b"\x00" * (px_count - len(out)))
                        channels.append(np.frombuffer(bytes(out[:px_count]), dtype=np.uint8).reshape((tile_h, tile_w)))
                    tile_arr = np.stack(channels, axis=-1)
                elif compression == 2:  # zlib (per-tile zlib stream)
                    try:
                        decomp = zlib.decompressobj().decompress(tile_blob)
                    except zlib.error as exc:
                        raise DecodeError(
                            f"Corrupted XCF zlib data in {file_path.name}.",
                            f"tile {tidx}: {exc}",
                        ) from exc
                    if len(decomp) < px_count * bpp:
                        raise DecodeError(
                            f"Truncated XCF zlib tile in {file_path.name}.",
                            f"tile {tidx}: decompressed {len(decomp)} bytes, expected {px_count * bpp}",
                        )
                    tile_arr = np.frombuffer(decomp[: px_count * bpp], dtype=np.uint8).reshape((tile_h, tile_w, bpp))
                else:
                    raise DecodeError(
                        f"Unsupported XCF compression ({compression}) in {file_path.name}.",
                        "Supported XCF compressions: None, RLE, zlib.",
                        is_unsupported=True,
                    )

                layer_buf[ty : ty + tile_h, tx : tx + tile_w, :] = tile_arr

            # Convert layer_buf to RGBA
            layer_rgba = np.zeros((lh, lw, 4), dtype=np.uint8)
            if ltype in (0, 1):  # RGB / RGBA
                layer_rgba[..., :3] = layer_buf[..., :3]
                layer_rgba[..., 3] = layer_buf[..., 3] if bpp >= 4 else 255
            elif ltype in (2, 3):  # Gray / GrayA
                layer_rgba[..., 0] = layer_buf[..., 0]
                layer_rgba[..., 1] = layer_buf[..., 0]
                layer_rgba[..., 2] = layer_buf[..., 0]
                layer_rgba[..., 3] = layer_buf[..., 1] if bpp >= 2 else 255
            elif ltype in (4, 5) and colormap:  # Indexed
                lut = np.array(colormap, dtype=np.uint8)
                idx_clamped = np.clip(layer_buf[..., 0], 0, len(lut) - 1)
                layer_rgba[..., :3] = lut[idx_clamped]
                layer_rgba[..., 3] = layer_buf[..., 1] if bpp >= 2 else 255
            else:
                add_warning(
                    f"XCF layer '{lname}' has unsupported layer type {ltype}; skipped."
                )
                continue

            if opacity < 255:
                layer_rgba[..., 3] = ((layer_rgba[..., 3].astype(np.uint16) * opacity) // 255).astype(np.uint8)

            # Blit onto canvas respecting offsets
            x0, y0 = max(0, off_x), max(0, off_y)
            x1, y1 = min(width, off_x + lw), min(height, off_y + lh)
            if x1 <= x0 or y1 <= y0:
                continue
            sx0, sy0 = x0 - off_x, y0 - off_y
            sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)

            src = layer_rgba[sy0:sy1, sx0:sx1].astype(np.float32) / 255.0
            dst = canvas[y0:y1, x0:x1].astype(np.float32) / 255.0
            sa = src[..., 3:4]
            da = dst[..., 3:4]
            out_a = sa + da * (1.0 - sa)
            safe_a = np.where(out_a > 1e-6, out_a, 1.0)
            out_rgb = (src[..., :3] * sa + dst[..., :3] * da * (1.0 - sa)) / safe_a
            canvas[y0:y1, x0:x1, :3] = np.clip(out_rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)
            canvas[y0:y1, x0:x1, 3:4] = np.clip(out_a * 255.0 + 0.5, 0, 255).astype(np.uint8)

        has_alpha = bool(np.any(canvas[..., 3] < 255))
        output = canvas if has_alpha else canvas[..., :3]
        qimg, _ = ndarray_to_qimage(output)
        color_space = {0: "sRGB", 1: "Grayscale", 2: "Indexed"}.get(base_type, "sRGB")
        meta = ImageMetadata(
            file_path=file_path,
            file_size=file_path.stat().st_size,
            format_name="XCF",
            mime_type="image/x-xcf",
            width=width,
            height=height,
            bit_depth=8,
            color_space=color_space,
            has_alpha=has_alpha,
            decoder_backend="PrismView Native XCF",
            support_tier=FormatSupportTier.PARTIAL,
            exif={"Layers": str(len(layer_offsets)), "XCF Version": ver_str},
            warnings=warnings,
        )
        return DecodedImage(frames=[ImageFrame(image=qimg)], metadata=meta)
    except DecodeError:
        raise
    except Exception as exc:
        raise DecodeError(
            f"Failed to decode XCF file {file_path.name}.",
            str(exc),
        ) from exc
