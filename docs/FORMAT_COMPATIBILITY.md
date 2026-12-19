# PrismView — Format Compatibility Report

**Evidence basis:** the automated suite (`QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q` → **98 passed**) on Zorin OS 17.3 (Ubuntu 22.04 base), x86_64, plus the explicitly noted manual probes. Formats are only listed as supported when a real file was decoded; gaps and untested variants are called out rather than hidden.

**Support tiers** (stored in `ImageMetadata.support_tier` and shown in the info panel):

- **FULL** — normal decode path works and is covered by tests or real-file verification. Optional next-gen backends report **OPTIONAL** if their library is missing at runtime; the bundled `.deb`/AppImage include them.
- **PARTIAL** — decodes with documented limitations and/or explicit warnings (XCF, PSD Pillow/merge fallback, RAW preview fallback, Qt fallback).
- **OPTIONAL** — reported for formats whose backend library is absent; decode raises `DecodeError` with `missing_dependency` rather than guessing.

`thumbnail_hint=True` is the filmstrip/prefetch path: JPEG uses DCT draft scaling, HEIF tries the embedded thumbnail, RAW uses LibRaw's embedded preview, SVG renders at 512 px, and results are capped at 512 px long side.

**Web App note:** the hosted browser app (`docs/app/`) uses the browser's own image decoders, not the desktop pipeline in this report. It supports the browser-decodable subset — JPEG, PNG/APNG, GIF, WebP, SVG, BMP, ICO and AVIF (HEIC where the browser supports it) — and shows an explicit decode-error panel for anything the browser cannot decode. It does not claim desktop-level format, EXIF/ICC, or layered-format coverage.

---

## 1. Standard raster & legacy formats

| Format | Extensions | Backend | Tier | EXIF orientation | ICC / color | Verified evidence & limitations |
|---|---|---|---|---|---|---|
| **JPEG** | `.jpg .jpeg .jpe .jfif` | Pillow (libjpeg-turbo) | FULL | 1–8 applied | ICC → sRGB; CMYK tested | All 8 orientations pixel-exact vs. Pillow `exif_transpose`; CMYK JPEG decodes to expected RGB; DPI/EXIF Make/Orientation extraction; corrupt and truncated files raise `DecodeError`; DCT draft thumbnail. |
| **PNG** | `.png` | Pillow | FULL | Pillow EXIF handling (not separately orientation-tested for PNG) | ICC matrix transform verified | RGBA alpha preserved; indexed palette + `tRNS` alpha verified; 16-bit grayscale scales `0→0, 32768→128, 65535→255`; PNG with embedded AdobeRGB1998/SMPTE-C-RGB profiles matches LittleCMS within ≤1; truncated PNG raises. |
| **WebP** | `.webp` | Pillow | FULL | 3/6/8 output dimensions verified | Shared Pillow ICC/color path | Animated WebP preserves 3 frames, RGB colors, durations `[80, 120, 160]`; RGBA fixture; EXIF orientation 3/6/8 dims match expectation; truncated raises. |
| **GIF** | `.gif` | Pillow | FULL | N/A | Shared Pillow path | Animated 3-frame fixture with durations `[60, 60, 60]`, `frame_count=3`; truncated GIF raises. |
| **BMP** | `.bmp .dib` | Pillow | FULL | N/A | Shared Pillow path | 64×48 RGB fixture; `.dib` shares Pillow plugin routing (not separately fixture-tested). |
| **TIFF** | `.tif .tiff` | Pillow (libtiff) | FULL | Pillow EXIF handling (not separately orientation-tested for TIFF) | ICC via shared path; CMYK tested | RGB fixture; CMYK TIFF returns expected RGB; 16-bit grayscale TIFF scales correctly and survives `thumbnail_hint`; multi-page not specifically tested. |
| **ICO / CUR** | `.ico .cur` | Pillow | FULL | N/A | Shared Pillow path | ICO fixture (32×32 RGBA) decodes; `.cur` routed to the same Pillow plugin (no separate automated fixture). |
| **ICNS** | `.icns` | Pillow | FULL | N/A | Shared Pillow path | 32×32 fixture decodes to QImage. |
| **TGA** | `.tga .icb .vda .vst` | Pillow | FULL | N/A | Shared Pillow path | RGBA `.tga` fixture decodes; `.icb/.vda/.vst` routed by Pillow extension set (not separately fixture-tested). |
| **DDS** | `.dds` | Pillow | FULL | N/A | Shared Pillow path | Minimal uncompressed 32-bit BGRA DDS fixture decodes with alpha. Block-compressed/BCn and DX10-header DDS depend on Pillow build support and are **not covered** by automated tests. |
| **JPEG 2000** | `.jp2 .j2k .j2c .jpc .jpf .jpx` | Pillow (OpenJPEG) | FULL | N/A | Shared Pillow path | Boxed `.jp2` fixture decodes; other raw codestream extensions route to Pillow but are not separately tested. |
| **PNM family** | `.pnm .pbm .pgm .ppm` | Pillow | FULL | N/A | Shared Pillow path | `.ppm` RGB, `.pgm` grayscale, `.pbm` 1-bit fixtures decode. `.pfm` is **not claimed** and was removed from the format spec. |
| **QOI** | `.qoi` | Pillow | FULL | N/A | Shared Pillow path | 64×48 RGB fixture decodes; MIME `image/qoi`. |
| **PCX** | `.pcx` | Pillow | FULL | N/A | Shared Pillow path | 64×48 RGB fixture decodes; magic sniff `0x0A` + version supported. |
| **SGI** | `.sgi .rgb .bw` | Pillow | FULL | N/A | Shared Pillow path | 64×48 RGB fixture decodes; `.rgb/.bw` use the same plugin (not separately fixture-tested). |
| **XBM / XPM** | `.xbm .xpm` | Pillow | FULL | N/A | Shared Pillow path | 32×24 1-bit XBM fixture decodes; 16×16 XPM fixture verified red/green pixel colors. XPM is **read-only** in Pillow (no export). |

