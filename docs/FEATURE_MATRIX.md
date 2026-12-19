# PrismView — Feature Matrix

Status labels:

- **Implemented & tested** — code exists and automated tests or documented real-file/package smoke checks exercise the behavior.
- **Implemented, partly tested** — code exists; some sub-behaviors are untested or only manually verified.
- **Not verified** — cannot be exercised on this host (hardware/optional tooling absent).
- **Not provided** — intentionally omitted or optional and unbuilt.

**Automated suite:** 95 tests pass with `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q`. See test file references in `tests/`.

## 1. Viewing & navigation

| Feature | Status | Evidence / notes |
|---|---|---|
| Open image file (dialog, CLI, drop) | Implemented & tested | `MainWindow`, CLI parser, drag/drop tests, launcher smoke |
| Open folder and browse supported images | Implemented & tested | Directory scan/sort tests, UI directory tests |
| Multiple paths / `file://` URIs with spaces, `#`, `&`, UTF-8 | Implemented & tested | `test_cli_arg_parser_and_uri_paths` (`file:///tmp/hello%20world.png`, special Unicode path, relative path) |
| Previous / next with wraparound (toolbar, keys, filmstrip) | Implemented & tested | UI navigation tests; Right/Left keys, filmstrip selection |
| Zoom in/out, fit to window, 100% actual size | Implemented & tested | Canvas/UI tests; wheel handler implemented; keyboard/buttons exercised |
| Mouse-wheel zoom | Implemented, partly tested | `ImageCanvas.wheelEvent` calls `zoom_by(1.15)`; zoom calculus tested via `zoom_by`; the wheel event dispatch itself has no dedicated automated test |
| Pan / scroll-hand drag | Implemented, partly tested | `ScrollHandDrag` mode; compare scrollbar sync wired; drag gesture itself not simulated in tests |
| Fullscreen (hide chrome, restore state, do not overwrite prefs) | Implemented & tested | Fullscreen round-trip test incl. saved JSON verification and Esc exit |
| Rotate left/right, flip horizontal/vertical | Implemented & tested | Shortcut/context actions map to `rotate_qimage` / `flip_qimage`; UI rotate/flip tests |
| Animation playback (GIF, APNG, animated WebP; HEIF/JXL code path) | Implemented & tested | Canvas animation test with 25 ms frames; durations verified for GIF/APNG/WebP; HEIF/JXL animated playback untested |
| Background: checkerboard, dark, light, custom color | Implemented & tested | Canvas + UI tests verify mode state and persistent `background_mode`/`custom_bg_color`; checkerboard brush rendered in `drawBackground` |
| Themes: dark & light with QSS + palette | Implemented & tested | `test_shortcuts_background_theme...` asserts app stylesheet/palette/window colors and settings |
| Slideshow with configurable timer interval | Implemented & tested | Timer start/stop and auto-advance tested; interval read from settings (no UI preference editor) |
| Recent files (max 20, dedup-promoted) | Implemented & tested | Settings test; menu entries escape `&`; populated on load |
| Favorites toggle/list | Implemented & tested | Settings + UI tests; `B` shortcut, menu escaping verified |
| Slideshow/fullscreen Escape precedence | Implemented & tested | Esc exits fullscreen first, then stops slideshow |
| Context menu | Implemented, partly tested | Canvas `contextMenuEvent` signal tested; main-window menu actions exist; interactive `QMenu.exec` not automated |
| Drag & drop files/folders on window and canvas | Implemented & tested | Synthetic `QDragEnterEvent`/`QDropEvent` for both window and canvas; missing path overlay tested |

## 2. Metadata, color, and format correctness

