#!/usr/bin/env bash
# Assemble a trimmed, relocatable PrismView runtime in build/runtime.
#
# Layout:
#   runtime/bin/prismview          launcher (universal dev/runtime script)
#   runtime/app/prismview/...      application source
#   runtime/python/...             bundled CPython 3.10 + trimmed stdlib
#   runtime/site-packages/...      trimmed Python dependencies
#   runtime/lib/libxcb-cursor.so*  bundled XCB cursor library (MIT)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3.10}"
PYTHON_LIBDIR="/usr/lib/x86_64-linux-gnu"
PYTHON_STDLIB="/usr/lib/python3.10"
VENV_SP="$ROOT_DIR/.venv/lib/python3.10/site-packages"
RUNTIME="$ROOT_DIR/build/runtime"

if [ ! -d "$VENV_SP/PySide6" ]; then
  echo "Missing development virtualenv at $ROOT_DIR/.venv; run: python3.10 -m venv .venv && .venv/bin/pip install -e '.[dev]'" >&2
  exit 1
fi

rm -rf "$RUNTIME"
mkdir -p "$RUNTIME"/{bin,app,python/bin,python/lib,site-packages,lib,licenses}

echo "[1/5] Copying application source..."
cp -a "$ROOT_DIR/src/prismview" "$RUNTIME/app/"
find "$RUNTIME/app" -type d -name __pycache__ -prune -exec rm -rf {} +
cp "$ROOT_DIR/bin/prismview" "$RUNTIME/bin/prismview"
chmod 755 "$RUNTIME/bin/prismview"

echo "[2/5] Copying bundled CPython 3.10 runtime..."
mkdir -p "$RUNTIME/python/bin" "$RUNTIME/python/lib/python3.10"
cp "$PYTHON_BIN" "$RUNTIME/python/bin/python3.10"
cp -L "$PYTHON_LIBDIR/libpython3.10.so.1.0" "$RUNTIME/python/lib/"
# Trimmed standard library: keep everything the app / third-party wheels need,
# drop test suites, IDLE, Tk, ensurepip, build configs and tutorial data.
tar -C "$PYTHON_STDLIB" \
    --exclude='config-3.10-*' \
    --exclude='test' --exclude='idlelib' --exclude='tkinter' \
    --exclude='turtledemo' --exclude='turtle.py' --exclude='ensurepip' \
    --exclude='lib2to3' --exclude='pydoc_data' --exclude='distutils' \
    --exclude='unittest' --exclude='venv' --exclude='sitecustomize.py' \
    --exclude='dist-packages' --exclude='__pycache__' \
    --exclude='lib-dynload/_test*.so' --exclude='lib-dynload/xxlimited*.so' \
    --exclude='lib-dynload/_ctypes_test*.so' --exclude='lib-dynload/_xxtestfuzz*.so' \
    -cf - . | tar -C "$RUNTIME/python/lib/python3.10" -xf -
# Remove optional lib-dynload modules that link against GUI/X libraries not
# guaranteed to exist on minimal desktops.
rm -f "$RUNTIME/python/lib/python3.10/lib-dynload"/_tkinter*.so \
      "$RUNTIME/python/lib/python3.10/lib-dynload"/_curses*.so \
      "$RUNTIME/python/lib/python3.10/lib-dynload"/_crypt*.so 2>/dev/null || true

echo "[3/5] Copying trimmed Python packages..."
copy_pkg() {
  local name="$1"
  if [ -e "$VENV_SP/$name" ]; then
    cp -a "$VENV_SP/$name" "$RUNTIME/site-packages/"
  else
    echo "  warning: $name not found in venv" >&2
  fi
}
for pkg in PIL pillow.libs pillow_heif pillow_heif.libs pillow_jxl \
           rawpy rawpy.libs numpy numpy.libs OpenEXR.cpython-310-x86_64-linux-gnu.so \
           psd_tools attr attrs exifread typing_extensions.py shiboken6; do
  copy_pkg "$pkg"
done
# Remove bundled test suites if a wheel shipped them.
find "$RUNTIME/site-packages" -maxdepth 3 -type d -name tests -prune -exec rm -rf {} + 2>/dev/null || true

# --- Trimmed PySide6 -------------------------------------------------------
PS="$RUNTIME/site-packages/PySide6"
mkdir -p "$PS/Qt/lib" "$PS/Qt/plugins/platforms" "$PS/Qt/plugins/platformthemes" \
         "$PS/Qt/plugins/xcbglintegrations" "$PS/Qt/plugins/platforminputcontexts" \
         "$PS/Qt/plugins/imageformats" "$PS/Qt/plugins/iconengines" \
         "$PS/Qt/plugins/egldeviceintegrations"
