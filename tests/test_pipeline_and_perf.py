"""Tests for CLI/URI parsing, directory scanning, caching, transforms, conversion, and performance."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtGui import QColor, QImage

from prismview.app import _parse_input_arg, build_arg_parser
from prismview.core.cache import DecodedImageCache, ThumbnailCache
from prismview.core.converter import EXPORT_FORMATS, run_batch_convert, save_qimage
from prismview.core.decoders.raw_dec import RAWPY_AVAILABLE
from prismview.core.directory import DirectoryEntry, SortField, filter_and_sort, scan_directory
from prismview.core.models import DecodeError
from prismview.core.registry import decode_image
from prismview.core.settings import SettingsManager
from prismview.core.transforms import (
    adjust_bcs_qimage,
    crop_qimage,
    flip_qimage,
    qimage_to_pil,
    resize_qimage,
    rotate_qimage,
)

ROOT = Path(__file__).resolve().parents[1]


def test_raw_decoder_available_and_handles_invalid(tmp_path: Path):
    assert RAWPY_AVAILABLE is True
    bad_raw = tmp_path / "broken.cr2"
    bad_raw.write_bytes(b"II*\x00broken_raw_data")
    with pytest.raises(DecodeError):
        decode_image(bad_raw)


def test_large_directory_scan_and_sort_performance(tmp_path: Path):
    # Create 2000 lightweight image files
    for i in range(2000):
        (tmp_path / f"img_{i:04d}.jpg").write_bytes(b"\xff\xd8\xff\xd9")
    (tmp_path / "notes.txt").write_text("not an image")
    (tmp_path / "subdir").mkdir()

    t0 = time.perf_counter()
    entries = scan_directory(tmp_path)
    elapsed = time.perf_counter() - t0
    assert len(entries) == 2000
    assert elapsed < 1.0  # Must scan 2000 files well under 1 second

    sorted_desc = filter_and_sort(entries, query="img_19", sort_by=SortField.NAME, descending=True)
    assert len(sorted_desc) == 100
    assert sorted_desc[0].name == "img_1999.jpg"

    # Natural numeric ordering
    asc = filter_and_sort(entries, sort_by=SortField.NAME)[:12]
    assert [e.name for e in asc] == [f"img_{i:04d}.jpg" for i in range(12)]


def test_filter_and_sort_all_fields_and_query():
    entries = [
        DirectoryEntry(Path("/x/b10.png"), "b10.png", "PNG", 300, 30.0),
        DirectoryEntry(Path("/x/a2.jpg"), "a2.jpg", "JPG", 100, 10.0),
        DirectoryEntry(Path("/x/a10.jpg"), "a10.jpg", "JPG", 200, 20.0),
        DirectoryEntry(Path("/x/c1.gif"), "c1.gif", "GIF", 200, 5.0),
    ]
    assert [e.name for e in filter_and_sort(entries, sort_by=SortField.NAME)] == [
        "a2.jpg", "a10.jpg", "b10.png", "c1.gif",
    ]
    assert [e.name for e in filter_and_sort(entries, sort_by=SortField.SIZE)] == [
        "a2.jpg", "a10.jpg", "c1.gif", "b10.png",
    ]
    assert [e.name for e in filter_and_sort(entries, sort_by=SortField.DATE, descending=True)] == [
        "b10.png", "a10.jpg", "a2.jpg", "c1.gif",
    ]
    assert [e.name for e in filter_and_sort(entries, sort_by=SortField.FORMAT)] == [
        "c1.gif", "a2.jpg", "a10.jpg", "b10.png",
    ]
    assert [e.name for e in filter_and_sort(entries, query="jpg")] == ["a2.jpg", "a10.jpg"]
    assert [e.name for e in filter_and_sort(entries, query="gif")] == ["c1.gif"]
    assert filter_and_sort(entries, query="missing") == []
    assert scan_directory(Path("/definitely/not/a/directory")) == []


def test_lru_cache_eviction_reorder_invalidate_and_oversize(sample_images):
    decoded = decode_image(sample_images["png"])
    img_bytes = decoded.primary_image.sizeInBytes()
    cache = DecodedImageCache(max_bytes=img_bytes * 2 + 1024)
    p1, p2, p3 = sample_images["png"], sample_images["jpeg"], sample_images["webp"]
    d1, d2, d3 = decoded, decode_image(p2), decode_image(p3)

    cache.put(p1, 1.0, d1)
    cache.put(p2, 1.0, d2)
    assert cache.get(p1, 1.0) is d1  # promote p1
    cache.put(p3, 1.0, d3)
    assert cache.get(p2, 1.0) is None  # least recently used evicted
    assert cache.get(p1, 1.0) is d1
    assert cache.get(p3, 1.0) is d3

    # mtime is part of the key
    assert cache.get(p1, 2.0) is None
    cache.invalidate(p1)
    assert cache.get(p1, 1.0) is None
    cache.clear()
    assert cache.get(p3, 1.0) is None

    tiny = DecodedImageCache(max_bytes=1)
    tiny.put(p1, 1.0, d1)
    assert tiny.get(p1, 1.0) is None


def test_thumbnail_cache_disk_roundtrip_and_mtime_invalidation(sample_images, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg_cache"))
    tcache = ThumbnailCache(thumb_size=128)
    p = sample_images["jpeg"]
    decoded = decode_image(p)
    thumb = tcache.put_from_image(p, 123.0, decoded.primary_image)
    assert not thumb.isNull()
    assert max(thumb.width(), thumb.height()) <= 128

    # New ThumbnailCache instance should load from disk cache and reuse in memory
    tcache2 = ThumbnailCache(thumb_size=128)
    loaded = tcache2.get(p, 123.0)
    assert loaded is not None
    assert not loaded.isNull()
    assert tcache2.get(p, 123.0) is loaded  # second call served from memory
    assert tcache2.get(p, 124.0) is None  # changed mtime invalidates


def test_transforms_accuracy(sample_images):
    decoded = decode_image(sample_images["jpeg"])
    img = decoded.primary_image
    w, h = img.width(), img.height()

    rot = rotate_qimage(img, 90)
    assert rot.width() == h and rot.height() == w

    flipped = flip_qimage(img, horizontal=True, vertical=True)
    assert flipped.width() == w and flipped.height() == h

    cropped = crop_qimage(img, 10, 10, 20, 15)
    assert cropped.width() == 20 and cropped.height() == 15
    # Out-of-bounds crop is clamped to valid pixels
    clamped = crop_qimage(img, w + 100, h + 100, 50, 50)
    assert clamped.width() == 1 and clamped.height() == 1
    clamped2 = crop_qimage(img, w - 5, h - 4, 999, 999)
    assert clamped2.width() == 5 and clamped2.height() == 4

    resized = resize_qimage(img, 128, 128, keep_aspect=False)
    assert resized.width() == 128 and resized.height() == 128
    kept = resize_qimage(img, 128, 128, keep_aspect=True)
    assert kept.width() == 128 and kept.height() == 96

    adj = adjust_bcs_qimage(img, brightness=1.2, contrast=1.1, saturation=0.8)
    assert adj.width() == w and adj.height() == h
    neutral = adjust_bcs_qimage(img, brightness=1.0, contrast=1.0, saturation=1.0)
    assert neutral is img


def test_flip_and_rotate_pixel_semantics():
    img = QImage(2, 1, QImage.Format.Format_RGB32)
    img.setPixelColor(0, 0, QColor(255, 0, 0))
    img.setPixelColor(1, 0, QColor(0, 0, 255))
    flipped = flip_qimage(img, horizontal=True)
    assert flipped.pixelColor(0, 0).blue() == 255
    assert flipped.pixelColor(1, 0).red() == 255
    rotated = rotate_qimage(img, 90)
    assert (rotated.width(), rotated.height()) == (1, 2)


def test_save_as_exports_all_advertised_formats(sample_images, tmp_path: Path):
    rgba = decode_image(sample_images["png"]).primary_image  # 64x48 with alpha
    for label, ext in EXPORT_FORMATS.items():
        out = tmp_path / f"export{ext}"
        save_qimage(rgba, out, quality=85)
        assert out.exists() and out.stat().st_size > 0, label
        decoded = decode_image(out)
        assert decoded.primary_image.width() > 0 and decoded.primary_image.height() > 0

    # Alpha is flattened onto white for JPEG
    transparent = QImage(8, 8, QImage.Format.Format_RGBA8888)
    transparent.fill(QColor(255, 0, 0, 0))
    jpg = tmp_path / "white.jpg"
    save_qimage(transparent, jpg, quality=100)
    decoded = decode_image(jpg)
    px = decoded.primary_image.pixelColor(2, 2)
    assert px.red() > 240 and px.green() > 240 and px.blue() > 240


def test_save_and_batch_convert(sample_images, tmp_path: Path):
    out_dir = tmp_path / "batch_out"
    progress: list[tuple[int, int, str]] = []
    res = run_batch_convert(
        [sample_images["png"], sample_images["jpeg"]],
        out_dir,
        ".webp",
        quality=85,
        resize_width=32,
        resize_height=32,
        keep_aspect=False,
        on_progress=lambda i, n, p: progress.append((i, n, p.name)),
    )
    assert res.succeeded == 2
    assert len(res.failed) == 0
    assert progress and progress[0][0] == 1 and progress[-1][1] == 2
    assert (out_dir / "sample.webp").exists()

    # Verify saved output is readable
    re_decoded = decode_image(out_dir / "sample.webp")
    assert re_decoded.metadata.width == 32
    assert re_decoded.metadata.height == 32

    # Extension without leading dot, keep aspect, and failure recording
    out2 = tmp_path / "batch_out2"
    res2 = run_batch_convert(
        [sample_images["png"], sample_images["corrupt"], Path("/missing/file.png")],
        out2,
        "jpg",
        quality=80,
        resize_width=40,
        resize_height=40,
        keep_aspect=True,
    )
    assert res2.succeeded == 1
    assert len(res2.failed) == 2
    assert (out2 / "sample.jpg").exists()
    out_img = decode_image(out2 / "sample.jpg").primary_image
    assert max(out_img.width(), out_img.height()) == 40


def test_cli_arg_parser_and_uri_paths(tmp_path: Path):
    parser = build_arg_parser()
    args = parser.parse_args(["a.png", "b.jpg", "--fullscreen", "--slideshow"])
    assert args.paths == ["a.png", "b.jpg"]
    assert args.fullscreen and args.slideshow
    defaults = parser.parse_args([])
    assert defaults.paths == [] and not defaults.fullscreen and not defaults.slideshow

    special = tmp_path / "my photo #1 & café.png"
    uri = special.as_uri()
    assert _parse_input_arg(uri) == special
    assert _parse_input_arg(str(special)) == special
    assert _parse_input_arg("relative dir/photo (2).jpg") == Path("relative dir/photo (2).jpg")
    assert _parse_input_arg("file:///tmp/hello%20world.png") == Path("/tmp/hello world.png")


def test_launcher_cli_version_help_and_uri_smoke(tmp_path: Path):
    launcher = ROOT / "bin" / "prismview"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    version = subprocess.run([str(launcher), "--version"], capture_output=True, text=True, timeout=30, env=env)
    assert version.returncode == 0
    assert "1.0.0" in version.stdout
    help_res = subprocess.run([str(launcher), "--help"], capture_output=True, text=True, timeout=30, env=env)
    assert help_res.returncode == 0
    assert "--fullscreen" in help_res.stdout and "--slideshow" in help_res.stdout

    # Passing a percent-encoded file URI must not crash startup; terminate after launch.
    img = tmp_path / "uri image #1.png"
    Image.new("RGB", (16, 16), (1, 2, 3)).save(img)
    proc = subprocess.Popen(
        [str(launcher), img.as_uri()],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        time.sleep(0.8)
        assert proc.poll() is None, proc.stderr.read().decode(errors="replace")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_settings_manager_persistence_recent_and_favorites(tmp_path: Path):
    cfg = tmp_path / "settings.json"
    mgr = SettingsManager(config_path=cfg)
    assert mgr.settings.theme == "dark"
    mgr.settings.theme = "light"
    mgr.settings.sort_by = "date"
    mgr.settings.sort_descending = True
    mgr.save()

    reloaded = SettingsManager(config_path=cfg)
    assert reloaded.settings.theme == "light"
    assert reloaded.settings.sort_by == "date"
    assert reloaded.settings.sort_descending is True

    for i in range(25):
        img = tmp_path / f"f{i}.png"
        img.write_bytes(b"x")
        reloaded.add_recent(img)
    reloaded.add_recent(tmp_path / "f24.png")  # duplicate promoted, not repeated
    assert len(reloaded.settings.recent_files) == 20
    assert reloaded.settings.recent_files[0] == str((tmp_path / "f24.png").resolve())
    assert reloaded.settings.recent_files.count(str((tmp_path / "f24.png").resolve())) == 1

    target = tmp_path / "fav.png"
    target.write_bytes(b"x")
    assert reloaded.toggle_favorite(target) is True
    assert reloaded.is_favorite(target)
    assert reloaded.toggle_favorite(target) is False
    assert not reloaded.is_favorite(target)

    cfg.write_text("{ this is not json")
    fallback = SettingsManager(config_path=cfg)
    assert fallback.settings.theme == "dark"


def test_large_image_and_thumbnail_decode_performance(sample_images):
    large = sample_images["large"]
    t0 = time.perf_counter()
    decoded = decode_image(large)
    full_elapsed = time.perf_counter() - t0
    assert (decoded.metadata.width, decoded.metadata.height) == (5000, 3500)
    assert full_elapsed < 8.0

    t0 = time.perf_counter()
    thumb = decode_image(large, thumbnail_hint=True)
    thumb_elapsed = time.perf_counter() - t0
    assert max(thumb.metadata.width, thumb.metadata.height) <= 512
    assert thumb.metadata.width > thumb.metadata.height
    assert thumb_elapsed < 2.0
    assert thumb_elapsed < full_elapsed