| Feature | Status | Evidence / notes |
|---|---|---|
| Modular decoder registry with magic sniffing + extension routing | Implemented & tested | 26 `FormatSpec` entries; format family tests; RAW extension authority |
| Support tiers FULL / PARTIAL / OPTIONAL reported in metadata/info | Implemented & tested | HDR/EXR FULL, XCF PARTIAL, RAW preview PARTIAL, info panel displays tier; optional dependency guards raise `DecodeError` |
| EXIF orientation 1–8 | Implemented & tested | JPEG all 8 pixel-exact vs. Pillow; next-gen (HEIF/AVIF/JXL/WebP) 3/6/8 dims; HEIC 1–8 manually verified |
| EXIF tag extraction (Pillow + ExifRead) | Implemented & tested | Make/Orientation, Kodak RAW model, info panel Make row; robust to unreadable EXIF |
| DPI extraction and display | Implemented & tested | JPEG 300 DPI metadata test; info panel “Resolution” row test |
| ICC profile name + conversion to sRGB | Implemented & tested | Fast NumPy matrix path matches LittleCMS ≤1 on AdobeRGB1998 and SMPTE-C-RGB; sRGB skip verified; ImageCms fallback for LUT/CMYK; PNG with ICC end-to-end test |
| High-bit-depth grayscale scaling | Implemented & tested | 16-bit PNG/TIFF pixel values; helper handles uint16/int/float |
| CMYK JPEG/TIFF conversion | Implemented & tested | Expected RGB tolerance check for both |
| Animated frame duration preservation | Implemented & tested | GIF `[60,60,60]`, APNG `[50,50,50]`, WebP `[80,120,160]` (regression test for copied frame info) |
| SVG/SVGZ rasterization at target size | Implemented & tested | Full/thumb dimensions for large/small SVG; invalid XML and bad gzip raise |
| Native Radiance RGBE HDR (flat, legacy/new RLE, axes) | Implemented & tested | Unit tests for pixel values, RLE modes, +Y/-Y, +X/-X; corrupt raises; real fixture decodes via native backend |
| EXR tone mapping via OpenEXR | Implemented & tested | Half-float fixture, backend/tier/warning checks, truncated raises |
| RAW full decode + embedded preview thumbnails + preview fallback warning | Implemented & tested | Real KDC full/thumbnail automated; real `LC.dng` manual fallback with PARTIAL warning; invalid RAW raises |
| PSD composite decoding | Implemented, partly tested | Minimal flattened RGB PSD automated + truncated failure; real multi-layer/PSB not fixture-tested |
| XCF layered compositing (8-bit RGB/Gray/Indexed, None/RLE/zlib) | Implemented, partly tested | Real GIMP RLE two-layer blend automated; synthetic None-compression fixture; zlib path not real-file tested |
| XCF masks / non-normal blend modes / unsupported layer warnings | Implemented & tested | Patched-blend warning test; mask/type warnings implemented in parser; masks ignored and blend treated as Normal (PARTIAL) |
| Extra Pillow formats (QOI, PCX, SGI, XBM, XPM) | Implemented & tested | Fixtures decode; XPM pixel colors verified; XPM is read-only |
| Clear errors for corrupt/truncated/empty/unsupported files | Implemented & tested | Corrupt/empty/unsupported + truncation matrix for 10 formats + malformed SVG/SVGZ/HDR/XCF/RAW |
| Never silently render corrupted images | Implemented & tested | `ImageFile.LOAD_TRUNCATED_IMAGES = False`; corrupt/truncated tests expect `DecodeError` |

## 3. Browsing, thumbnails, and performance

| Feature | Status | Evidence / notes |
|---|---|---|
| Async full decode on QThreadPool with generation discard | Implemented & tested | MainWindow decode worker; stale-generation guard; compare dialog stale-discard test; neighbor prefetch |
| Byte-bounded LRU decoded-image cache (512 MiB) | Implemented & tested | Eviction, recency reorder, mtime key, invalidate, clear, oversize bypass tests |
| Thumbnail generation worker pool | Implemented & tested | Filmstrip lazy icon population test |
| Thumbnail memory LRU + XDG disk cache (PNG keyed by path+mtime+size) | Implemented & tested | Disk round-trip, second-instance load, memory reuse, mtime invalidation tests |
| Fast directory scanning (2000 files) | Implemented & tested | `os.scandir`, <1 s threshold test (measured well below) |
| Search filter (filename/extension) | Implemented & tested | `Ctrl+F` reveals/focuses/selects search; live filtering updates filmstrip; clearing restores entries |
| Sort by Name (natural), Size, Date, Format + Asc/Desc | Implemented & tested | Unit tests for all fields/queries; UI change persists immediately and restores in a new window |
| Sort/search shortcut isolation while typing | Implemented & tested | `ShortcutOverride` event filter on search and info filter; real key clicks with window activated verify `E`, `T` type text rather than triggering shortcuts |
| Lazy/smooth large-image responsiveness | Implemented & tested | 5000×3500 JPEG decode and thumbnail thresholds (thumbnail must be faster); 16-bit thumbnails; RAW/HEIF/SVG thumbnail paths |
| Edit dialog preview downscaling + debounce + lazy full result | Implemented & tested | 2000×1000 source builds 960×480 preview; slider changes debounce; result computed on accept/property access; reject computes nothing |
| Compare dialog async decode + stale discard + close safety | Implemented & tested | Loading labels, decode, error display, superseded load discard, close invalidation, sync zoom toggle |
| Batch thread lifecycle + busy-state guard | Implemented & tested | Busy state disables buttons, blocks `reject()`/`closeEvent()` with message, cleans thread, progress/completion/errors verified |

