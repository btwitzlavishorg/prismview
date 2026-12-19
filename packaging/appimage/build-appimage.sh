#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
RUNTIME="$ROOT_DIR/build/runtime"
APPDIR="$ROOT_DIR/build/appimage/PrismView.AppDir"
DIST="$ROOT_DIR/dist"
TOOLS="$ROOT_DIR/build/tools"
APPIMAGETOOL="$TOOLS/appimagetool-x86_64.AppImage"

if [ ! -d "$RUNTIME/site-packages" ] || [ ! -x "$RUNTIME/bin/prismview" ]; then
  bash "$ROOT_DIR/packaging/build-runtime.sh"
fi

rm -rf "$APPDIR"
mkdir -p "$APPDIR/opt/prismview" \
         "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/scalable/apps" \
         "$APPDIR/usr/share/icons/hicolor/256x256/apps" \
         "$APPDIR/usr/share/metainfo" \
         "$APPDIR/usr/share/mime/packages" \
         "$DIST"
cp -a "$RUNTIME/." "$APPDIR/opt/prismview/"
chmod 755 "$APPDIR/opt/prismview/bin/prismview"

cp "$ROOT_DIR/packaging/linux/io.github.prismview.PrismView.desktop" "$APPDIR/io.github.prismview.PrismView.desktop"
cp "$ROOT_DIR/packaging/linux/io.github.prismview.PrismView.desktop" "$APPDIR/usr/share/applications/"
cp "$ROOT_DIR/packaging/linux/io.github.prismview.PrismView.appdata.xml" "$APPDIR/usr/share/metainfo/"
cp "$ROOT_DIR/packaging/linux/prismview.svg" "$APPDIR/prismview.svg"
cp "$ROOT_DIR/packaging/linux/prismview-256.png" "$APPDIR/prismview.png"
cp "$ROOT_DIR/packaging/linux/prismview.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/prismview.svg"
cp "$ROOT_DIR/packaging/linux/prismview-256.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/prismview.png"
cp "$ROOT_DIR/packaging/linux/io.github.prismview.PrismView.mime.xml" "$APPDIR/usr/share/mime/packages/"
ln -sf prismview.png "$APPDIR/.DirIcon"

cat > "$APPDIR/AppRun" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/opt/prismview/bin/prismview" "$@"
EOF
chmod 755 "$APPDIR/AppRun"

if ! command -v appimagetool >/dev/null 2>&1 && [ ! -x "$APPIMAGETOOL" ]; then
  mkdir -p "$TOOLS"
  echo "Downloading appimagetool..."
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL -o "$APPIMAGETOOL" "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage" || true
  elif command -v wget >/dev/null 2>&1; then
    wget -qO "$APPIMAGETOOL" "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage" || true
  fi
  [ -s "$APPIMAGETOOL" ] && chmod +x "$APPIMAGETOOL" || true
fi

build_appimage() {
  if command -v appimagetool >/dev/null 2>&1; then
    ARCH=x86_64 appimagetool "$APPDIR" "$DIST/PrismView-x86_64.AppImage"
  elif [ -x "$APPIMAGETOOL" ]; then
    if [ -e /dev/fuse ] && "$APPIMAGETOOL" --version >/dev/null 2>&1; then
      ARCH=x86_64 "$APPIMAGETOOL" "$APPDIR" "$DIST/PrismView-x86_64.AppImage"
    else
      # FUSE is unavailable in build containers; extract and run the tool directly.
      local extract_dir="$TOOLS/appimagetool-extracted"
      rm -rf "$extract_dir"
      mkdir -p "$extract_dir"
      ( cd "$extract_dir" && "$APPIMAGETOOL" --appimage-extract >/dev/null )
      ARCH=x86_64 "$extract_dir/squashfs-root/AppRun" "$APPDIR" "$DIST/PrismView-x86_64.AppImage"
    fi
  else
    echo "appimagetool is unavailable; prepared portable AppDir at $APPDIR (run $APPDIR/AppRun directly)." >&2
    return 1
  fi
}

if build_appimage; then
  echo "Built AppImage: $DIST/PrismView-x86_64.AppImage ($(du -h "$DIST/PrismView-x86_64.AppImage" | cut -f1))"
fi
