# PrismView — Reverse-Engineering Notes & Technical Architecture

This document describes **what PrismView actually is and how it works**, based on the source tree, the test suite, and the locally built packages. It separates reverse-engineering observations from implementation facts and verification evidence. Target/roadmap claims are avoided; see [FEATURE_MATRIX.md](FEATURE_MATRIX.md) and [FORMAT_COMPATIBILITY.md](FORMAT_COMPATIBILITY.md) for status and format evidence.

---

## 1. Reverse-engineering existing viewers

### 1.1 Local inspection: Eye of GNOME (EOG) on Zorin OS 17.3

The only full image viewer installed on the build machine was Eye of GNOME 42 (`/usr/bin/eog`), so it was inspected directly rather than assumed:

- **Desktop integration** (`/usr/share/applications/org.gnome.eog.desktop`): `Exec=eog %U`, `Type=Application`, `Categories=GNOME;GTK;Graphics;2DGraphics;RasterGraphics;Viewer;`, `StartupNotify=true`.
- **MIME registration**: 23 MIME types covering BMP, GIF, JPEG/JPG/PJPEG, PNG, TIFF, ICO/ICNS, PNM/PBM/PGM/PPM, XBM/XPM, PCX, SVG/SVGZ, WBMP. Notably absent from the desktop entry: `image/webp`, `image/avif`, `image/heif`, `image/jxl`, `image/x-exr`, `image/vnd.adobe.photoshop`, RAW formats, TGA, DDS.
- **Linked stack** (`ldd /usr/bin/eog`): GTK3, GdkPixbuf, libexif, LittleCMS2 (`liblcms2`), librsvg, libpeas. That is: separate libraries for raster loading, EXIF, ICC, and SVG, with a plugin framework.
- **Takeaways adopted by PrismView:**
  - Register modern MIME types and RAW formats in the desktop entry and MIME XML, not just the legacy GTK set.
  - Assume nothing from the extension alone: combine magic-byte sniffing with extension routing.
  - Keep metadata (EXIF), color management (ICC), vector rendering (SVG), and raster decoding in separate modules.

### 1.2 Architectural survey of other viewers

The design also draws on documented architectures of established viewers:

| Viewer | Stack / decode model | Pattern worth adopting | Trade-off observed/avoided |
|---|---|---|---|
| **GNOME Loupe** | Rust + GTK4 + `glycin` sandboxed per-format loaders | Multi-backend decoding and memory-safe isolation | Heavy Rust/GTK4 toolchain not available on this host |
| **Gwenview** | C++/Qt + Qt image handlers + `kimageformats`/`kdcraw`/Exiv2 | Filmstrip with async thumbnails, RAW support, batch tools | Heavy KDE Frameworks dependency footprint |
| **nomacs** | C++/Qt + Qt handlers + optional LibRaw/OpenCV | Neighbor prefetching, LRU decode cache, synchronized side-by-side view | Complex menu surface and system-specific plugin needs |
| **ImageMagick `display`** | C/X11 + MagickCore coders | Very wide format breadth, including HDR/PSD/XCF/JP2/EXR | Dated UI; no modern canvas/filmstrip experience |
| **Windows Photos** | WinUI/WIC | Canvas-first layout, bottom filmstrip, quick crop/adjust | Windows-only, codec packs for HEIC/AVIF/RAW |

### 1.3 Patterns applied in PrismView

1. **Modular multi-backend decoder chain** rather than one library for every format.
2. **Asynchronous decode with generation tokens** and a **byte-bounded LRU cache**, plus neighbor prefetch.
3. **Thumbnail worker pool** with an XDG disk cache so large folders stay responsive.
4. **Canvas-first UI** with compact top toolbar, collapsible bottom filmstrip/browse bar, optional right info sidebar, and context menu.
5. **RAW fast path:** embedded preview for thumbnails and explicit fallback warning (never silent) if full sensor decode fails.
6. **Self-contained relocatable runtime** so the `.deb`/AppImage do not depend on the user's `.venv` or system Python packages.

---

## 2. Technology stack actually used

| Layer | Implementation |
|---|---|
| Language / runtime | Python 3.10 (`>=3.10`, tested with 3.10.12) |
| GUI | PySide6 / Qt 6 (tested with PySide6 6.12.1; `QtCore`, `QtGui`, `QtWidgets`, `QtSvg`) |
| Raster/animation | Pillow (`PIL`), tested 12.3.0 |
| Next-gen | `pillow-heif` (libheif, 1.8.1), `pillow-jxl-plugin` (libjxl) |
| Camera RAW | `rawpy` (LibRaw, 0.27.1) |
| HDR | `OpenEXR` (3.5.2), native Radiance RGBE decoder |
| Layered | `psd-tools` (1.24.0) for PSD/PSB; native Python parser for XCF |
| Numerics / color | `numpy` (2.2.6), Pillow `ImageCms` (LittleCMS) fallback |
| Metadata | Pillow EXIF + `ExifRead` (3.5.1) supplement |
| Tests | `pytest`, `pytest-qt`; dev-only `imagecodecs`/`imageio` generate some fixtures |