SRC_PS="$VENV_SP/PySide6"
cp -a "$SRC_PS/__init__.py" "$SRC_PS/_config.py" "$SRC_PS/_git_pyside_version.py" "$PS/" 2>/dev/null || true
cp -a "$SRC_PS"/QtCore.abi3.so "$SRC_PS"/QtGui.abi3.so "$SRC_PS"/QtWidgets.abi3.so \
      "$SRC_PS"/QtSvg.abi3.so "$SRC_PS"/libpyside6.abi3.so.* "$PS/" 2>/dev/null || true
cp -a "$SRC_PS"/Qt/lib/libQt6Core.so.6* "$SRC_PS"/Qt/lib/libQt6Gui.so.6* \
      "$SRC_PS"/Qt/lib/libQt6Widgets.so.6* "$SRC_PS"/Qt/lib/libQt6Svg.so.6* \
      "$SRC_PS"/Qt/lib/libQt6DBus.so.6* "$SRC_PS"/Qt/lib/libQt6XcbQpa.so.6* \
      "$SRC_PS"/Qt/lib/libQt6OpenGL.so.6* "$SRC_PS"/Qt/lib/libQt6Network.so.6* \
      "$SRC_PS"/Qt/lib/libQt6PrintSupport.so.6* "$SRC_PS"/Qt/lib/libQt6SvgWidgets.so.6* \
      "$SRC_PS"/Qt/lib/libicu*.so.* "$SRC_PS"/Qt/lib/libQt6EglFSDeviceIntegration.so.6* \
      "$PS/Qt/lib/" 2>/dev/null || true
# Drop unneeded duplicated ICU data/symlink clutter only if huge and unused;
# keep libicudata (needed by QtCore). Only the Qt/ICU libraries listed above
# are required; do not copy the wheel's multimedia/WebEngine libraries.
cp -a "$SRC_PS/Qt/plugins/platforms/libqxcb.so" \
      "$SRC_PS/Qt/plugins/platforms/libqoffscreen.so" \
      "$SRC_PS/Qt/plugins/platforms/libqminimal.so" "$PS/Qt/plugins/platforms/"
cp -a "$SRC_PS/Qt/plugins/platformthemes/libqgtk3.so" \
      "$SRC_PS/Qt/plugins/platformthemes/libqxdgdesktopportal.so" "$PS/Qt/plugins/platformthemes/" 2>/dev/null || true
cp -a "$SRC_PS/Qt/plugins/xcbglintegrations/libqxcb-glx-integration.so" \
      "$SRC_PS/Qt/plugins/xcbglintegrations/libqxcb-egl-integration.so" \
      "$PS/Qt/plugins/xcbglintegrations/" 2>/dev/null || true
cp -a "$SRC_PS/Qt/plugins/platforminputcontexts/libcomposeplatforminputcontextplugin.so" \
      "$SRC_PS/Qt/plugins/platforminputcontexts/libibusplatforminputcontextplugin.so" \
      "$PS/Qt/plugins/platforminputcontexts/" 2>/dev/null || true
cp -a "$SRC_PS/Qt/plugins/imageformats/libqsvg.so" "$PS/Qt/plugins/imageformats/" 2>/dev/null || true
cp -a "$SRC_PS/Qt/plugins/iconengines/libqsvgicon.so" "$PS/Qt/plugins/iconengines/" 2>/dev/null || true

# Copy license metadata for attribution (not required at runtime).
for d in "$VENV_SP"/*.dist-info; do
  name="$(basename "$d")"
  case "$name" in
    pyside6_addons*|pyside6_pdf*|pyside6_webengine*|pytest*|iniconfig*|pluggy*|pygments*|pip-*|setuptools-*|imagecodecs*|imageio*) continue ;;
  esac
  mkdir -p "$RUNTIME/licenses/$name"
  cp -a "$d/METADATA" "$d/LICENSE"* "$d/licenses" "$RUNTIME/licenses/$name/" 2>/dev/null || true
done

echo "[4/5] Bundling XCB cursor support..."
if [ -f "$SCRIPT_DIR/vendor/libxcb-cursor.so.0.0.0" ]; then
  cp "$SCRIPT_DIR/vendor/libxcb-cursor.so.0.0.0" "$RUNTIME/lib/"
  ln -sf libxcb-cursor.so.0.0.0 "$RUNTIME/lib/libxcb-cursor.so.0"
  cp "$SCRIPT_DIR/vendor/libxcb-cursor.COPYRIGHT" "$RUNTIME/licenses/" 2>/dev/null || true
fi

echo "[5/5] Byte-compiling runtime for faster startup..."
"$RUNTIME/bin/prismview" --version >/dev/null 2>&1 || true
find "$RUNTIME/app" "$RUNTIME/site-packages" -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
PYTHONHOME="$RUNTIME/python" "$RUNTIME/python/bin/python3.10" -m compileall -q -j0 \
  "$RUNTIME/app" "$RUNTIME/site-packages" "$RUNTIME/python/lib/python3.10" >/dev/null 2>&1 || true

echo "Runtime assembled at: $RUNTIME ($(du -sh "$RUNTIME" | cut -f1))"