## 2. Animated formats

| Format | Extensions | Backend | Tier | Animation evidence | Notes / limits |
|---|---|---|---|---|---|
| **APNG** | `.apng .png` (with `acTL`) | Pillow | FULL | 3 frames, durations `[50, 50, 50]`, MIME `image/apng` | Detected from Pillow `n_frames > 1`; truncated APNG/PNG raises. |
| **Animated GIF** | `.gif` | Pillow | FULL | 3 frames, `[60, 60, 60]` | See GIF row. |
| **Animated WebP** | `.webp` | Pillow | FULL | 3 frames, `[80, 120, 160]`, colors verified | Duration bug fixed by copying each frame before reading `info["duration"]`. |
| **Animated HEIF/AVIF** | `.heic .heif .hif .avif .avifs` | pillow-heif (libheif) | FULL (OPTIONAL if backend missing) | Sequence loop implemented, durations read from copied frames, max 300 frames with truncation warning | Static HEIC and AVIF fixtures are automated; **animated HEIF/AVIF playback is not covered by an automated test**. |
| **Animated JPEG XL** | `.jxl` | pillow-jxl-plugin (libjxl) | FULL (OPTIONAL if backend missing) | Sequence loop implemented, durations from copied frames, max 300 frames with warning | Static JXL fixture and orientation are automated; **animated JXL is not covered by an automated test**. |

Frame delay playback in `ImageCanvas` applies `max(16, duration_ms)` per frame and loops.

## 3. Vector and next-generation formats

| Format | Extensions | Backend | Tier | EXIF orientation | ICC / color | Verified evidence & limitations |
|---|---|---|---|---|---|---|
| **SVG / SVGZ** | `.svg .svgz` | QtSvg `QSvgRenderer` | FULL | N/A | Rendered directly to sRGB RGBA; no ICC pipeline | 4000×2000 vector → 2048×1024 full / 512×256 thumbnail; 120×80 vector → 1024×683 full / 512×341 thumbnail (antialiased model). Transparent RGBA; gzip SVGZ decompressed; invalid XML and bad gzip raise `DecodeError`. Scripts/SVG animation ignored; raster ceiling 2048 px. |
| **AVIF** | `.avif .avifs` | pillow-heif (libheif) | FULL, else OPTIONAL | 3/6/8 dimensions verified | Shared HEIF color conversion path (ICC via `convert_pil_to_srgb`) | 64×48 fixture; truncated AVIF raises; magic brand `avif`/`avis`; thumbnail fast path uses embedded thumbnail when present. |
| **HEIC / HEIF** | `.heic .heif .hif` | pillow-heif (libheif) | FULL, else OPTIONAL | `original_orientation` re-applied; 3/6/8 automated (1–8 manually verified) | Shared HEIF color conversion path | HEIC fixture; truncated raises; magic brands `heic/heix/hevc/hevx/mif1/msf1/heim/heis/hevm/hevs`; embedded-thumbnail fast path. |
| **JPEG XL** | `.jxl` | pillow-jxl-plugin (libjxl) | FULL, else OPTIONAL | 3/6/8 dimensions verified | Shared Pillow ICC conversion | 64×48 fixture; native codestream magic `ff 0a` and container signature sniffed; truncated raises; missing plugin raises with `missing_dependency="pillow-jxl-plugin"`. |

