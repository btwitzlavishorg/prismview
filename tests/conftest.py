"""Pytest fixtures generating real image files across formats and edge cases."""

from __future__ import annotations

import gzip
import struct
from pathlib import Path

import imagecodecs
import numpy as np
import OpenEXR
import pillow_heif
import pillow_jxl  # noqa: F401  registers the JXL Pillow plugin
import pytest
from PIL import Image, ImageCms

pillow_heif.register_heif_opener()


@pytest.fixture(autouse=True)
def _isolated_xdg_dirs(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):
    """Keep settings and thumbnail caches out of the developer's real profile."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path_factory.mktemp("xdg_config")))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path_factory.mktemp("xdg_cache")))


def _make_minimal_dds(path: Path, w: int = 32, h: int = 32) -> None:
    """Write a valid uncompressed 32-bit BGRA DDS file."""
    # DDS_HEADER (124 bytes) + 4-byte magic 'DDS '
    header = bytearray(124)
    struct.pack_into("<I", header, 0, 124)  # dwSize
    struct.pack_into("<I", header, 4, 0x1 | 0x2 | 0x4 | 0x1000 | 0x8)  # flags
    struct.pack_into("<I", header, 8, h)
    struct.pack_into("<I", header, 12, w)
    struct.pack_into("<I", header, 16, w * 4)  # pitch
    # DDS_PIXELFORMAT at offset 72 (32 bytes)
    struct.pack_into("<I", header, 72, 32)
    struct.pack_into("<I", header, 76, 0x41)  # DDPF_RGB | DDPF_ALPHAPIXELS
    struct.pack_into("<I", header, 84, 32)    # dwRGBBitCount
    struct.pack_into("<IIII", header, 88, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
    struct.pack_into("<I", header, 104, 0x1000)  # DDSCAPS_TEXTURE
    pixels = np.zeros((h, w, 4), dtype=np.uint8)
    pixels[..., 0] = 255  # B
    pixels[..., 2] = 128  # R
    pixels[..., 3] = 200  # A
    path.write_bytes(b"DDS " + bytes(header) + pixels.tobytes())


def _make_minimal_psd(path: Path, w: int = 32, h: int = 32) -> None:
    """Write a valid flattened 8-bit RGB PSD file."""
    # Header (26 bytes)
    hdr = struct.pack(">4sH6sHIIHH", b"8BPS", 1, b"\x00" * 6, 3, h, w, 8, 3)
    # Color mode data (4), Image resources (4), Layer & mask info (4)
    empty_sections = struct.pack(">III", 0, 0, 0)
    # Image data: compression=0 (raw), then planar R, G, B
    plane_r = bytes([220] * (w * h))
    plane_g = bytes([80] * (w * h))
    plane_b = bytes([40] * (w * h))
    img_data = struct.pack(">H", 0) + plane_r + plane_g + plane_b
    path.write_bytes(hdr + empty_sections + img_data)


def _make_minimal_xcf(path: Path, w: int = 16, h: int = 16) -> None:
    """Write a valid uncompressed 8-bit RGBA GIMP XCF v001 file."""
    buf = bytearray()
    buf.extend(b"gimp xcf file\x00")
    buf.extend(struct.pack(">III", w, h, 0))  # RGB
    buf.extend(struct.pack(">II", 0, 0))      # PROP_END

    layer_ptr_pos = len(buf)
    buf.extend(struct.pack(">II", 0, 0))      # layer ptr placeholder + null terminator

    # Layer header
    layer_off = len(buf)
    struct.pack_into(">I", buf, layer_ptr_pos, layer_off)
    buf.extend(struct.pack(">III", w, h, 1))  # RGBA_IMAGE
    buf.extend(struct.pack(">I", 6) + b"Layer\x00")
    buf.extend(struct.pack(">II", 0, 0))      # PROP_END
    hier_ptr_pos = len(buf)
    buf.extend(struct.pack(">II", 0, 0))      # hierarchy ptr + mask ptr (0)

    hier_off = len(buf)
    struct.pack_into(">I", buf, hier_ptr_pos, hier_off)
    buf.extend(struct.pack(">III", w, h, 4))  # bpp=4
    lvl_ptr_pos = len(buf)
    buf.extend(struct.pack(">II", 0, 0))      # level ptr + null

    lvl_off = len(buf)
    struct.pack_into(">I", buf, lvl_ptr_pos, lvl_off)
    buf.extend(struct.pack(">II", w, h))
    tile_ptr_pos = len(buf)
    buf.extend(struct.pack(">II", 0, 0))      # tile ptr + null

    tile_off = len(buf)
    struct.pack_into(">I", buf, tile_ptr_pos, tile_off)
    # Set compression=0 in image properties? Actually default is 1 (RLE), so let's patch PROP_COMPRESSION=0!
    # Re-write with PROP_COMPRESSION=0 cleanly:
    out = bytearray()
    out.extend(b"gimp xcf file\x00")
    out.extend(struct.pack(">III", w, h, 0))
    out.extend(struct.pack(">II", 17, 1) + b"\x00")  # PROP_COMPRESSION = 0 (None)
    out.extend(struct.pack(">II", 0, 0))             # PROP_END

    l_ptr_pos = len(out)
    out.extend(struct.pack(">II", 0, 0))
    l_off = len(out)
    struct.pack_into(">I", out, l_ptr_pos, l_off)
    out.extend(struct.pack(">III", w, h, 1))
    out.extend(struct.pack(">I", 6) + b"Layer\x00")
    out.extend(struct.pack(">II", 0, 0))
    h_ptr_pos = len(out)
    out.extend(struct.pack(">II", 0, 0))
    h_off = len(out)
    struct.pack_into(">I", out, h_ptr_pos, h_off)
    out.extend(struct.pack(">III", w, h, 4))
    lv_ptr_pos = len(out)
    out.extend(struct.pack(">II", 0, 0))
    lv_off = len(out)
    struct.pack_into(">I", out, lv_ptr_pos, lv_off)
    out.extend(struct.pack(">II", w, h))
    t_ptr_pos = len(out)
    out.extend(struct.pack(">II", 0, 0))
    t_off = len(out)
    struct.pack_into(">I", out, t_ptr_pos, t_off)
    pixels = bytes([60, 180, 240, 255] * (w * h))
    out.extend(pixels)
    path.write_bytes(bytes(out))


@pytest.fixture(scope="session")
def sample_images(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Generate a comprehensive set of real test image files."""
    d = tmp_path_factory.mktemp("prismview_fixtures")
    files: dict[str, Path] = {}

    rgb = Image.new("RGB", (64, 48), (40, 140, 220))
    rgba = Image.new("RGBA", (64, 48), (220, 60, 120, 180))

    # Standard Pillow formats
    for key, fname, img, kwargs in [
        ("jpeg", "sample.jpg", rgb, {"quality": 90}),
        ("png", "sample.png", rgba, {}),
        ("webp", "sample.webp", rgba, {"quality": 90}),
        ("bmp", "sample.bmp", rgb, {}),
        ("tiff", "sample.tiff", rgb, {}),
        ("ico", "sample.ico", rgba.resize((32, 32)), {}),
        ("icns", "sample.icns", rgba.resize((32, 32)), {}),
        ("tga", "sample.tga", rgba, {}),
        ("jp2", "sample.jp2", rgb, {}),
        ("ppm", "sample.ppm", rgb, {}),
        ("pgm", "sample.pgm", rgb.convert("L"), {}),
        ("pbm", "sample.pbm", rgb.convert("1"), {}),
        ("avif", "sample.avif", rgb, {"quality": 80}),
        ("heic", "sample.heic", rgb, {"quality": 80}),
        ("jxl", "sample.jxl", rgb, {"quality": 80}),
        ("qoi", "sample.qoi", rgb, {}),
        ("pcx", "sample.pcx", rgb, {}),
        ("sgi", "sample.sgi", rgb, {}),
    ]:
        p = d / fname
        img.save(p, **kwargs)
        files[key] = p

    # XBM / XPM (XPM is read-only in Pillow, so write it directly)
    xbm_p = d / "sample.xbm"
    Image.new("1", (32, 24), 1).save(xbm_p)
    files["xbm"] = xbm_p

    xpm_rows = ["a" * 16] + ["a" + "b" * 14 + "a" for _ in range(14)] + ["a" * 16]
    xpm_text = (
        "/* XPM */\nstatic char * sample_xpm[] = {\n"
        '"16 16 2 1",\n"a c #ff0000",\n"b c #00ff00",\n'
        + ",\n".join(f'"{row}"' for row in xpm_rows)
        + "\n};\n"
    )
    xpm_p = d / "sample.xpm"
    xpm_p.write_text(xpm_text)
    files["xpm"] = xpm_p

    # Animated GIF & APNG
    frames = [
        Image.new("RGBA", (32, 32), (255, 0, 0, 255)),
        Image.new("RGBA", (32, 32), (0, 255, 0, 255)),
        Image.new("RGBA", (32, 32), (0, 0, 255, 255)),
    ]
    gif_p = d / "anim.gif"
    frames[0].save(gif_p, save_all=True, append_images=frames[1:], duration=60, loop=0)
    files["gif"] = gif_p

    apng_p = d / "anim.apng"
    frames[0].save(apng_p, format="PNG", save_all=True, append_images=frames[1:], duration=50, loop=0)
    files["apng"] = apng_p

    # SVG & SVGZ
    svg_bytes = b'<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80"><rect width="120" height="80" fill="#38bdf8"/><circle cx="60" cy="40" r="24" fill="#fff"/></svg>'
    svg_p = d / "vector.svg"
    svg_p.write_bytes(svg_bytes)
    files["svg"] = svg_p

    svgz_p = d / "vector.svgz"
    svgz_p.write_bytes(gzip.compress(svg_bytes))
    files["svgz"] = svgz_p

    # DDS, PSD, XCF
    dds_p = d / "tex.dds"
    _make_minimal_dds(dds_p)
    files["dds"] = dds_p

    psd_p = d / "comp.psd"
    _make_minimal_psd(psd_p)
    files["psd"] = psd_p

    xcf_p = d / "art.xcf"
    _make_minimal_xcf(xcf_p)
    files["xcf"] = xcf_p

    # EXR & HDR (real OpenEXR half-float file and Radiance RGBE file)
    hdr_arr = np.ones((32, 48, 3), dtype=np.float16) * 1.5
    exr_p = d / "hdr.exr"
    with OpenEXR.File(
        {"compression": OpenEXR.ZIP_COMPRESSION, "type": OpenEXR.scanlineimage},
        {"RGB": hdr_arr},
    ) as exr_file:
        exr_file.write(str(exr_p))
    files["exr"] = exr_p

    hdr_p = d / "env.hdr"
    hdr_rgbe = imagecodecs.rgbe_encode(np.asarray(hdr_arr, dtype=np.float32))
    hdr_p.write_bytes(hdr_rgbe)
    files["hdr"] = hdr_p

    # Edge cases: EXIF orientation=6 (90 CW -> 80x40 becomes 40x80)
    orient_img = Image.new("RGB", (80, 40), (10, 200, 100))
    exif = Image.Exif()
    exif[274] = 6  # Orientation
    exif_p = d / "exif_rot6.jpg"
    orient_img.save(exif_p, exif=exif)
    files["exif_rot6"] = exif_p

    # Embedded ICC profile
    srgb_prof = ImageCms.createProfile("sRGB")
    icc_bytes = ImageCms.ImageCmsProfile(srgb_prof).tobytes()
    icc_p = d / "icc.png"
    rgb.save(icc_p, icc_profile=icc_bytes)
    files["icc"] = icc_p

    # Unusual aspect ratios & large image
    wide_p = d / "wide.png"
    Image.new("RGB", (2400, 12), (255, 128, 0)).save(wide_p)
    files["wide"] = wide_p

    large_p = d / "large.jpg"
    Image.new("RGB", (5000, 3500), (30, 90, 160)).save(large_p, quality=75)
    files["large"] = large_p

    # Spaces & special characters in path
    special_p = d / "my photo (1) #test & demo.png"
    rgba.save(special_p)
    files["special"] = special_p

    # Corrupted, empty, and unsupported files
    corrupt_p = d / "corrupt.jpg"
    corrupt_p.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00")
    files["corrupt"] = corrupt_p

    empty_p = d / "empty.png"
    empty_p.write_bytes(b"")
    files["empty"] = empty_p

    unsup_p = d / "not_an_image.xyz"
    unsup_p.write_bytes(b"random binary payload 1234567890")
    files["unsupported"] = unsup_p

    return files
