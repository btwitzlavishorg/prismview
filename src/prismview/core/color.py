"""ICC color profile inspection and sRGB conversion via LittleCMS2 (ImageCms).

For large camera/phone images with common matrix-shaper RGB profiles (Display P3,
Adobe RGB, sRGB variants) a vectorised NumPy matrix/TRC transform is used. It
produces the same sRGB pixels as LittleCMS (verified against ImageCms) while
being several times faster and using striped buffers to keep peak memory low.
Profiles that are LUT-based or otherwise unusual fall back to ImageCms.
"""

from __future__ import annotations

import io
import struct
from functools import lru_cache

import numpy as np
from PIL import Image, ImageCms

_SRGB_NAME_HINTS = ("srgb", "iec61966", "rec.709", "bt.709", "srgb built-in")
_STRIP_ROWS = 256


def extract_icc_profile_name(icc_bytes: bytes | None) -> str | None:
    """Return the human-readable description of an embedded ICC profile."""
    if not icc_bytes:
        return None
    try:
        profile = ImageCms.ImageCmsProfile(io.BytesIO(icc_bytes))
        desc = ImageCms.getProfileDescription(profile)
        return desc.strip() if desc else "Embedded ICC Profile"
    except Exception:
        return "Unreadable ICC Profile"


def _is_srgb_profile(profile_name: str | None) -> bool:
    if not profile_name:
        return False
    lowered = profile_name.lower()
    return any(hint in lowered for hint in _SRGB_NAME_HINTS)


# ---------------------------------------------------------------------------
# Fast matrix-shaper ICC transform
# ---------------------------------------------------------------------------

def _parse_icc_tags(icc: bytes) -> dict[bytes, bytes]:
    if len(icc) < 132 or icc[36:40] != b"acsp":
        return {}
    (count,) = struct.unpack_from(">I", icc, 128)
    if count > 512:
        return {}
    tags: dict[bytes, bytes] = {}
    for i in range(count):
        pos = 132 + i * 12
        if pos + 12 > len(icc):
            break
        sig, off, size = struct.unpack_from(">4sII", icc, pos)
        if off + size <= len(icc) and size >= 8:
            tags[sig] = icc[off : off + size]
    return tags


def _parse_xyz(tag: bytes) -> np.ndarray | None:
    if len(tag) < 20 or tag[:4] != b"XYZ ":
        return None
    x, y, z = struct.unpack_from(">iii", tag, 8)
    return np.array([x, y, z], dtype=np.float64) / 65536.0


def _eval_para(tag: bytes, x: np.ndarray) -> np.ndarray | None:
    if len(tag) < 12 or tag[:4] != b"para":
        return None
    func_type = struct.unpack_from(">H", tag, 8)[0]
    params = []
    pos = 12
    while pos + 4 <= len(tag):
        params.append(struct.unpack_from(">i", tag, pos)[0] / 65536.0)
        pos += 4
    try:
        if func_type == 0:
            g = params[0]
            return np.power(np.clip(x, 0.0, 1.0), g)
        if func_type == 1:
            g, a, b = params[:3]
            y = np.power(np.clip(a * x + b, 0.0, None), g)
            return np.where(x >= -b / a if a != 0 else True, y, 0.0)
        if func_type == 2:
            g, a, b, c = params[:4]
            y = np.power(np.clip(a * x + b, 0.0, None), g) + c
            return np.where(x >= -b / a if a != 0 else True, y, c)
        if func_type == 3:
            # ICC parametricCurveType 3: g, a, b, c, d
            g, a, b, c, d = params[:5]
            return np.where(x >= d, np.power(np.clip(a * x + b, 0.0, None), g), c * x)
        if func_type == 4:
            # ICC parametricCurveType 4: g, a, b, c, d, e, f
            g, a, b, c, d, e, f = params[:7]
            hi = np.power(np.clip(a * x + b, 0.0, None), g) + e
            return np.where(x >= d, hi, c * x + f)
    except Exception:
        return None
    return None


def _curve_to_lut(tag: bytes) -> np.ndarray | None:
    """Build a 256-entry float32 linearisation LUT for an ICC curve tag."""
    if len(tag) < 12:
        return None
    kind = tag[:4]
    x = np.linspace(0.0, 1.0, 4097)
    if kind == b"curv":
        (count,) = struct.unpack_from(">I", tag, 8)
        if count == 0:
            y = x
        elif count == 1:
            (gamma,) = struct.unpack_from(">H", tag, 12)
            y = np.power(np.clip(x, 0.0, 1.0), gamma / 256.0)
        else:
            if 12 + count * 2 > len(tag):
                return None
            table = np.frombuffer(tag, dtype=">u2", count=count, offset=12).astype(np.float64) / 65535.0
            y = np.interp(x, np.linspace(0.0, 1.0, count), table)
    elif kind == b"para":
        y = _eval_para(tag, x)
        if y is None:
            return None
    else:
        return None
    y = np.clip(y, 0.0, 1.0)
    # Input is uint8: sample the curve at the 256 possible input levels.
    lut = np.interp(np.arange(256) / 255.0, x, y).astype(np.float32)
    return lut