## 4. Camera RAW

| Format family | Extensions routed to LibRaw | Backend | Tier | Verified evidence & limitations |
|---|---|---|---|---|
| **Camera RAW** (23 extensions) | `.cr2 .cr3 .nef .nrw .arw .srf .sr2 .dng .raf .orf .rw2 .rwl .pef .srw .mos .mrw .erf .3fr .kdc .dcr .x3f .iiq .rwz` | rawpy (LibRaw) | FULL normally; PARTIAL + explicit warning for embedded-preview fallback | **Real Kodak DC50 KDC** (`tests/data/RAW_KODAK_DC50_KDC.kdc`): full sensor decode 768×512, metadata `RAW (KDC)`, backend `rawpy (LibRaw)`, FULL, bit depth 16, Kodak EXIF model; `thumbnail_hint` returns LibRaw embedded preview 96×64, backend `LibRaw embedded preview`, no warnings. **Real DNG** (`LC.dng`, manual): sensor decode failed, app displayed 4080×2298 embedded JPEG preview with backend `LibRaw embedded preview (sensor decode failed)`, tier PARTIAL and an explicit warning (~2.5 s full, 512×288 thumbnail ~0.55 s). Invalid `.cr2` bytes raise `DecodeError`. RAW extensions are authoritative before TIFF magic routing. **Not tested on physical CR2/CR3/NEF/ARW/RAF/ORF/RW2/PEF/SRW/etc. files** — behavior for those camera models is whatever LibRaw supports; unsupported/corrupt sensor data will use the preview fallback warning or raise if no preview exists. |

## 5. HDR, layered, and special formats

| Format | Extensions | Backend | Tier | Verified evidence & limitations |
|---|---|---|---|---|
| **EXR** | `.exr` | OpenEXR Python (`OpenEXR.File`), optional imagecodecs/imageio fallbacks in dev venv | FULL (OPTIONAL only if no EXR backend exists) | 48×32 half-float RGB EXR fixture decodes via OpenEXR, backend `OpenEXR`, FULL, warning that HDR was tone-mapped. Truncated EXR raises. Tone mapping is Reinhard `x/(1+x)` + gamma 1/2.2 to 8-bit sRGB; no exposure controls. Multi-part/layer channels code path exists (first part fallback) but automated fixture is single-part. |
| **Radiance HDR** | `.hdr .rgbe .pic` | **PrismView native Radiance RGBE** decoder (production); imagecodecs/imageio fallbacks only if native fails in dev | FULL | `env.hdr` fixture generated with imagecodecs decodes through the native backend with tone-mapping warning. Unit tests verify flat pixels, legacy `1,1,1,count` RLE, new-style adaptive RLE per-channel scanlines, +Y flip, -X horizontal flip, and expected float RGB values; corrupt/truncated data raises `DecodeError`. `EXPOSURE` header and transposed `+X/-X … -Y/+Y` axis order are parsed in code but not separately unit-tested. No `imagecodecs` dependency in production runtime. |
| **PSD / PSB** | `.psd .psb` | psd-tools (primary); Pillow fallback | FULL with psd-tools; PARTIAL on Pillow fallback or composite-render warnings | Flattened 32×32 RGB PSD fixture decodes; truncated PSD raises. Implementation prefers the stored merged composite (`topil()`), falls back to `composite()` and then Pillow with warnings; reports layer count/color mode/depth. Layers are flattened, not browsable; multi-layer/PSB real files are **not covered** by an automated test on this host. |
| **XCF** | `.xcf` | PrismView native XCF parser | **PARTIAL** | **Real GIMP 2.10 two-layer RLE XCF** (`tests/data/xcf_rle_layers.xcf`, 130×90): white background + 100×80 red layer at 60% opacity, offset (15, 5). Verified metadata `XCF`, backend `PrismView Native XCF`, PARTIAL, `Layers=2`, no alpha in final composite; corner pixels white and overlap pixels `(255, 102, 102)`. Synthetic uncompressed (None) XCF fixture also decodes. Patching the layer blend-mode property to Multiply (3) produces a warning that non-normal blend modes are composited as Normal. Truncated XCF raises `DecodeError`; invalid dimensions raise. **Supported:** 8-bit RGB/RGBA/Gray/GrayA/Indexed layers, None/zlib/RLE tile decompression, layer order, offsets, opacity, visibility, Normal alpha compositing. **Not supported / warned:** layer masks (ignored, warning), non-Normal blend modes (composited as Normal, warning), unsupported layer types (skipped, warning), layer groups, 16/32-bit precision, other channel layouts (raise). The zlib tile code path is implemented but not validated against a real GIMP file (GIMP 2.10 script-fu could only produce RLE in this environment). |

