"""Tests for modular image decoders, metadata, ICC, EXIF orientation, and error handling."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageCms, ImageOps

from prismview.core.color import _matrix_transform_params, convert_pil_to_srgb
from prismview.core.decoders.common import high_bit_grayscale_to_uint8
from prismview.core.decoders.hdr_dec import decode_radiance_rgbe_native
from prismview.core.metadata import format_dpi
from prismview.core.models import DecodeError, FormatSupportTier
from prismview.core.registry import decode_image
from prismview.core.transforms import qimage_to_pil

FORMAT_KEYS = [
    "jpeg",
    "png",
    "webp",
    "bmp",
    "tiff",
    "ico",
    "icns",
    "tga",
    "dds",
    "jp2",
    "ppm",
    "pgm",
    "pbm",
    "avif",
    "heic",
    "jxl",
    "gif",
    "apng",
    "svg",
    "svgz",
    "psd",
    "xcf",
    "exr",
    "hdr",
    "qoi",
    "pcx",
    "sgi",
    "xbm",
    "xpm",
]


@pytest.mark.parametrize("fmt_key", FORMAT_KEYS)
def test_decode_all_supported_formats(sample_images, fmt_key):
    decoded = decode_image(sample_images[fmt_key])
    assert len(decoded.frames) >= 1
    assert decoded.metadata.width > 0
    assert decoded.metadata.height > 0
    assert not decoded.primary_image.isNull()
    assert decoded.metadata.decoder_backend


def test_animated_gif_apng_and_webp_preserve_frames_and_durations(sample_images, tmp_path: Path):
    gif = decode_image(sample_images["gif"])
    assert gif.is_animated
    assert len(gif.frames) == 3
    assert gif.metadata.frame_count == 3
    assert [f.duration_ms for f in gif.frames] == [60, 60, 60]

    apng = decode_image(sample_images["apng"])
    assert apng.is_animated
    assert len(apng.frames) == 3
    assert apng.metadata.mime_type == "image/apng"
    assert [f.duration_ms for f in apng.frames] == [50, 50, 50]

    frames = [
        Image.new("RGBA", (16, 16), color)
        for color in [(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)]
    ]
    webp_path = tmp_path / "anim.webp"
    frames[0].save(
        webp_path,
        save_all=True,
        append_images=frames[1:],
        duration=[80, 120, 160],
        loop=0,
    )
    webp = decode_image(webp_path)
    assert webp.is_animated and len(webp.frames) == 3
    # Per-frame durations were previously read from the reused iterator frame.
    assert [f.duration_ms for f in webp.frames] == [80, 120, 160]
    assert webp.frames[0].image.pixelColor(2, 2).red() == 255
    assert webp.frames[1].image.pixelColor(2, 2).green() == 255
    assert webp.frames[2].image.pixelColor(2, 2).blue() == 255


def test_transparency_preserved(sample_images, tmp_path: Path):
    png = decode_image(sample_images["png"])
    assert png.metadata.has_alpha
    assert png.primary_image.hasAlphaChannel()

    svg = decode_image(sample_images["svg"])
    assert svg.metadata.has_alpha

    # Indexed PNG with a tRNS transparent palette entry
    pal = Image.new("P", (16, 16), 0)
    pal.putpalette([255, 0, 0, 0, 255, 0] + [0] * 762)
    for y in range(16):
        for x in range(8, 16):
            pal.putpixel((x, y), 1)
    pal_path = tmp_path / "palette.png"
    pal.save(pal_path, transparency=0)
    decoded = decode_image(pal_path)
    assert decoded.metadata.has_alpha
    assert decoded.primary_image.pixelColor(0, 0).alpha() == 0
    px = decoded.primary_image.pixelColor(10, 0)
    assert px.alpha() == 255 and px.green() == 255 and px.red() == 0


def test_exif_orientation_applied(sample_images):
    decoded = decode_image(sample_images["exif_rot6"])
    # 80x40 with Orientation=6 (90 CW) should decode as 40x80
    assert decoded.metadata.width == 40
    assert decoded.metadata.height == 80


def test_exif_orientation_all_eight_values_pixel_exact(tmp_path: Path):
    arr = np.zeros((2, 4, 3), dtype=np.uint8)
    arr[0, 0] = (255, 0, 0)
    arr[0, 1] = (0, 255, 0)
    arr[0, 2] = (0, 0, 255)
    arr[0, 3] = (255, 255, 0)
    arr[1, 0] = (0, 255, 255)
    arr[1, 1] = (255, 0, 255)
    arr[1, 2] = (128, 128, 128)
    arr[1, 3] = (255, 255, 255)
    base = Image.fromarray(arr)

    for orientation in range(1, 9):
        path = tmp_path / f"o{orientation}.jpg"
        exif = Image.Exif()
        exif[274] = orientation
        base.save(path, exif=exif, quality=100, subsampling=0)
        expected = np.asarray(ImageOps.exif_transpose(Image.open(path)).convert("RGB"))
        decoded = decode_image(path)
        got = np.asarray(qimage_to_pil(decoded.primary_image).convert("RGB"))
        assert got.shape == expected.shape, f"orientation {orientation}"
        assert np.array_equal(got, expected), f"orientation {orientation}"
        assert decoded.metadata.exif.get("Orientation") == str(orientation)


@pytest.mark.parametrize("fmt", ["HEIF", "AVIF", "JXL", "WEBP"])
@pytest.mark.parametrize("orientation,expected_size", [(3, (4, 2)), (6, (2, 4)), (8, (2, 4))])
def test_exif_orientation_nextgen_formats(tmp_path: Path, fmt: str, orientation: int, expected_size):
    base = Image.new("RGB", (4, 2), (120, 40, 200))
    path = tmp_path / f"o{orientation}.{fmt.lower()}"
    exif = Image.Exif()
    exif[274] = orientation
    if fmt == "JXL":
        base.save(path, format="JXL", exif=exif.tobytes())
    else:
        base.save(path, format=fmt, exif=exif, quality=90)
    decoded = decode_image(path)
    assert (decoded.metadata.width, decoded.metadata.height) == expected_size
    assert (decoded.primary_image.width(), decoded.primary_image.height()) == expected_size


def test_icc_profile_detected(sample_images):
    decoded = decode_image(sample_images["icc"])
    assert decoded.metadata.icc_profile_name is not None
    assert "sRGB" in decoded.metadata.icc_profile_name or "srgb" in decoded.metadata.icc_profile_name.lower()


@pytest.mark.parametrize(
    "profile_path",
    [
        Path("/usr/share/color/icc/colord/AdobeRGB1998.icc"),
        Path("/usr/share/color/icc/colord/SMPTE-C-RGB.icc"),
    ],
)
def test_icc_matrix_transform_matches_littlecms(profile_path: Path, tmp_path: Path):
    if not profile_path.exists():
        pytest.skip(f"system ICC profile not installed: {profile_path}")
    icc = profile_path.read_bytes()
    # Both profiles must use the fast NumPy matrix-shaper path.
    assert _matrix_transform_params(icc) is not None

    rng = np.random.default_rng(1234)
    arr = rng.integers(0, 256, (64, 64, 3), dtype=np.uint8)
    pil = Image.fromarray(arr, "RGB")
    pil.info["icc_profile"] = icc

    # Direct transform vs LittleCMS
    converted, name, warnings = convert_pil_to_srgb(pil)
    assert warnings == [] and name
    src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
    dst = ImageCms.createProfile("sRGB")
    ref = ImageCms.profileToProfile(pil, src, dst, outputMode="RGB")
    diff = np.abs(np.asarray(converted, dtype=np.int16) - np.asarray(ref, dtype=np.int16))
    assert diff.max() <= 1

    # End-to-end PNG decode uses the same color-managed result
    png_path = tmp_path / f"{profile_path.stem}.png"
    pil.save(png_path, icc_profile=icc)
    decoded = decode_image(png_path)
    assert decoded.metadata.icc_profile_name
    got = np.asarray(qimage_to_pil(decoded.primary_image).convert("RGB"), dtype=np.int16)
    assert np.abs(got - np.asarray(ref, dtype=np.int16)).max() <= 1


def test_srgb_profile_fast_skip():
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    pil = Image.new("RGB", (4, 4), (10, 20, 30))
    pil.info["icc_profile"] = icc
    converted, name, warnings = convert_pil_to_srgb(pil)
    assert converted is pil
    assert name and "srgb" in name.lower()
    assert warnings == []


def test_large_and_unusual_aspect_images(sample_images):
    wide = decode_image(sample_images["wide"])
    assert wide.metadata.width == 2400
    assert wide.metadata.height == 12

    large = decode_image(sample_images["large"])
    assert large.metadata.width == 5000
    assert large.metadata.height == 3500


def test_special_characters_in_filename(sample_images):
    decoded = decode_image(sample_images["special"])
    assert decoded.metadata.width == 64


def test_corrupted_empty_and_unsupported_fail_cleanly(sample_images):
    for bad_key in ("corrupt", "empty", "unsupported"):
        with pytest.raises(DecodeError) as exc_info:
            decode_image(sample_images[bad_key])
        assert exc_info.value.user_message


def test_truncated_and_malformed_files_raise_cleanly(sample_images, tmp_path: Path):
    for key in ("png", "jpeg", "webp", "heic", "avif", "jxl", "exr", "psd", "xcf", "gif"):
        data = sample_images[key].read_bytes()
        truncated = tmp_path / f"truncated_{sample_images[key].name}"
        truncated.write_bytes(data[: max(8, len(data) // 2)])
        with pytest.raises(DecodeError):
            decode_image(truncated)

    bad_svg = tmp_path / "bad.svg"
    bad_svg.write_text("<svg xmlns='http://www.w3.org/2000/svg'><g></svg>")
    with pytest.raises(DecodeError):
        decode_image(bad_svg)

    bad_svgz = tmp_path / "bad.svgz"
    bad_svgz.write_bytes(b"\x1f\x8bnot really gzip")
    with pytest.raises(DecodeError):
        decode_image(bad_svgz)


def test_svg_target_dimensions(sample_images, tmp_path: Path):
    svg_src = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}">'
        '<rect width="{w}" height="{h}" fill="#123456"/></svg>'
    )
    big = tmp_path / "big.svg"
    big.write_text(svg_src.format(w=4000, h=2000))
    full = decode_image(big)
    assert (full.metadata.width, full.metadata.height) == (2048, 1024)
    thumb = decode_image(big, thumbnail_hint=True)
    assert (thumb.metadata.width, thumb.metadata.height) == (512, 256)

    small = tmp_path / "small.svg"
    small.write_text(svg_src.format(w=120, h=80))
    full_small = decode_image(small)
    assert (full_small.metadata.width, full_small.metadata.height) == (1024, 683)
    thumb_small = decode_image(small, thumbnail_hint=True)
    assert (thumb_small.metadata.width, thumb_small.metadata.height) == (512, 341)


def test_16bit_grayscale_scaling_png_and_tiff(tmp_path: Path):
    arr = np.array([[0, 32768, 65535], [100, 200, 300]], dtype=np.uint16)
    for ext in ("png", "tiff"):
        path = tmp_path / f"gray16.{ext}"
        Image.fromarray(arr).save(path)
        decoded = decode_image(path)
        assert decoded.metadata.bit_depth == 16
        img = decoded.primary_image
        assert [img.pixelColor(x, 0).red() for x in range(3)] == [0, 128, 255]
        assert [img.pixelColor(x, 1).red() for x in range(3)] == [0, 0, 1]
        thumb = decode_image(path, thumbnail_hint=True)
        assert not thumb.primary_image.isNull()


def test_high_bit_grayscale_helper_values():
    u16 = np.array([[0, 32768, 65535]], dtype=np.uint16)
    assert high_bit_grayscale_to_uint8(Image.fromarray(u16)).tolist() == [[0, 128, 255]]
    flt = Image.fromarray(np.array([[0.0, 0.5, 1.0]], dtype=np.float32), mode="F")
    assert high_bit_grayscale_to_uint8(flt).tolist() == [[0, 128, 255]]
    i32 = Image.fromarray(np.array([[0, 5_000_000, 10_000_000]], dtype=np.int32), mode="I")
    assert high_bit_grayscale_to_uint8(i32).tolist() == [[0, 127, 255]]
    fmt = format_dpi((300.0, 300.0))
    assert fmt == "300 DPI"


def test_cmyk_jpeg_and_tiff_decode_to_srgb(tmp_path: Path):
    rgb = Image.new("RGB", (16, 16), (200, 50, 30))
    for ext in ("jpg", "tiff"):
        path = tmp_path / f"cmyk.{ext}"
        rgb.convert("CMYK").save(path)
        decoded = decode_image(path)
        assert decoded.metadata.color_space == "CMYK"
        assert (decoded.metadata.width, decoded.metadata.height) == (16, 16)
        got = decoded.primary_image.pixelColor(4, 4)
        assert abs(got.red() - 200) <= 12
        assert abs(got.green() - 50) <= 12
        assert abs(got.blue() - 30) <= 12


def test_dpi_and_exif_metadata_extraction(tmp_path: Path):
    path = tmp_path / "meta.jpg"
    img = Image.new("RGB", (32, 24), (80, 90, 100))
    exif = Image.Exif()
    exif[271] = "PrismCam"
    exif[274] = 1
    img.save(path, dpi=(300, 300), exif=exif)
    decoded = decode_image(path)
    assert decoded.metadata.dpi == (300.0, 300.0)
    assert decoded.metadata.exif.get("Make") == "PrismCam"
    assert format_dpi(decoded.metadata.dpi) == "300 DPI"


def _rgbe_pixel(r: int, g: int, b: int, e: int) -> bytes:
    return bytes((r, g, b, e))


def _expected_rgbe_rgb(rgbe: bytes) -> np.ndarray:
    r, g, b, e = rgbe
    scale = np.ldexp(1.0, e - 136) if e else 0.0
    return (np.array([r, g, b], dtype=np.float32) + 0.5) * scale


def test_native_radiance_hdr_flat_and_legacy_rle():
    header = b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 4\n"
    px = _rgbe_pixel(128, 64, 32, 129)
    # Flat scanline (width < 8 so no new-style RLE)
    flat = decode_radiance_rgbe_native(header + px * 4)
    assert flat.shape == (1, 4, 3)
    assert np.allclose(flat[0, 0], _expected_rgbe_rgb(px), atol=1e-5)

    # Legacy run-length marker 1,1,1,count
    legacy = decode_radiance_rgbe_native(header + px + bytes((1, 1, 1, 3)))
    assert legacy.shape == (1, 4, 3)
    assert np.allclose(legacy[0, 3], _expected_rgbe_rgb(px), atol=1e-5)


def test_native_radiance_hdr_new_rle_and_axis_orientation():
    row = np.array(
        [
            [10, 20, 30, 128],
            [40, 50, 60, 128],
            [70, 80, 90, 128],
            [100, 110, 120, 128],
            [130, 140, 150, 129],
            [160, 170, 180, 129],
            [190, 200, 210, 129],
            [220, 230, 240, 130],
        ],
        dtype=np.uint8,
    )
    scanline = bytes((2, 2, 0, 8))
    for ch in range(4):
        scanline += bytes((8,)) + row[:, ch].tobytes()
    blob = b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 8\n" + scanline
    arr = decode_radiance_rgbe_native(blob)
    assert arr.shape == (1, 8, 3)
    for x in range(8):
        assert np.allclose(arr[0, x], _expected_rgbe_rgb(row[x].tobytes()), atol=1e-5)

    # Axis orientation: +Y flips vertically, -X flips horizontally
    header = b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n"
    p1 = _rgbe_pixel(128, 0, 0, 129)
    p2 = _rgbe_pixel(0, 128, 0, 129)
    normal = decode_radiance_rgbe_native(header + b"-Y 2 +X 1\n" + p1 + p2)
    flipped_y = decode_radiance_rgbe_native(header + b"+Y 2 +X 1\n" + p1 + p2)
    assert np.allclose(normal[0, 0], _expected_rgbe_rgb(p1), atol=1e-5)
    assert np.allclose(flipped_y[0, 0], _expected_rgbe_rgb(p2), atol=1e-5)
    row_flat = header + b"-Y 1 +X 2\n" + p1 + p2
    flipped_x = decode_radiance_rgbe_native(row_flat.replace(b"+X 2", b"-X 2"))
    assert np.allclose(flipped_x[0, 0], _expected_rgbe_rgb(p2), atol=1e-5)


def test_hdr_decoder_uses_native_backend_and_rejects_corrupt(sample_images, tmp_path: Path):
    decoded = decode_image(sample_images["hdr"])
    assert decoded.metadata.format_name == "HDR"
    assert "native" in decoded.metadata.decoder_backend.lower()
    assert decoded.metadata.support_tier == FormatSupportTier.FULL
    assert any("tone-mapped" in w.lower() for w in decoded.metadata.warnings)

    bad = tmp_path / "bad.hdr"
    bad.write_bytes(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 4 +X 4\n\x02\x02\x00\x04")
    with pytest.raises(DecodeError):
        decode_image(bad)
    with pytest.raises(ValueError):
        decode_radiance_rgbe_native(b"not an hdr file")


def test_exr_metadata(sample_images):
    decoded = decode_image(sample_images["exr"])
    assert decoded.metadata.format_name == "EXR"
    assert decoded.metadata.decoder_backend == "OpenEXR"
    assert decoded.metadata.support_tier == FormatSupportTier.FULL
    assert any("tone-mapped" in w.lower() for w in decoded.metadata.warnings)
    assert (decoded.metadata.width, decoded.metadata.height) == (48, 32)


def test_real_raw_full_and_embedded_thumbnail_decode():
    raw_path = Path(__file__).parent / "data" / "RAW_KODAK_DC50_KDC.kdc"
    full = decode_image(raw_path)
    assert (full.metadata.width, full.metadata.height) == (768, 512)
    assert full.metadata.format_name == "RAW (KDC)"
    assert full.metadata.decoder_backend == "rawpy (LibRaw)"
    assert full.metadata.support_tier == FormatSupportTier.FULL
    assert full.metadata.bit_depth == 16
    assert "Kodak" in str(full.metadata.exif.get("Model", ""))

    thumb = decode_image(raw_path, thumbnail_hint=True)
    assert (thumb.metadata.width, thumb.metadata.height) == (96, 64)
    assert thumb.metadata.decoder_backend == "LibRaw embedded preview"
    assert thumb.metadata.support_tier == FormatSupportTier.FULL
    assert thumb.metadata.warnings == []


def test_real_gimp_rle_xcf_layers_and_corrupt_xcf(tmp_path: Path):
    xcf_path = Path(__file__).parent / "data" / "xcf_rle_layers.xcf"
    decoded = decode_image(xcf_path)
    meta = decoded.metadata
    assert (meta.width, meta.height) == (130, 90)
    assert meta.format_name == "XCF"
    assert meta.decoder_backend == "PrismView Native XCF"
    assert meta.support_tier == FormatSupportTier.PARTIAL
    assert meta.exif["Layers"] == "2"
    assert meta.has_alpha is False
    assert meta.warnings == []
    img = decoded.primary_image
    # Background white; 60%-opacity red foreground layer offset to (15, 5), 100x80
    assert img.pixelColor(5, 5).getRgb()[:3] == (255, 255, 255)
    assert img.pixelColor(120, 85).getRgb()[:3] == (255, 255, 255)
    blended = img.pixelColor(20, 20).getRgb()[:3]
    assert all(abs(a - b) <= 1 for a, b in zip(blended, (255, 102, 102)))
    assert img.pixelColor(114, 84).getRgb()[:3] == blended

    # Patch the first layer PROP_MODE (property 7) to Multiply and verify warning.
    import struct

    data = bytearray(xcf_path.read_bytes())
    width, height, _ = struct.unpack_from(">III", data, 14)
    pos = 26
    while True:
        pt, pl = struct.unpack_from(">II", data, pos)
        pos += 8
        if pt == 0:
            break
        pos += pl
    layer_off = struct.unpack_from(">I", data, pos)[0]
    lpos = layer_off + 12
    n = struct.unpack_from(">I", data, lpos)[0]
    lpos += 4 + n
    mode_pos = None
    while True:
        pt, pl = struct.unpack_from(">II", data, lpos)
        lpos += 8
        if pt == 0:
            break
        if pt == 7:
            mode_pos = lpos
        lpos += pl
    assert mode_pos is not None
    struct.pack_into(">I", data, mode_pos, 3)
    modified = tmp_path / "multiply_mode.xcf"
    modified.write_bytes(bytes(data))
    warned = decode_image(modified)
    assert any("blend mode 3" in w for w in warned.metadata.warnings)

    # Truncated XCF must fail cleanly
    broken = tmp_path / "broken.xcf"
    broken.write_bytes(xcf_path.read_bytes()[:150])
    with pytest.raises(DecodeError):
        decode_image(broken)
