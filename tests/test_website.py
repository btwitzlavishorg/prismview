"""Tests for the GitHub Pages website, web app shell, and PWA assets."""

from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WEB_TEXT_FILES = [
    DOCS / "index.html",
    DOCS / "app" / "index.html",
    DOCS / "app" / "app.js",
    DOCS / "app" / "style.css",
    DOCS / "manifest.webmanifest",
    DOCS / "sw.js",
]
EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2190-\u21FF\u2B00-\u2BFF\uFE0F]"
)


class _RefCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.refs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name in {"href", "src", "action"} and value:
                self.refs.append(value)


def _local_ref_exists(html_file: Path, ref: str) -> bool:
    if ref.startswith(("#", "http://", "https://", "mailto:", "data:", "javascript:")):
        return True
    clean = unquote(ref.split("#", 1)[0].split("?", 1)[0])
    if not clean:
        return True
    target = (html_file.parent / clean).resolve()
    if clean.endswith("/") or target.is_dir():
        target = target / "index.html"
    return target.is_file()


def test_website_html_has_valid_local_references_and_no_emojis():
    for path in WEB_TEXT_FILES:
        assert path.is_file(), path
        text = path.read_text(encoding="utf-8")
        match = EMOJI_RE.search(text)
        assert match is None, f"emoji or decorative symbol {match.group()!r} in {path}"

    for html_file in (DOCS / "index.html", DOCS / "app" / "index.html"):
        parser = _RefCollector()
        parser.feed(html_file.read_text(encoding="utf-8"))
        missing = [ref for ref in parser.refs if not _local_ref_exists(html_file, ref)]
        assert not missing, f"{html_file}: missing local references {missing}"

    landing = (DOCS / "index.html").read_text(encoding="utf-8")
    for expected in (
        'href="app/"',
        'href="manifest.webmanifest"',
        'id="web-app"',
        'id="features"',
        'id="formats"',
        'id="install"',
        'id="docs"',
        "sw.js",
    ):
        assert expected in landing, expected

    app_html = (DOCS / "app" / "index.html").read_text(encoding="utf-8")
    for element_id in (
        "image", "emptyState", "errorPanel", "dropOverlay", "infoPanel",
        "filmstrip", "searchInput", "sortSelect", "btnDemo", "btnInfo",
        "btnSlideshow", "btnFullscreen", "btnInstall", "btnExport",
    ):
        assert f'id="{element_id}"' in app_html, element_id


def test_web_manifest_is_valid_installable_pwa():
    manifest = json.loads((DOCS / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["name"]
    assert manifest["short_name"]
    assert manifest["start_url"] == "./app/"
    assert manifest["scope"] == "./"
    assert manifest["display"] == "standalone"
    assert manifest["theme_color"].startswith("#")
    assert manifest["background_color"].startswith("#")

    icons = {icon["sizes"]: icon for icon in manifest["icons"]}
    assert "192x192" in icons and "512x512" in icons
    assert any(icon.get("purpose") == "maskable" for icon in manifest["icons"])
    for icon in manifest["icons"]:
        path = DOCS / icon["src"]
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", path
        assert struct.unpack_from(">II", data, 16) == tuple(
            int(part) for part in icon["sizes"].split("x")
        )


def test_web_app_and_service_worker_shell_assets():
    app_js = DOCS / "app" / "app.js"
    sw_js = DOCS / "sw.js"
    assert app_js.stat().st_size > 10_000
    assert (DOCS / "app" / "style.css").stat().st_size > 5_000
    if shutil.which("node"):
        for script in (app_js, sw_js):
            res = subprocess.run(["node", "--check", str(script)], capture_output=True, text=True)
            assert res.returncode == 0, f"{script}: {res.stderr}"

    sw_text = sw_js.read_text(encoding="utf-8")
    shell_match = re.search(r"const APP_SHELL = \[(.*?)\];", sw_text, re.S)
    assert shell_match, "APP_SHELL not found"
    entries = re.findall(r"'([^']+)'", shell_match.group(1))
    assert "./" in entries and "./app/" in entries
    for entry in entries:
        rel = entry[2:] if entry.startswith("./") else entry
        path = DOCS / unquote(rel)
        if entry.endswith("/"):
            path = path / "index.html"
        assert path.is_file(), f"service worker asset missing: {entry}"

    assert "CACHE_NAME" in sw_text and "fetch" in sw_text
    assert "../manifest.webmanifest" in (DOCS / "app" / "index.html").read_text(encoding="utf-8")
    assert "../sw.js" in app_js.read_text(encoding="utf-8")