Production runtime intentionally **excludes `imagecodecs` and `imageio`** (they are in `[project.optional-dependencies] dev`). HDR works via OpenEXR + the native Radiance decoder, so those dev packages are not required for users.

---

## 3. Source tree and module map

Actual layout (5,600+ lines of application code, excluding tests):

```text
prismview/
├── bin/prismview                         # Universal launcher: packaged runtime layout or dev .venv
├── pyproject.toml                        # Dependencies, dev extras, console script, pytest config
├── src/prismview/
│   ├── __init__.py                       # __version__ = "1.0.0", app id/name
│   ├── app.py                            # argparse CLI, file:// URI parsing, QApplication bootstrap
│   ├── core/
│   │   ├── models.py                     # FormatSupportTier, FormatSpec, ImageFrame, ImageMetadata,
│   │   │                                 # DecodedImage, DecodeError
│   │   ├── registry.py                   # SUPPORTED_FORMATS (26 spec entries), extension/magic routing,
│   │   │                                 # file_dialog_filter(), decode_image()
│   │   ├── decoders/
│   │   │   ├── common.py                 # PIL↔QImage, high-bit grayscale scaling, HDR tone mapping
│   │   │   ├── pillow_dec.py             # Pillow raster + animations, DCT draft thumbnails, EXIF/ICC
│   │   │   ├── heif_dec.py               # HEIC/HEIF/AVIF via pillow-heif, embedded thumbnails
│   │   │   ├── jxl_dec.py                # JPEG XL via pillow-jxl-plugin
│   │   │   ├── raw_dec.py                # RAW via rawpy/LibRaw, embedded previews, fallback warning
│   │   │   ├── hdr_dec.py                # EXR (OpenEXR/fallbacks) + native Radiance RGBE decoder
│   │   │   ├── svg_dec.py                # SVG/SVGZ rasterization via QSvgRenderer
│   │   │   ├── psd_xcf_dec.py            # PSD (psd-tools/Pillow fallback) + native XCF parser
│   │   │   └── qt_dec.py                 # QImageReader fallback for unknown formats
│   │   ├── metadata.py                   # EXIF extraction, orientation 1–8 helpers, DPI extraction
│   │   ├── color.py                      # ICC profile name, fast NumPy matrix-shaper, ImageCms fallback
│   │   ├── cache.py                      # DecodedImageCache (LRU bytes) + ThumbnailCache (mem + XDG disk)
│   │   ├── workers.py                    # QRunnable DecodeWorker + ThumbnailWorker
│   │   ├── transforms.py                 # rotate, flip, crop, resize, B/C/S, QImage↔PIL
│   │   ├── converter.py                  # EXPORT_FORMATS, save_qimage(), run_batch_convert()
│   │   ├── directory.py                  # Font-independent scandir, natural sort, search filter
│   │   └── settings.py                   # XDG JSON settings, recent files, favorites
│   └── ui/
│       ├── main_window.py                # Toolbar/menus, navigation, decode orchestration, fullscreen,
│       │                                 # drag/drop, search/sort, clipboard, dialog launch
│       ├── canvas.py                     # QGraphicsView canvas: zoom/pan, checkerboard, animation, DnD
│       ├── filmstrip.py                  # Bottom thumbnail strip with lazy worker-driven icons
│       ├── info_panel.py                 # Collapsible right dock: summary, metadata table, filter box
│       ├── compare_dialog.py             # Async side-by-side compare, generation-guarded worker
│       ├── edit_dialog.py                # Downscaled preview + debounced updates + lazy full result
│       ├── batch_dialog.py               # QThread batch conversion with busy-state protection
│       └── themes.py                     # DARK_THEME/LIGHT_THEME QSS + make_palette()
├── packaging/
│   ├── build-runtime.sh                  # Self-contained runtime assembly (build/runtime)
│   ├── deb/build-deb.sh                  # .deb builder
│   ├── appimage/build-appimage.sh        # AppImage builder
│   ├── linux/                            # .desktop, MIME XML, SVG icon, install/uninstall scripts
│   └── vendor/                           # libxcb-cursor.so.0* (MIT) + license
├── tests/                                # 95 tests; data/ contains real KDC RAW and GIMP RLE XCF
├── docs/                                 # This document, format compatibility, feature matrix
└── dist/                                 # Built .deb and AppImage
```

---

## 4. Decoding pipeline

### 4.1 Routing (`core/registry.py`)

`decode_image(file_path, thumbnail_hint=...)` validates existence/regular-file/non-zero size, then `_decode_with_hint`:

1. Reads the first 512 bytes and sniffs a magic category:
   - XCF (`gimp xcf `), PSD (`8BPS`), EXR, Radiance HDR, JXL (codestream or container), ISO-BMFF `ftyp` brands (AVIF, HEIF/HEIC, CR3 RAW), SVG (including gzip-compressed SVGZ prefix probe), Pillow-known raster signatures (JPEG/PNG/GIF/QOI/ICNS/DDS/BMP/WebP/ICO/CUR/JP2/PNM/PCX), TIFF (`II*\0`/`MM\0*`).