## 4. Editing, conversion, and clipboard

| Feature | Status | Evidence / notes |
|---|---|---|
| Crop (X/Y/W/H with clamping) | Implemented & tested | Transform clamping tests; edit dialog crop test (600×400 from 2000×1000) |
| Resize with optional aspect lock | Implemented & tested | Transform tests; edit dialog 300×200 kept aspect, 50×40 explicit |
| Brightness / contrast / saturation adjustments | Implemented & tested | Neutral returns original; dimming and saturation=0 grayscale verified |
| Rotate/flip edits in session | Implemented & tested | Applied to active image, canvas updated without reset view; discarded on navigation/load |
| Reset All in edit dialog | Implemented & tested | Values and lazy result reset verified |
| Save As / export (PNG, JPEG, WebP, TIFF, BMP, AVIF, HEIC, JXL, TGA, ICO, PPM) | Implemented & tested | Every advertised format exported then re-decoded; JPEG alpha-on-white verified; UI save dialog test |
| Batch convert & resize | Implemented & tested | Real batch conversion (2 files), aspect handling, failure recording, duplicate-name base collision avoided by distinct stems; progress callback order verified |
| Copy image to clipboard | Implemented & tested | `Ctrl+C` from canvas copies 48×32 image and sets status message |
| Copy selected text instead of image when text field focused | Implemented & tested | Search field selection copied; clipboard image remains empty |
| Drag & drop / open integration with shell `%U` URIs | Implemented & tested | Parser tests + desktop entry test + launcher URI startup smoke |

## 5. Linux integration & packaging

| Feature | Status | Evidence / notes |
|---|---|---|
| Desktop entry with categories, icon, `Exec=prismview %U`, MIME list | Implemented & tested | `desktop-file-validate` passes; required MIME types asserted |
| MIME XML globs/subclasses (APNG, HEIC, JXL, HDR, CR3, PEF) | Implemented & tested | Parsed with ElementTree; assertions on required types |
| Scalable app icon and 256 px PNG | Implemented & tested | SVG exists and contains `<svg`; PNG header/dimensions verified; both installed by scripts/packages |
| AppStream metadata | Implemented & tested | `appstreamcli validate --no-net` succeeds; included in `.deb` contents and AppImage build metadata |
| User install/uninstall scripts | Implemented & tested | Isolated `HOME`: symlink, desktop/icon/MIME copies, caches, clean removal verified |
| Launcher detects packaged runtime vs dev `.venv` | Implemented & tested | `--version`, `--help`, URI GUI startup smoke via `bin/prismview`; runtime/package launchers also smoke-tested |
| Self-contained relocatable runtime (`build/runtime`) | Implemented & tested | Trimmed CPython/PySide6/stdlib/site-packages, vendored `libxcb-cursor`, byte-compiled; smoke tested |
| Debian package (`dist/prismview_1.0.0_amd64.deb`) | Implemented & tested | `dpkg-deb --info/--contents`, `Depends` from runtime ELF needs, postinst cache refresh; extracted and launched offscreen |
| AppImage (`dist/PrismView-x86_64.AppImage`) | Implemented & tested | Built with extracted appimagetool (no FUSE build host); ELF header/size tests; direct `APPIMAGE_EXTRACT_AND_RUN=1` smoke |
| Flatpak | **Not provided** | Optional; `flatpak-builder` absent on build host. No unvalidated manifest is shipped. |
| Multi-monitor / mixed-DPI | **Not verified** | Qt high-DPI `PassThrough` rounding and offscreen tests run at scale 1; no physical multi-monitor/mixed-DPI hardware test |
| Real display-server GUI (X11/Wayland) automation | **Not verified** | GUI tests run with `QT_QPA_PLATFORM=offscreen`; launcher/package startup smoke uses offscreen platform |

