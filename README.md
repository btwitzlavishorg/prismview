# PrismView

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Platform: Linux x86_64](https://img.shields.io/badge/platform-Linux%20x86__64-blue.svg)](https://github.com/btwitzlavishorg/prismview/releases/tag/v1.0.0)

[Repository](https://github.com/btwitzlavishorg/prismview) · [Releases](https://github.com/btwitzlavishorg/prismview/releases/tag/v1.0.0) · [Website](https://btwitzlavishorg.github.io/prismview/) · [Web App](https://btwitzlavishorg.github.io/prismview/app/)

![PrismView screenshot](docs/assets/prismview-screenshot.png)

PrismView is a modern, self-contained Linux image viewer built with Python 3.10, Qt 6 (PySide6), Pillow, NumPy, and native decoder libraries (libheif, libjxl, LibRaw, OpenEXR, QtSvg, psd-tools). It combines a canvas-first dark/light interface with broad real-format support, asynchronous decoding, cached thumbnails, EXIF orientation and ICC color handling, editing, comparison, and batch conversion.

> **Verified environment:** Zorin OS 17.3 (Ubuntu 22.04 base), x86_64. Everything below was exercised on this machine unless explicitly marked as a limitation. See [docs/FORMAT_COMPATIBILITY.md](docs/FORMAT_COMPATIBILITY.md) for the evidence table and [docs/FEATURE_MATRIX.md](docs/FEATURE_MATRIX.md) for tested vs. partial features.

## Features

- **Image-first canvas** with smooth zoom (`0.02×`–`40×`), pan/drag, fit-to-window, 100%, rounded zoom percentages, mouse-wheel zoom, and checkerboard / dark / light / custom backgrounds.
- **Broad format coverage** through modular backends: JPEG, PNG/APNG, WebP, GIF (static + animated), BMP, TIFF, SVG/SVGZ, ICO/CUR, ICNS, AVIF, HEIC/HEIF, JPEG XL, TGA, DDS, EXR, Radiance HDR, camera RAW (CR2, CR3, NEF, ARW, DNG, RAF, ORF, RW2, PEF, KDC, and more), PSD/PSB, JPEG 2000, PNM/PBM/PGM/PPM, QOI, PCX, SGI, XBM/XPM, and XCF.
- **Animation playback** for GIF, APNG, animated WebP, animated HEIF/AVIF/JXL where the backend exposes frames; per-frame durations are preserved. Frames are capped at 500 (Pillow) / 300 (HEIF/JXL) with an explicit warning.
- **Color & metadata correctness**: EXIF orientation 1–8, embedded ICC profiles converted to sRGB (fast NumPy matrix-shaper path for RGB matrix profiles, LittleCMS fallback for LUT/other profiles), DPI extraction, EXIF tag table, and warnings for tone-mapped HDR, RAW preview fallback, or partial XCF compositing.
- **Folder browsing**: prev/next, wrap-around navigation, natural/size/date/format sorting persisted across sessions, live filename/extension search (`Ctrl+F`), and a lazy-loaded bottom filmstrip with an in-memory + XDG disk thumbnail cache.
- **Slideshow** (`F5`), **fullscreen** (`F11`, with chrome hidden and restored without overwriting saved preferences), **favorites**, and **recent files**.
- **Information sidebar**: file summary, dimensions, resolution/DPI, format, backend, support tier, Color/ICC info, EXIF tags, and warnings, with its own filter box.
- **Editing & export**: rotate, flip, crop, resize (aspect lock), brightness/contrast/saturation; live preview on a downscaled working copy with a debounced timer; full-resolution result computed lazily. Save As / export to PNG, JPEG, WebP, TIFF, BMP, AVIF, HEIC, JPEG XL, TGA, ICO, or PPM.
- **Side-by-side comparison** with asynchronous decode, stale-result discarding, and optional synchronized zoom and pan.
- **Batch convert & resize** in a background `QThread` with progress reporting, per-file failure summary, and close/reject protection while running.
- **Clipboard**: `Ctrl+C` copies the current image, or selected text when a text field has focus.
- **Drag & drop** on the window or canvas (files and folders), plus **context menu** actions.
- **Linux integration**: `.desktop` entry, MIME XML for modern/extra types, scalable SVG + 256 px PNG icons, AppStream metadata, user install/uninstall scripts, self-contained `.deb`, and portable AppImage. Runtime scripts resolve space/special-character paths and `file://` URIs.
- **Browser Web App (PWA)**: hosted at [btwitzlavishorg.github.io/prismview/app](https://btwitzlavishorg.github.io/prismview/app/). Pure client-side viewer with open files/folders, drag & drop, a bundled demo gallery, zoom/pan, fit/100%, rotate/flip, PNG export, search/sort, filmstrip, info panel, slideshow, fullscreen, and keyboard shortcuts. Installable with an offline app shell via service worker; files never leave the browser.
- **HiDPI-friendly** Qt 6 UI (`PassThrough` scale-factor rounding) with Fusion style, dark and light palettes + stylesheets.

## Installation

Prebuilt x86_64 artifacts are hosted on the [v1.0.0 GitHub release](https://github.com/btwitzlavishorg/prismview/releases/tag/v1.0.0):

| Artifact | Command |
|---|---|
| Debian package (`prismview_1.0.0_amd64.deb`) | `curl -L -o prismview_1.0.0_amd64.deb https://github.com/btwitzlavishorg/prismview/releases/download/v1.0.0/prismview_1.0.0_amd64.deb && sudo apt install ./prismview_1.0.0_amd64.deb` |
| AppImage (`PrismView-x86_64.AppImage`) | `curl -L -o PrismView-x86_64.AppImage https://github.com/btwitzlavishorg/prismview/releases/download/v1.0.0/PrismView-x86_64.AppImage && chmod +x PrismView-x86_64.AppImage && ./PrismView-x86_64.AppImage` |
| AppImage without FUSE | `APPIMAGE_EXTRACT_AND_RUN=1 ./PrismView-x86_64.AppImage` |
| User install from a source checkout | `bash packaging/linux/install-user.sh` |
| User uninstall | `bash packaging/linux/uninstall-user.sh` |

The `.deb` installs a self-contained runtime under `/opt/prismview`, `/usr/bin/prismview`, the desktop entry, icons, AppStream metadata, and MIME package. The user script symlinks `~/.local/bin/prismview` to the checkout's launcher, which uses `.venv` when present (development install) or a bundled runtime layout (`build/runtime`). Build artifacts can also be recreated locally with the packaging commands below.

**Web App (PWA):** open [https://btwitzlavishorg.github.io/prismview/app/](https://btwitzlavishorg.github.io/prismview/app/) in a modern browser. It runs entirely on your device, includes a cached offline app shell and demo gallery, and can be installed as a standalone app where the browser supports PWA install prompts. Decoding uses the browser's native codecs — JPEG, PNG/APNG, GIF, WebP, SVG, BMP, ICO, AVIF (and HEIC where the browser supports it). For RAW, JPEG XL, EXR, PSD, XCF, EXIF/ICC handling, editing, comparison, and batch conversion, use the desktop packages.

**Flatpak:** optional and not provided. The build host has no `flatpak-builder`; only `.deb` and AppImage packages were built and smoke-tested.

## Usage

```bash
# Dev checkout (after installing the dev environment below)
./bin/prismview [paths...] [--fullscreen] [--slideshow]

# Installed .deb / AppImage / user script
prismview ~/Pictures
prismview /path/to/folder photo.jpg
prismview --fullscreen --slideshow "my holiday/"
prismview "file:///home/user/my%20photo%20%231.png"
prismview --version
prismview --help
```

- Multiple positional paths are accepted; the first file or directory determines the opened folder, and a file is selected within its folder.
- `file://` URIs are decoded with percent-decoding, so spaces, `#`, `&`, and non-ASCII characters work. Shell quoting is still recommended.
- **Desktop open-with / MIME:** `Exec=prismview %U`, so desktop file managers pass local files and URIs directly.

### Keyboard shortcuts

| Action | Shortcut |
|---|---|
| Open file / Open folder | `Ctrl+O` / `Ctrl+Shift+O` |
| Next / Previous image | `→`, `Space`, `PageDown` / `←`, `PageUp` |
| Zoom in / Zoom out | `+`, `=` / `-` (mouse wheel also zooms) |
| Fit to window / Actual size (100%) | `F`, `0` / `1` |
| Rotate left / Rotate right | `[` / `]` |
| Flip horizontal / vertical | `H` / `V` |
| Favorite (toggle) | `B` |
| Slideshow (toggle) | `F5` |
| Info & EXIF sidebar (toggle) | `I` |
| Filmstrip (toggle) | `T` |
| Fullscreen (toggle) | `F11` |
| Search folder | `Ctrl+F` |
| Edit (crop / resize / adjust) | `E` |
| Save As / Export | `Ctrl+S` |
| Copy image / selected text | `Ctrl+C` |
| Leave fullscreen or stop slideshow | `Esc` |

Single-key shortcuts are suppressed while typing in the search field or info-panel filter box; standard text editing shortcuts (`Ctrl+A/C/V/X/Z/Y`, `Delete`, `Backspace`) still work there. Pan by dragging the canvas; right-click opens the context menu.

## Format support at a glance

Tiers are reported in metadata and the info sidebar: `FULL` (normal support), `PARTIAL` (decoded with documented limitations/warnings), `OPTIONAL` (backend missing at runtime). The bundled runtime includes every backend listed as FULL.

| Family | Formats | Backend | Tier |
|---|---|---|---|
| Standard raster | JPEG, PNG, WebP, GIF, BMP, TIFF, ICO/CUR, ICNS, TGA, DDS, JP2, PNM/PBM/PGM/PPM, QOI, PCX, SGI, XBM/XPM | Pillow | FULL |
| Animated | GIF, APNG, WebP, HEIF/AVIF/JXL where frames are exposed | Pillow / pillow-heif / pillow-jxl | FULL |
| Vector | SVG, SVGZ | QtSvg (`QSvgRenderer`) | FULL |
| Next-gen | AVIF, HEIC/HEIF, JPEG XL | pillow-heif (libheif), pillow-jxl (libjxl) | FULL (OPTIONAL if backend missing) |
| Camera RAW | CR2, CR3, NEF, NRW, ARW, DNG, RAF, ORF, RW2, PEF, SRW, KDC, and related extensions | rawpy (LibRaw) | FULL in normal decode; PARTIAL + warning if sensor decode fails and only embedded preview is available |
| HDR | EXR, Radiance HDR (`.hdr`, `.rgbe`, `.pic`) | OpenEXR, native Radiance RGBE decoder | FULL (Reinhard tone-mapped to 8-bit sRGB with warning) |
| Layered | PSD/PSB | psd-tools (Pillow fallback) | FULL with psd-tools; PARTIAL on Pillow fallback and merge warnings; flattened composite |
| Layered | XCF | PrismView native XCF parser | PARTIAL (8-bit RGB/Gray/Indexed, None/RLE/zlib tiles, layer offsets/opacity/visibility, Normal blend only; warnings for masks/non-normal blend/unsupported layer types) |

Detailed per-format evidence, limitations, and test fixtures are in [docs/FORMAT_COMPATIBILITY.md](docs/FORMAT_COMPATIBILITY.md).

## Development

Requirements: Linux x86_64, Python 3.10 (`python3.10-venv`), and system Qt/X11 runtime libraries.

```bash
git clone https://github.com/btwitzlavishorg/prismview.git
cd prismview
python3.10 -m venv .venv
.venv/bin/pip install -e '.[dev]'
./bin/prismview
```

Runtime dependencies are listed in `pyproject.toml`. `imagecodecs` and `imageio` are **dev-only** (used by tests to generate fixtures); the production runtime does not include them — Radiance HDR is decoded by the native decoder and EXR by OpenEXR.

### Tests

```bash
cd prismview
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
```

Current verified result: **98 passed** (no failures, no warnings) in ~11–13 s. The suite covers:

- `tests/test_decoders.py` — every supported format family, real GIMP RLE XCF fixture, real Kodak RAW fixture (full + embedded thumbnail), EXIF orientation 1–8 pixel-exact, next-gen orientation, 16-bit grayscale PNG/TIFF, CMYK JPEG/TIFF, ICC matrix transform vs. LittleCMS, animated durations, native HDR flat/legacy-RLE/new-RLE/axis/corrupt handling, SVG target sizing, truncated/corrupt/empty/unsupported errors.
- `tests/test_pipeline_and_perf.py` — CLI/`file://` URI parsing, launcher `--version`/`--help`/URI startup smoke, directory scanning of 2,000 files and all sort fields, LRU cache eviction/reorder/mtime keys, disk thumbnail cache round-trip and invalidation, transforms accuracy, all export formats, batch convert, settings persistence/recent/favorites, large 5000×3500 decode + thumbnail timing.
- `tests/test_ui.py` and `tests/test_ui_extended.py` — main-window navigation, fullscreen chrome/prefs round-trip, drag/drop, search focus and shortcut isolation, sort persistence, favorites/recent escaping, clipboard image vs. text, Save As, error display/recovery, edit dialog preview scaling/lazy result, info panel rows/filter, async compare stale discard/error/close, batch busy guard/thread cleanup/progress, canvas animation/background/context menu, filmstrip lazy thumbnails and selection.
- `tests/test_packaging.py` — shell syntax checks, desktop entry + `desktop-file-validate`, MIME XML parsing, icon, user install/uninstall scripts in an isolated `HOME`, vendored XCB cursor files, `.deb` metadata/contents checks, and AppImage header/executable/size checks when artifacts exist.
- `tests/test_website.py` — website HTML local references, emoji-free scan, valid PWA manifest with 192/512/maskable PNG icons, web app/service-worker shell assets, and `node --check` JS syntax when Node is available.

Test fixtures are generated under pytest's temporary directory, except `tests/data/RAW_KODAK_DC50_KDC.kdc` (real camera RAW) and `tests/data/xcf_rle_layers.xcf` (real GIMP 2.10 RLE two-layer XCF).

### Packaging

```bash
cd prismview
bash packaging/build-runtime.sh       # assemble trimmed self-contained runtime in build/runtime
bash packaging/deb/build-deb.sh       # build dist/prismview_1.0.0_amd64.deb
bash packaging/appimage/build-appimage.sh  # build dist/PrismView-x86_64.AppImage
```

- `packaging/build-runtime.sh` bundles trimmed CPython 3.10, only the needed PySide6/Qt modules and plugins (`xcb`, `offscreen`, `minimal`, GTK3/XDG portal themes, SVG image format/icon engine, XCB GL integrations), trimmed stdlib, app packages, and vendored `libxcb-cursor.so.0` (MIT, license included).
- `packaging/deb/build-deb.sh` copies that runtime to `/opt/prismview`, adds `/usr/bin/prismview` wrapper, desktop/MIME/icon/AppStream metadata files, `postinst`/`postrm` cache updates, `md5sums`, and a `Depends` list covering runtime ELF needs (verified via `ldd`). Rebuild `build/runtime` after any source change — the `.deb`/AppImage scripts only rebuild it when missing.
- `packaging/appimage/build-appimage.sh` builds an AppDir with a PNG `.DirIcon` and AppStream metadata and uses `appimagetool` (or extracts the cached tool when FUSE is unavailable). If FUSE is unavailable at runtime, launch with `APPIMAGE_EXTRACT_AND_RUN=1`.
- No Flatpak manifest is shipped.

### Configuration & cache locations

- Settings, recent files, favorites: `${XDG_CONFIG_HOME:-~/.config}/prismview/settings.json`
- Thumbnail disk cache: `${XDG_CACHE_HOME:-~/.cache}/prismview/thumbnails/` (PNG files keyed by resolved path + mtime + thumbnail size)
- Tests isolate both directories via `XDG_CONFIG_HOME` / `XDG_CACHE_HOME`.

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — reverse-engineering observations, actual module map, decoder routing, color/EXIF/animation pipeline, caching/threading, UI design, packaging layout, verification evidence.
- [docs/FORMAT_COMPATIBILITY.md](docs/FORMAT_COMPATIBILITY.md) — per-format backend, tier, edge cases, test evidence, and known limitations.
- [docs/FEATURE_MATRIX.md](docs/FEATURE_MATRIX.md) — feature-by-feature implementation/test status, including partial and unbuilt/optional items.

## Known limitations

- **XCF is PARTIAL:** only 8-bit RGB/Gray/Indexed images, None/RLE/zlib tile compression, layer visibility/opacity/offsets, and Normal alpha compositing. Layer masks are ignored, non-Normal blend modes are composited as Normal, and unsupported layer types are skipped — each of these emits a warning in metadata/info panel. GIMP layer groups, 16/32-bit precision, and other tile/channel layouts are not supported.
- **PSD:** displays the stored merged composite (or renders a composite from layers), flattened; layers cannot be browsed or edited. A Pillow fallback is marked PARTIAL.
- **RAW:** sensor decoding and color rendering are delegated to LibRaw; all listed extensions route to it, but automated tests only cover a Kodak KDC file and a DNG whose sensor decode fails into the explicit embedded-preview fallback (`PARTIAL` + warning). Embedded previews are 8-bit and may be smaller than the full sensor image.
- **EXR / HDR:** displayed via Reinhard tone mapping (`x/(1+x)` + gamma) to 8-bit sRGB; no exposure/tonemap UI. 10/12/16-bit HDR display output is not preserved.
- **SVG:** rasterized to a maximum of 2048 px on the long side for full view (1024 px floor for small vectors) and 512 px for thumbnails; SVG scripts/animations are ignored.
- **Animation:** frames beyond 500 (Pillow) or 300 (HEIF/JXL) are truncated with a warning. Animated HEIF/AVIF/JXL playback is implemented in the decoder path but automated tests cover animated GIF/APNG/WebP; static next-gen fixtures are covered.
- **Edits are in-memory:** rotate, flip, edit-dialog results, and B/C/S changes live for the current session image until exported with Save As; files are never overwritten automatically. Navigating away discards unsaved edits.
- **Slideshow interval** is read from settings (`slideshow_interval_ms`, default 3000 ms); there is no dedicated preferences dialog for changing it.
- **Flatpak** is not built or shipped (optional).
- **HiDPI**: scale-factor rounding is set to `PassThrough`; tests run offscreen at scale 1. Real multi-monitor mixed-DPI setups were not available for automated verification.
- **Web App format scope:** the browser app is limited to browser-native codecs and basic viewing/transform/export features. It does not provide RAW, JPEG XL, EXR, PSD, XCF, EXIF/ICC handling, editing, comparison, or batch conversion, and PWA installation depends on browser support (Chromium-based browsers on HTTPS).

## License / attribution

PrismView is released under the [MIT License](LICENSE). Third-party libraries and the bundled `libxcb-cursor` retain their own licenses; the runtime bundles package license metadata under `licenses/` and `licenses/libxcb-cursor.COPYRIGHT`.
