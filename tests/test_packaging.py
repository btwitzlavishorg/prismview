"""Tests for Linux integration files, user install scripts, and built packages."""

from __future__ import annotations

import configparser
import os
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LINUX_DIR = ROOT / "packaging" / "linux"


def test_shell_scripts_syntax():
    scripts = [
        ROOT / "bin" / "prismview",
        ROOT / "packaging" / "build-runtime.sh",
        ROOT / "packaging" / "deb" / "build-deb.sh",
        ROOT / "packaging" / "appimage" / "build-appimage.sh",
        LINUX_DIR / "install-user.sh",
        LINUX_DIR / "uninstall-user.sh",
    ]
    for script in scripts:
        assert script.exists(), script
        assert os.access(script, os.X_OK), f"not executable: {script}"
        res = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
        assert res.returncode == 0, f"{script}: {res.stderr}"


def test_desktop_entry_and_mime_xml_are_valid():
    desktop = LINUX_DIR / "io.github.prismview.PrismView.desktop"
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(desktop, encoding="utf-8")
    entry = parser["Desktop Entry"]
    assert entry["Type"] == "Application"
    assert entry["Exec"] == "prismview %U"
    assert entry["Icon"] == "prismview"
    assert entry["Terminal"] == "false"
    mimes = set(entry["MimeType"].split(";")) - {""}
    for required in (
        "image/jpeg", "image/png", "image/webp", "image/gif", "image/tiff",
        "image/svg+xml", "image/avif", "image/heic", "image/jxl", "image/x-dcraw",
        "image/x-adobe-dng", "image/vnd.adobe.photoshop", "image/x-xcf",
        "image/vnd.radiance", "image/x-exr",
    ):
        assert required in mimes, required
    if shutil.which("desktop-file-validate"):
        res = subprocess.run(
            ["desktop-file-validate", str(desktop)], capture_output=True, text=True
        )
        assert res.returncode == 0, res.stdout + res.stderr

    mime_xml = LINUX_DIR / "io.github.prismview.PrismView.mime.xml"
    tree = ET.parse(mime_xml)
    ns = {"m": "http://www.freedesktop.org/standards/shared-mime-info"}
    types = {el.attrib["type"] for el in tree.getroot().findall("m:mime-type", ns)}
    assert {
        "image/apng", "image/heic", "image/jxl",
        "image/vnd.radiance", "image/x-canon-cr3", "image/x-pentax-pef",
    } <= types

    icon = LINUX_DIR / "prismview.svg"
    assert "<svg" in icon.read_text(encoding="utf-8")

    png_icon = LINUX_DIR / "prismview-256.png"
    png_bytes = png_icon.read_bytes()
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack_from(">II", png_bytes, 16) == (256, 256)

    appdata = LINUX_DIR / "io.github.prismview.PrismView.appdata.xml"
    appstream_tree = ET.parse(appdata)
    assert appstream_tree.getroot().tag == "component"
    assert appstream_tree.getroot().findtext("id") == "io.github.prismview.PrismView"
    assert appstream_tree.getroot().findtext("launchable") == "io.github.prismview.PrismView.desktop"
    if shutil.which("appstreamcli"):
        res = subprocess.run(
            ["appstreamcli", "validate", "--no-net", str(appdata)],
            capture_output=True, text=True,
        )
        assert res.returncode == 0, res.stdout + res.stderr


def test_install_and_uninstall_user_scripts(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    env = dict(os.environ)
    env["HOME"] = str(home)
    env.pop("XDG_DATA_HOME", None)
    env.pop("XDG_CONFIG_HOME", None)

    install = subprocess.run(
        ["bash", str(LINUX_DIR / "install-user.sh")],
        capture_output=True, text=True, env=env, timeout=60,
    )
    assert install.returncode == 0, install.stderr
    link = home / ".local" / "bin" / "prismview"
    desktop = home / ".local" / "share" / "applications" / "io.github.prismview.PrismView.desktop"
    icon = home / ".local" / "share" / "icons" / "hicolor" / "scalable" / "apps" / "prismview.svg"
    png = home / ".local" / "share" / "icons" / "hicolor" / "256x256" / "apps" / "prismview.png"
    appdata = home / ".local" / "share" / "metainfo" / "io.github.prismview.PrismView.appdata.xml"
    mime = home / ".local" / "share" / "mime" / "packages" / "io.github.prismview.PrismView.mime.xml"
    assert link.is_symlink() and link.resolve() == (ROOT / "bin" / "prismview").resolve()
    assert desktop.is_file() and icon.is_file() and png.is_file() and appdata.is_file() and mime.is_file()

    uninstall = subprocess.run(
        ["bash", str(LINUX_DIR / "uninstall-user.sh")],
        capture_output=True, text=True, env=env, timeout=60,
    )
    assert uninstall.returncode == 0, uninstall.stderr
    assert not link.exists() and not link.is_symlink()
    assert not desktop.exists() and not icon.exists() and not png.exists() and not appdata.exists() and not mime.exists()


def test_vendored_runtime_support_files():
    vendor = ROOT / "packaging" / "vendor"
    lib = vendor / "libxcb-cursor.so.0.0.0"
    assert lib.is_file() and lib.stat().st_size > 1000
    assert (vendor / "libxcb-cursor.so.0").exists()
    assert (vendor / "libxcb-cursor.COPYRIGHT").is_file()


def test_built_package_artifacts_if_present():
    deb = ROOT / "dist" / "prismview_1.0.0_amd64.deb"
    appimage = ROOT / "dist" / "PrismView-x86_64.AppImage"
    if deb.exists():
        if shutil.which("dpkg-deb"):
            info = subprocess.run(["dpkg-deb", "--info", str(deb)], capture_output=True, text=True)
            assert info.returncode == 0, info.stderr
            assert "Package: prismview" in info.stdout
            assert "Version: 1.0.0" in info.stdout
            contents = subprocess.run(["dpkg-deb", "--contents", str(deb)], capture_output=True, text=True)
            assert contents.returncode == 0, contents.stderr
            for needle in (
                "./opt/prismview/bin/prismview",
                "./usr/bin/prismview",
                "./usr/share/applications/io.github.prismview.PrismView.desktop",
                "./usr/share/metainfo/io.github.prismview.PrismView.appdata.xml",
                "./usr/share/mime/packages/io.github.prismview.PrismView.mime.xml",
                "./usr/share/icons/hicolor/scalable/apps/prismview.svg",
                "./usr/share/icons/hicolor/256x256/apps/prismview.png",
            ):
                assert needle in contents.stdout, needle
    if appimage.exists():
        data = appimage.read_bytes()[:4]
        assert data == b"\x7fELF"
        assert appimage.stat().st_size > 10_000_000
        assert os.access(appimage, os.X_OK)