## 6. Website, Web App & PWA

| Feature | Status | Evidence / notes |
|---|---|---|
| GitHub Pages landing page (`docs/index.html`) | Implemented & tested | Dark palette with bright cyan/blue/violet/magenta/lime accents; inline SVG icons; no emoji; responsive desktop/mobile layouts checked in Chromium |
| PrismView Web (`docs/app/`) | Implemented & tested | Client-side browser viewer: open files/folders, drag & drop, demo gallery, zoom/pan/fit/100%, rotate/flip, PNG export, search/sort, filmstrip, info panel, slideshow, fullscreen, keyboard shortcuts |
| PWA manifest, icons, and service worker | Implemented & tested | Manifest with 192/512 + maskable icons, `standalone` display, cached app shell; service-worker offline reload and offline demo gallery verified in Chromium; install prompt wired when supported |
| Web App format scope | **Browser-limited by design** | Uses native browser decoders: JPEG, PNG/APNG, GIF, WebP, SVG, BMP, ICO, AVIF (HEIC only where supported). RAW, JPEG XL, EXR, PSD, XCF, EXIF/ICC pipeline, editing, compare, and batch require the desktop app; unsupported files show explicit error UI |
| Local-only privacy / no uploads | Implemented & tested | Files are read via object URLs entirely in the page; no upload endpoint or external script dependencies |
| Emoji-free website | Implemented & tested | `tests/test_website.py` scans landing/app HTML, CSS, JS, manifest, and service worker for emoji/decorative symbol ranges; inline SVG icons only |

## 7. Documentation deliverables

| Document | Status |
|---|---|
| `README.md` — features, install, CLI, shortcuts, dev/test, packaging, limitations | Present |
| `docs/ARCHITECTURE.md` — reverse-engineering observations, module map, pipelines, threading/cache, UI, packaging, evidence | Present |
| `docs/FORMAT_COMPATIBILITY.md` — per-format backend/tier/evidence/limitations and export/error matrices | Present |
| `docs/FEATURE_MATRIX.md` — this file | Present |
| Website / web app assets (`docs/index.html`, `docs/app/*`, `docs/manifest.webmanifest`, `docs/sw.js`, `docs/samples/`, `docs/assets/`) | Present; PWA/offline/web-app behavior verified in headless Chromium |

## 8. Known gaps summary

1. XCF is explicitly **PARTIAL** (8-bit, Normal blend only, masks ignored, no groups; warnings emitted).
2. PSD layers are flattened; PSB and multi-layer real files lack dedicated automated fixtures.
3. RAW verification covers one real Kodak KDC and one real DNG fallback; other camera brands rely on LibRaw and were not individually tested.
4. Animated HEIF/AVIF/JXL playback is implemented but only static next-gen fixtures are automated.
5. EXR/HDR are tone-mapped to 8-bit with a fixed Reinhard curve; no tone-mapping UI.
6. Edits are session-only until exported; no non-destructive edit persistence.
7. SVG is rasterized up to 2048 px with no scripting/animation.
8. Mouse-wheel event dispatch and physical pan gestures are not directly simulated; underlying zoom/scroll logic is tested.
9. No Flatpak package; no physical multi-monitor/HiDPI or real X11/Wayland GUI automation.
10. The browser Web App depends on browser-native image codecs and lacks RAW, JPEG XL, EXR, PSD, XCF, EXIF/ICC handling, editing, comparison, and batch conversion; PWA installation depends on browser support.