2. **RAW extensions are authoritative** before TIFF handling, so `.dng/.cr2/.nef/.arw/...` never get sent to the generic TIFF path.
3. Magic routes to the specialized decoder; when magic is missing or TIFF, the extension decides XCF/PSD/HDR/JXL/HEIF/SVG/Pillow.
4. Final fallback tries Pillow for unknown extensions, then `QImageReader`, then raises `DecodeError` with `user_message` + `technical_detail` and `is_unsupported=True`.

The snapshot records 26 `FormatSpec` entries spanning standard, vector, next-gen, RAW, HDR, layered, and extra Pillow formats. `ALL_SUPPORTED_EXTENSIONS` unions decoder extension sets and drives directory scanning, file dialogs, and the desktop/MIME registration.

`thumbnail_hint=True` switches decoders to preview-oriented work:
- Pillow JPEG: `img.draft("RGB", (512, 512))` for DCT downscaling; only the first animation frame; EXIF parsing skipped; result capped at 512 px long side.
- HEIF: tries libheif's embedded thumbnail first (with orientation fix); otherwise full decode then downscale.
- RAW: extracts LibRaw's embedded JPEG/bitmap preview (milliseconds) before touching sensor data.
- SVG: rasterizes with `target_max_dim=512` instead of 2048.
- HDR/EXR: still decodes then truncates channels to ≤4; thumbnails are not currently downscaled before tone mapping (known small inefficiency).
- JXL: tries Pillow's `draft()` then downscales.

### 4.2 Error contract

- `DecodeError(message, technical_detail, is_unsupported=False, missing_dependency=None)` is the only failure type surfaced by decoders.
- Version errors include the filename and a technical detail string (`ExceptionType: message`).
- Pillow is configured with `ImageFile.LOAD_TRUNCATED_IMAGES = False`, so truncated/corrupted files raise instead of rendering partial garbage.
- Empty files, directories, over-large decompression-bomb images, malformed SVG/SVGZ, truncated XCF/PSD/HEIF/EXR/HDR all raise cleanly (tested).
- RAW sensor failure is the one intentional fallback: if LibRaw's embedded preview exists, decode returns that preview with `support_tier=PARTIAL` and an explicit metadata warning naming the fallback; otherwise it raises.

### 4.3 Color management (`core/color.py`)

- If no ICC profile: image is treated as sRGB, no conversion.
- If the profile description matches sRGB variants (`srgb`, `iec61966`, `rec.709`, `bt.709`, built-in sRGB): skipped as a no-op.
- For RGB matrix-shaper profiles (rXYZ/gXYZ/bXYZ + TRC `curv`/`para` with matrix/TRC tags): a vectorized NumPy path decodes TRC curves, multiplies by the RGB→XYZ matrix, converts to linear sRGB, applies sRGB OETF, and works in 256-row strips to bound peak memory. Results were verified against LittleCMS on AdobeRGB1998 and SMPTE-C-RGB profiles: **max per-channel difference ≤ 1 / 255**.
- Other profile types (LUT-based, CMYK, grayscale, unusual TRC) fall back to Pillow `ImageCms` (`profileToProfile` to sRGB).
- ICC embedding details: `extract_icc_profile_name` reports the description; decode paths (Pillow, HEIF, JXL, RAW previews, PSD) call `convert_pil_to_srgb` before QImage conversion.
- EXR and Radiance HDR are scene-linear floating point; they bypass ICC and go through Reinhard tone mapping (`rgb/(1+rgb)`, gamma 1/2.2) to 8-bit sRGB, with a warning recorded.

### 4.4 Metadata & EXIF orientation (`core/metadata.py`)

- EXIF tags come from Pillow's `getexif()` plus ExifRead for richer MakerNote/camera tags; values are normalized/truncated to strings for the info table.
- DPI read from `img.info["dpi"]` (JPEG JFIF density / PNG pHYs / TIFF resolution), formatted as e.g. `300 DPI`.
- Orientation 1–8 mapping uses Pillow transpose operations. JPEG orientation 1–8 was verified pixel-exact against `ImageOps.exif_transpose`. Animated frames are transposed individually where a container-level orientation applies.
- HEIF/AVIF: `pillow-heif` clears EXIF Orientation into `original_orientation`; `decode_heif` re-applies it via `apply_orientation_value` (manual 1–8 verification; automated 3/6/8).
- WebP/PNG/TIFF/JXL also route through `apply_exif_orientation` on static decode (auto-tested for WebP/JXL 3/6/8; Pillow behavior otherwise).
- High-bit-depth grayscale: Pillow's generic RGB conversion would clamp >255 values; `high_bit_grayscale_to_uint8` uses the high byte for uint16, handles int32 scaling, and float normalization. Verified on 16-bit PNG and TIFF fixtures (`0→0`, `32768→128`, `65535→255`).