@lru_cache(maxsize=1)
def _srgb_pcs_matrix() -> np.ndarray:
    """Return the sRGB RGB->XYZ(D50) matrix parsed from LittleCMS' sRGB profile."""
    srgb_bytes = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    tags = _parse_icc_tags(srgb_bytes)
    cols = [_parse_xyz(tags.get(k, b"")) for k in (b"rXYZ", b"gXYZ", b"bXYZ")]
    if any(c is None for c in cols):
        return np.array(
            [
                [0.4360747, 0.3850649, 0.1430804],
                [0.2225045, 0.7168786, 0.0606169],
                [0.0139322, 0.0971045, 0.7141733],
            ],
            dtype=np.float64,
        )
    return np.stack(cols, axis=1)


@lru_cache(maxsize=1)
def _srgb_encode_lut() -> np.ndarray:
    x = np.linspace(0.0, 1.0, 65536)
    y = np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(np.maximum(x, 0.0), 1.0 / 2.4) - 0.055)
    return np.clip(np.rint(y * 255.0), 0, 255).astype(np.uint8)


@lru_cache(maxsize=8)
def _matrix_transform_params(icc_bytes: bytes):
    """Parse a matrix-shaper RGB ICC profile into (3x3 matrix, [r,g,b] LUTs)."""
    tags = _parse_icc_tags(icc_bytes)
    if not tags:
        return None
    if icc_bytes[16:20] != b"RGB " or icc_bytes[20:24] != b"XYZ ":
        return None
    cols = [_parse_xyz(tags.get(k, b"")) for k in (b"rXYZ", b"gXYZ", b"bXYZ")]
    if any(c is None for c in cols):
        return None
    luts = [_curve_to_lut(tags.get(k, b"")) for k in (b"rTRC", b"gTRC", b"bTRC")]
    if any(lut is None for lut in luts):
        return None
    to_xyz = np.stack(cols, axis=1)  # columns = primaries in XYZ(D50)
    matrix = np.linalg.inv(_srgb_pcs_matrix()) @ to_xyz
    return matrix.astype(np.float32), tuple(luts)


def _fast_matrix_transform(pil_img: Image.Image, icc_bytes: bytes) -> Image.Image | None:
    """Fast striped transform for RGB/RGBA images with matrix-shaper profiles."""
    if pil_img.mode not in ("RGB", "RGBA"):
        return None
    try:
        params = _matrix_transform_params(icc_bytes)
    except Exception:
        return None
    if params is None:
        return None
    matrix, (lut_r, lut_g, lut_b) = params
    encode = _srgb_encode_lut()

    has_alpha = pil_img.mode == "RGBA"
    src = np.asarray(pil_img, dtype=np.uint8)
    h, w = src.shape[:2]
    out = np.empty((h, w, 4 if has_alpha else 3), dtype=np.uint8)

    for y0 in range(0, h, _STRIP_ROWS):
        y1 = min(h, y0 + _STRIP_ROWS)
        strip = src[y0:y1]
        lin = np.empty(strip.shape[:2] + (3,), dtype=np.float32)
        lin[..., 0] = lut_r[strip[..., 0]]
        lin[..., 1] = lut_g[strip[..., 1]]
        lin[..., 2] = lut_b[strip[..., 2]]
        rgb = lin @ matrix.T
        np.clip(rgb, 0.0, 1.0, out=rgb)
        idx = (rgb * 65535.0 + 0.5).astype(np.uint16)
        out[y0:y1, :, :3] = encode[idx]
        if has_alpha:
            out[y0:y1, :, 3] = strip[..., 3]

    return Image.fromarray(out, "RGBA" if has_alpha else "RGB")


def convert_pil_to_srgb(pil_img: Image.Image) -> tuple[Image.Image, str | None, list[str]]:
    """Convert a PIL image with an embedded ICC profile to sRGB, preserving alpha.

    Returns ``(image, profile_name, warnings)``. Profiles that already describe
    sRGB are detected and skipped (no expensive pixel transform is required).
    """
    warnings: list[str] = []
    icc_bytes = pil_img.info.get("icc_profile")
    if not icc_bytes:
        return pil_img, None, warnings

    profile_name = extract_icc_profile_name(icc_bytes)
    if _is_srgb_profile(profile_name):
        return pil_img, profile_name, warnings

    # Fast path for matrix-shaper RGB profiles (Display P3, Adobe RGB, ...).
    fast = _fast_matrix_transform(pil_img, bytes(icc_bytes))
    if fast is not None:
        info = dict(pil_img.info)
        info.pop("icc_profile", None)
        fast.info = info
        return fast, profile_name, warnings

    try:
        src_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc_bytes))
        dst_profile = ImageCms.createProfile("sRGB")

        alpha = None
        work = pil_img
        if work.mode in ("I;16", "I;16L", "I;16B", "I;16N", "I", "F"):
            from prismview.core.decoders.common import high_bit_grayscale_to_uint8

            gray = high_bit_grayscale_to_uint8(work)
            work = Image.fromarray(np.repeat(gray[..., None], 3, axis=2), "RGB")
        elif work.mode in ("RGBA", "LA", "PA"):
            work_rgba = work.convert("RGBA")
            alpha = work_rgba.getchannel("A")
            work = work_rgba.convert("RGB")
        elif work.mode not in ("RGB", "L"):
            work = work.convert("RGB")

        converted = ImageCms.profileToProfile(work, src_profile, dst_profile, outputMode="RGB")

        if alpha is not None:
            converted = converted.convert("RGBA")
            converted.putalpha(alpha)

        info = dict(pil_img.info)
        info.pop("icc_profile", None)
        converted.info = info
        return converted, profile_name, warnings
    except Exception as exc:
        warnings.append(f"ICC profile conversion skipped ({profile_name or 'unknown'}): {exc}")
        return pil_img, profile_name, warnings