## 6. Export / conversion formats

`EXPORT_FORMATS` in `core/converter.py` and `save_qimage` were tested by exporting an RGBA 64×48 fixture and decoding every output back:

| Output | Extension | Notes |
|---|---|---|
| PNG | `.png` | Lossless, alpha preserved |
| JPEG | `.jpg` | Quality parameter; alpha flattened onto white (verified) |
| WebP | `.webp` | Quality parameter |
| TIFF | `.tiff` | Lossless |
| BMP | `.bmp` | Alpha flattened onto white |
| AVIF | `.avif` | Quality parameter via pillow-heif |
| HEIC | `.heic` | Quality parameter via pillow-heif |
| JPEG XL | `.jxl` | Quality parameter via pillow-jxl-plugin |
| TGA | `.tga` | Lossless |
| ICO | `.ico` | Pillow resizes/writes icon container |
| PPM | `.ppm` | Alpha flattened onto white |

XPM is read-only in Pillow; XCF/PSD/EXR/HDR are not offered as export targets. Batch convert uses the same encoder path with optional resize (aspect lock default on) and records per-file failures.

## 7. Error handling & robustness matrix

| Case | Behavior | Evidence |
|---|---|---|
| Missing file / directory but not file / empty file | `DecodeError` with clear user message before decoder dispatch | `test_corrupted_empty_and_unsupported_fail_cleanly`, UI missing-file overlay test |
| Corrupt JPEG, random bytes | `DecodeError`; never shows partial garbage (`LOAD_TRUNCATED_IMAGES=False`) | Decoder tests |
| Truncated PNG/JPEG/WebP/HEIC/AVIF/JXL/EXR/PSD/XCF/GIF | `DecodeError` | `test_truncated_and_malformed_files_raise_cleanly` |
| Malformed SVG / bad gzip SVGZ | `DecodeError` | same test |
| Corrupt/truncated Radiance HDR | `DecodeError` (native parser ValueError wrapped) | HDR tests |
| Invalid RAW bytes | `DecodeError` | RAW test |
| Unsupported unknown extension | `DecodeError(is_unsupported=True)` after Pillow + Qt fallback | decoder tests |
| Oversized decompression-bomb images | `DecodeError` (Pillow bomb guard) | code path in `pillow_dec.py` (not fixture-tested with a real bomb) |
| Decoder backend missing | `DecodeError(is_unsupported=True, missing_dependency=...)`; format tier reports OPTIONAL | HEIF/JXL/RAW dependency guards |
| RAW sensor failure with embedded preview | Preview shown, tier PARTIAL, explicit warning | manual `LC.dng` verification; code path |
| XCF non-normal blend / mask / unsupported layer | Decode continues where possible, warnings recorded in metadata/info panel | patched-blend automated test; real RLE fixture |
| Stale async decode / compare result | Ignored by generation counter (and `_closed` in compare dialog) | UI extended tests |