### 4.5 Decoder-specific behavior

| Decoder | Notable implementation details |
|---|---|
| `pillow_dec.py` | Preserves multi-frame sequences (max 500), copies each frame **before** reading `frame.info["duration"]` (fixed bug where durations repeated from the iterator's reused frame), detects APNG by `n_frames>1` and reports `image/apng`. Handles CMYK JPEG/TIFF, indexed transparency, QOI/PCX/SGI/XBM/XPM/JP2/ICO/ICNS/TGA/DDS/PNM. |
| `heif_dec.py` | `pillow_heif` opener; embedded-thumbnail fast path; orientation via `original_orientation`; animated sequences capped at 300 with warning; MIME/format normalization for AVIF vs HEIC vs HEIF; errors wrapped as `DecodeError`. |
| `jxl_dec.py` | Registers `pillow_jxl`; handles native codestream and container; animated sequences capped at 300; orientation/ICC/EXIF through shared helpers; missing dependency raises `DecodeError(is_unsupported=True, missing_dependency="pillow-jxl-plugin")`. |
| `raw_dec.py` | `rawpy.imread`, `extract_thumb()` JPEG/BITMAP preview extraction, `postprocess(use_camera_wb=True, output_color=sRGB)`, optional `half_size`. Metadata `RAW (<EXT>)`, backend `rawpy (LibRaw)` or `LibRaw embedded preview`, support tier FULL normally / PARTIAL on preview fallback. Exposes 23 RAW extensions (CR2/CR3/NEF/NRW/ARW/SRF/SR2/DNG/RAF/ORF/RW2/RWL/PEF/SRW/MOS/MRW/ERF/3FR/KDC/DCR/X3F/IIQ/RWZ). |
| `hdr_dec.py` | EXR via OpenEXR channel mapping (handles grouped RGB/RGBA, per-channel R/G/B/A, Y grayscale, first-part fallback for multi-part; optional imagecodecs/imageio fallbacks if installed). Radiance HDR native parser supports `#?RADIANCE`/`#?RGBE`, FORMAT/EXPOSURE header, resolution axis orders (-Y/+Y, +X/-X, transposed), new-style adaptive RLE scanlines (width 8–32767), flat pixels, legacy `1,1,1,count` RLE, and validates truncation/overruns. |
| `svg_dec.py` | Reads bytes, gunzips `.svgz` or gzip magic, validates with `QSvgRenderer`, uses `defaultSize` (fallback 1024×1024), rasterizes with antialiasing into transparent RGBA. Target logic: full = up to 2048 px (upscales small vectors to at least 1024 px floor), thumbnail = 512 px. Invalid XML/gzip raises DecodeError. |
| `psd_xcf_dec.py` (PSD) | Tries `psd-tools` `PSDImage.open` → prefers stored merged composite `topil()` (fast), falls back to `composite()` with warning, then Pillow PSD fallback with warning and PARTIAL tier. Reports layer count, color mode, depth, ICC conversion. |
| `psd_xcf_dec.py` (XCF) | Native binary parser for `gimp xcf file` v001+ headers (version detection, properties skip, layer offset lists, hierarchy/level/tile pointers, RLE/zlib/None tile decompression, 8-bit RGB/RGBA/Gray/GrayA/Indexed, visibility/opacity/offset props, normal alpha compositing bottom-to-top). Emits warnings for masks, non-Normal blend mode, and skipped unsupported layer types. Raises for invalid dimensions, unsupported precision/compression/channel count, or truncated structure. Always reported as PARTIAL. |
| `qt_dec.py` | Last-resort `QImageReader` with `setAutoTransform(True)`, marked PARTIAL. |

### 4.6 Animation pipeline

- Decoders return `list[ImageFrame(image: QImage, duration_ms: int)]`; metadata records `is_animated`, `frame_count`, and warnings when truncated.
- `ImageCanvas.set_frames()` displays frame 0, starts a single-shot `QTimer` with `max(16, duration_ms)`, and advances cyclically (`_advance_frame`). `set_single_image()`/`show_message()` stop the timer and clear frames.
- Verified durations: animated GIF `[60,60,60]`, APNG `[50,50,50]`, WebP `[80,120,160]` (after the frame-copy fix).

---

## 5. Caching, concurrency, and performance design

### 5.1 `DecodedImageCache`

- Thread-safe `OrderedDict[(str(path), mtime)] → DecodedImage`.
- Byte budget = `main_window` `512 MiB`; item size = sum of `QImage.sizeInBytes()` across frames.
- `put()` evicts LRU entries until within budget; single items larger than budget are not cached. `get()` promotes recency. `invalidate(path)` drops all mtimes for a path. `mtime` in the key means modified files are never served stale.

### 5.2 `ThumbnailCache`

- In-memory LRU (`OrderedDict[(path, mtime)] → QImage`, default 1,500 items).
- Disk cache under `${XDG_CACHE_HOME:-~/.cache}/prismview/thumbnails/<sha256(resolved_path::mtime::thumb_size)>.png`, so entries are naturally invalidated by path/mtime/size changes.
- Falls back to `/tmp/prismview-thumbnails` if the XDG directory cannot be created. `put_from_image` scales with KeepAspectRatio + SmoothTransformation (160 px default) and writes PNG best-effort.

### 5.3 Workers (`core/workers.py`)

- `DecodeWorker(QRunnable)`: checks cache, calls `decode_image(thumbnail_hint=False)`, stores into cache, emits `finished(generation_id, path, decoded)` or `failed(generation_id, path, DecodeError)` for foreground work. Prefetch workers (`is_prefetch=True`) silently populate the cache without emitting UI signals. Catches unexpected exceptions into a `DecodeError` so the UI never hangs on a worker crash.
- `ThumbnailWorker(QRunnable)`: serves in-memory/disk cache or calls `decode_image(thumbnail_hint=True)`, caches, emits `ready(path, QImage)`. Exceptions are swallowed so a bad file does not stall the filmstrip.
- Thread pool: global `QThreadPool`, max threads clamped to `max(4, min(8, pool.maxThreadCount()))`.

### 5.4 MainWindow decode orchestration

- `_start_decode` increments `_generation_id`; cached images finish synchronously through the same handler, otherwise a `DecodeWorker` is queued.
- `_on_decode_finished` / `_on_decode_failed` ignore stale generations, ensuring rapid navigation never flashes an older image.
- `_prefetch_neighbors` queues index-1 and index+1 prefetch workers after each load.
- Results: 5,000×3,500 JPEG decodes in ~0.6 s and thumbnails in ~0.08 s on the test machine (generous test thresholds 8 s / 2 s); thumbnail must be faster than full decode. Raw KDC full decode ~0.15 s, embedded thumbnail ~0.004 s. A 2,000-file directory scan finishes <1 s (test threshold).
- Large-image responsiveness in dialogs: `EditImageDialog` builds a ≤960 px preview source, debounces control changes by 25 ms, computes previews on the scaled copy, and computes the full-resolution `result_image` only on `accept()` or property access. `CompareDialog` decodes each pane in a worker with its own generation counter and closes safely mid-decode. `BatchDialog` runs conversion in a `QThread`, disables Run/Close while busy, and blocks `reject()`/`closeEvent()` with an informational message until finished.

---

## 6. UI architecture

### 6.1 Main window layout

- Central widget: vertical stack of `ImageCanvas` (stretch 1), `_browse_bar` (search `QLineEdit`, sort `QComboBox`, ascending/descending `QToolButton`), and `FilmstripWidget` (fixed-height horizontal list). The browse bar is hidden when filmstrip is hidden and search is empty, but `Ctrl+F` reveals it and focuses/selects the search field.
- Right dock: `InfoPanel` (summary label, filter `QLineEdit`, two-column metadata table). Visibility is persisted.
- Top toolbar: Open, Folder, Prev, Next, Zoom-, Zoom+, Fit, 100%, Rotate L/R, Flip H/V, Favorite, Slideshow, Info, Filmstrip, Fullscreen, plus a "More ▾" popup menu.
- "More" menu: Save As, Edit, Copy Image, Compare, Batch Convert, Recent Files, Favorites, Canvas Background (checkerboard/dark/light/custom), Theme (dark/light). Recent/Favorites are repopulated on `aboutToShow` with `&` escaped as `&&`; dynamic lambdas capture the target path safely.

### 6.2 Canvas (`ui/canvas.py`)

- `QGraphicsView` + `QGraphicsScene` + `QGraphicsPixmapItem` with smooth pixmap transform, antialiasing, `ScrollHandDrag` pan, `AnchorUnderMouse` zoom, `AnchorViewCenter` resize anchor.
- Fit-to-window sets fit mode (re-fits on resize), never upscales above 100% for small images, and emits `zoom_changed`; `actual_size()` resets to 1.0; `zoom_by(factor)` clamps cumulative zoom to [0.02, 40]. Mouse wheel zooms by 1.15 in/out.
- Background modes: dark (`#141619`), light (`#f0f2f5`), custom `QColor`, or checkerboard (14 px tile drawn behind the image bounding rect by `drawBackground` when an image is present).
- Overlay `QLabel` shows open/drop hint, loading, or error messages; normal frame display hides it.
- `files_dropped` signal forwards dropped local paths to `MainWindow.open_paths`; `context_menu_requested` forwards global position to the main window's context menu.

### 6.3 Shortcut handling and focus isolation

- Window-level actions for Save (`Ctrl+S`), Edit (`E`), Copy (`Ctrl+C`) are added to the main window so they work while the canvas has focus, independent of the "More" popup.
- Single-key shortcuts (`F`, `1`, `0`, `E`, `T`, `I`, `B`, `H`, `V`, `[`, `]`, `F5`, `F11`, arrow/space/±, etc.) are Qt actions/shortcuts. To prevent them from firing while typing, `MainWindow.eventFilter` catches `ShortcutOverride` on the search field and info filter box: unmodified/shift keys are accepted as text input, and standard Ctrl editing chords (`A/C/V/X/Z/Y`, Backspace, Delete) are preserved while `Ctrl+F` is left to reach the shortcut. `_copy_or_copy_text()` checks the focused widget for a selected `QLineEdit`/`QPlainTextEdit`/`QTextEdit` and copies text; otherwise it copies the active image to the clipboard (verified in both cases).

### 6.4 Fullscreen

`toggle_fullscreen` snapshots visible chrome (`toolbar`, `statusbar`, `filmstrip`, `browse`, `info`) into `_fullscreen_prev_state` before hiding all chrome and calling `showFullScreen()`; leaving fullscreen restores that snapshot (or saved settings as fallback), clears the snapshot, updates checkable actions, and fits the image. Hiding during fullscreen never writes `show_filmstrip`/`show_info_panel` settings, so user preferences are preserved across fullscreen round-trips. `Esc` exits fullscreen first, otherwise stops slideshow.

### 6.5 Editing and export

- `rotate_current`/`flip_current` operate on the active `QImage` (edited image if present, else primary decoded image) and update the canvas without resetting zoom; edits are session-only (`_current_edited_qimage`).
- `EditImageDialog` supports crop X/Y/W/H, brightness/contrast/saturation sliders 0–200 (100 = neutral), optional resize with aspect lock, Reset All. Preview is clamped/scaled to the preview source; full result applies on the original source in order crop → B/C/S → resize. `transforms.adjust_bcs_qimage` returns the original image unchanged when all factors are 1.0, and neutral gray for saturation 0.
- `EXPORT_FORMATS`: PNG, JPEG, WebP, TIFF, BMP, AVIF, HEIC, JPEG XL, TGA, ICO, PPM. Alpha-bearing images are flattened onto white for JPEG/BMP/PPM. Quality applies to JPEG/WebP/AVIF/HEIC/JXL.
- `BatchDialog`: choose target format/quality, optional resize + keep aspect, output folder validation, progress bar updates, success/failure summary, per-file error list (first 10). `run_batch_convert` continues on per-file failures and records them.

### 6.6 Compare, info panel, filmstrip, themes

- `CompareDialog`: two `ImageCanvas` panes, Open Left/Right, Fit Both/100%, synchronized scrollbars and zoom transform when enabled. Workers emit `(is_left, generation, path, result)`; `_on_side_loaded` drops results if closed or superseded, removes workers from `_pending_workers`, shows decoded image or error overlay/label. Extension labels (`_EXT_LABELS`) give readable initial names (JPEG, TIFF, EXR, RAW (DNG), etc.) while loading.
- `InfoPanel`: summary label ("No image loaded" or format/dimensions/backend/tier), filter edit hides non-matching rows live, optional "Resolution" row using `format_dpi`, tabs of warnings/EXIF/file fields; `update_metadata` resets table to empty when no image.
- `FilmstripWidget`: horizontal list of items with path stored in `UserRole`, `ThumbnailWorker` driven icon fills, programmatic population/selection silent (signals blocked), user selection emits `image_selected`. Current item is scrolled into view.
- `themes.py`: `DARK_THEME` / `LIGHT_THEME` QSS plus `make_palette(theme)` (window #141619/#f5f6f8 etc.). `app.py` sets Fusion style; `_apply_theme` persists theme, sets app palette and stylesheet, and styles menus, scrollbars, group boxes, progress bars, tooltips, disabled states, primary buttons, etc.

---

## 7. Settings, CLI, and Linux integration

- **Settings** (`core/settings.py`): JSON at `${XDG_CONFIG_HOME:-~/.config}/prismview/settings.json` with fields `theme`, `background_mode`, `custom_bg_color`, `slideshow_interval_ms`, `show_filmstrip`, `show_info_panel`, `sort_by`, `sort_descending`, `recent_files` (max 20, dedup-promoted), `favorites`. Load ignores unknown keys and falls back to defaults on malformed JSON; save is best-effort (`OSError` ignored).
- **CLI** (`app.py`): positional `paths` (files/directories), `-f/--fullscreen`, `-s/--slideshow`, `--version`, `--help`. `file://` URIs are parsed with `urlparse` + `unquote` (spaces, `#`, `&`, UTF-8 work); plain paths are used as-is. `QApplication` sets `HighDpiScaleFactorRoundingPolicy.PassThrough`, Fusion style, application/desktop metadata; fullscreen is applied before/with show.
- **AppStream metadata** (`packaging/linux/io.github.prismview.PrismView.appdata.xml`): component id, summary/description, launchable desktop id, categories, keywords, release 1.0.0; validates with `appstreamcli validate --no-net` (pedantic 1) and is packaged by both `.deb` and AppImage.
- **Desktop entry** (`packaging/linux/io.github.prismview.PrismView.desktop`): `Exec=prismview %U`, `Icon=prismview`, `Terminal=false`, `StartupWMClass=PrismView`, categories Graphics/2DGraphics/RasterGraphics/Viewer/Photography, and MIME list spanning standard, vector, icon, next-gen, RAW, PSD, JP2, PNM, XCF. Validated with `desktop-file-validate` (test).
- **MIME XML** (`io.github.prismview.PrismView.mime.xml`): adds globs/subclasses for APNG, HEIC, JXL, Radiance HDR, Canon CR3, Pentax PEF. Parsed in tests.
- **Icon**: scalable `prismview.svg`.
- **User install/uninstall scripts**: install symlink `~/.local/bin/prismview → <repo>/bin/prismview`, copy desktop/icon/MIME files into `~/.local/share/...`, run `update-desktop-database`, `update-mime-database`, `gtk-update-icon-cache` if available; uninstall removes those files and refreshes caches. Tested end-to-end in an isolated `HOME`.

---

## 8. Packaging architecture

### 8.1 Launcher (`bin/prismview`)

Resolves its own real directory, then:
- **Packaged runtime layout** (`runtime/` or `/opt/prismview`): if `app/prismview` and `python/bin/python3.10` exist, sets `PYTHONHOME`, `PYTHONPATH=<root>/app:<root>/site-packages`, `LD_LIBRARY_PATH=<root>/lib:<root>/python/lib`, `QT_PLUGIN_PATH` and `QT_QPA_PLATFORM_PLUGIN_PATH` to bundled paths, then executes bundled Python `-m prismview.app "$@"`.
- **Dev layout**: otherwise executes `.venv/bin/python -m prismview.app` with `PYTHONPATH=<root>/src`.
- Exits with a clear error if neither exists.

### 8.2 Self-contained runtime (`packaging/build-runtime.sh`)

`build/runtime` (≈245 MB) layout:

```text
runtime/
├── bin/prismview                  # same launcher, detects runtime layout
├── app/prismview/...              # application source (byte-compiled)
├── python/bin/python3.10          # copied host CPython binary
├── python/lib/libpython3.10.so.1.0
├── python/lib/python3.10/         # trimmed stdlib (no tests/idle/tkinter/ensurepip/venv/
│                                  # unittest/distutils, etc.; byte-compiled)
├── site-packages/                 # Pillow, pillow-heif, pillow-jxl, rawpy, numpy, OpenEXR,
│                                  # psd-tools, attrs, exifread, typing_extensions, shiboken6,
│                                  # trimmed PySide6 (QtCore/Gui/Widgets/Svg/DBus/XcbQpa/
│                                  # OpenGL/Network/PrintSupport/SvgWidgets + ICU libs,
│                                  # platforms xcb/offscreen/minimal, platformthemes gtk3 +
│                                  # xdg portal, xcbgl, inputcontexts, qsvg imageformat,
│                                  # qsvgicon)
├── lib/libxcb-cursor.so.0*        # vendored MIT library + symlink
└── licenses/                      # dist-info licenses + libxcb-cursor.COPYRIGHT
```

The runtime is relocatable: no absolute `.venv` or host site-packages references. `build-runtime.sh` byte-compiles app, packages, and stdlib at the end. Re-run it after any source change; `deb`/`appimage` scripts only invoke it automatically when `build/runtime` is missing.

### 8.3 Debian package (`packaging/deb/build-deb.sh`)

- Stages runtime under `build/deb/prismview_1.0.0_amd64/opt/prismview`, wrapper `/usr/bin/prismview` (`exec /opt/prismview/bin/prismview "$@"`), desktop file, scalable SVG + 256 px PNG icons, AppStream metadata (`usr/share/metainfo`), and MIME XML.
- `DEBIAN/control`: `Package: prismview`, `Version: 1.0.0`, `Architecture: amd64`, `Section: graphics`, maintainer, description, `Installed-Size` computed from staging size.
- `Depends`: explicit list of system runtime libraries required by the bundled Qt/Python/decoders, derived from `ldd` on the runtime. No Python/Qt/system dev packages required.
- `postinst`/`postrm` refresh desktop, MIME, and icon caches (best-effort); `md5sums` generated for all `opt`/`usr` files; built root-owned with `dpkg-deb --build`.
- Output: `dist/prismview_1.0.0_amd64.deb` (≈58 MB; roughly 250 MB installed).

### 8.4 AppImage (`packaging/appimage/build-appimage.sh`)

- Stages AppDir under `build/appimage/PrismView.AppDir`: runtime under `opt/prismview`, top-level `.desktop`, `prismview.svg`, PNG `prismview.png`, `.DirIcon` symlink to the PNG (required by current appimagetool), AppStream metadata + icon/MIME copies under `usr/share`, and `AppRun` that resolves its directory and `exec`s `opt/prismview/bin/prismview "$@"`.
- Uses `appimagetool` if on `PATH`; else cached `build/tools/appimagetool-x86_64.AppImage`; downloads if absent. When FUSE is unavailable (as on this build host), extracts appimagetool and runs its `AppRun` directly.
- Output: `dist/PrismView-x86_64.AppImage` (≈71 MB). On hosts without FUSE, run with `APPIMAGE_EXTRACT_AND_RUN=1`.

### 8.5 Flatpak

Not implemented or built. `flatpak-builder` is not installed on the build host; this was treated as optional. The self-contained runtime layout would map naturally to a Flatpak `/app` prefix, but no manifest has been validated, so none is shipped.

---

## 9. Verification evidence

- **Test run:** `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q` → **98 passed, 0 warnings** (~11–13 s).
- **Decoders exercised with real files:** every format family in the matrix, including generated AVIF/HEIC/JXL/EXR/HDR/PSD/XCF fixtures, a real GIMP 2.10 two-layer RLE XCF (`tests/data/xcf_rle_layers.xcf`), and a real Kodak DC50 RAW (`tests/data/RAW_KODAK_DC50_KDC.kdc`) for both full sensor decode and embedded preview. A separate real-world DNG (`LC.dng`) was used to verify the explicit preview-fallback warning path (`PARTIAL`).
- **Accuracy checks:** JPEG EXIF orientations 1–8 pixel-exact vs. Pillow `exif_transpose`; ICC AdobeRGB/SMPTE-C max diff ≤1 vs. LittleCMS; 16-bit grayscale values; CMYK round-trip colors; HDR RGBE float reconstruction vs. formula; SVG sizing.
- **Robustness checks:** corrupt/empty/unsupported/truncated across PNG/JPEG/WebP/HEIF/AVIF/JXL/EXR/PSD/XCF/GIF and malformed SVG/SVGZ/HDR; invalid RAW; XCF blend-mode warning via header patch; batch busy-state and per-file failure handling; stale compare worker results ignored.
- **Packaging checks:** shell syntax (`bash -n`), `desktop-file-validate`, MIME XML parse, isolated-HOME install/uninstall, `.deb` info/contents, AppImage ELF header/size/executable, and runtime/package launch smoke tests (`--version`, `--help`, offscreen GUI startup, URI argument).
- **Website, Web App, and PWA checks:** `tests/test_website.py` validates local references, emoji-free site files, PWA manifest fields/icons, service-worker shell assets, and JS syntax. A headless Chromium (Playwright) smoke run loaded the landing page and `/app/`, loaded the demo gallery, verified navigation, zoom/fit/100%, rotation/flip, PNG export download, search, sort, filmstrip toggle, file-input open, explicit decode-error UI, service-worker offline reload and offline demo gallery, and desktop/mobile layouts.
- **Measured smoke performance:** see §5.4.

For per-format evidence and known gaps, see [FORMAT_COMPATIBILITY.md](FORMAT_COMPATIBILITY.md). For feature status, see [FEATURE_MATRIX.md](FEATURE_MATRIX.md).

---

## 10. Website and browser Web App (`docs/`)

The GitHub Pages site is a static, dependency-free presentation and web-app host; it has no build step.

- `docs/index.html` — landing page with responsive dark palette and bright cyan/blue/violet/magenta/lime accents, inline SVG icons (no emoji), screenshots, format table, desktop install commands, docs links, and PWA install prompt handling. Registers `docs/sw.js`.
- `docs/app/` — PrismView Web, a self-contained browser image viewer:
  - `index.html` defines the app shell (toolbar, canvas, inspector, filmstrip, status bar, SVG symbol sprite, hidden file/folder inputs).
  - `style.css` implements the dark app layout with checkerboard canvas, bright accent states, responsive inspector overlay/drawer under 860 px, and compact toolbar under 1120 px.
  - `app.js` handles local file/folder selection, recursive drag-and-drop directory traversal, a fetched/cached demo set, object-URL lifecycle, browser image decode with stale-load tokens, CSS-transform zoom/pan/rotate/flip, cursor-anchored wheel zoom, fit/100%, PNG export via canvas, search/sort, filmstrip selection, info rows, slideshow, fullscreen, keyboard shortcuts, and explicit decode-error UI. Files never leave the browser; there is no upload endpoint or external JS dependency.
- `docs/manifest.webmanifest` — installable PWA metadata (`start_url: ./app/`, `scope: ./`, `display: standalone`, 192/512 icons plus maskable 512 icon).
- `docs/sw.js` — service worker that precaches the landing page, web-app shell, icons/screenshots, and demo images; uses network-first navigation with cached app-shell fallback and cache-first static assets for offline use.
- `docs/samples/` — bundled demo images (generated landscape/scene fixtures) used by the "Try demo images" action and cached by the service worker.

The Web App is intentionally scoped to browser-native decoders (JPEG, PNG/APNG, GIF, WebP, SVG, BMP, ICO, AVIF, and HEIC only where the browser supports it). It does not attempt to replace the desktop decoder pipeline; unsupported files show a clear error panel with a link to the desktop download section.
