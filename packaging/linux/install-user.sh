#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

mkdir -p "$HOME/.local/bin" \
         "$HOME/.local/share/applications" \
         "$HOME/.local/share/icons/hicolor/scalable/apps" \
         "$HOME/.local/share/icons/hicolor/256x256/apps" \
         "$HOME/.local/share/metainfo" \
         "$HOME/.local/share/mime/packages"

chmod +x "$ROOT_DIR/bin/prismview"
ln -sf "$ROOT_DIR/bin/prismview" "$HOME/.local/bin/prismview"
cp "$SCRIPT_DIR/io.github.prismview.PrismView.desktop" "$HOME/.local/share/applications/"
cp "$SCRIPT_DIR/io.github.prismview.PrismView.appdata.xml" "$HOME/.local/share/metainfo/"
cp "$SCRIPT_DIR/prismview.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/prismview.svg"
cp "$SCRIPT_DIR/prismview-256.png" "$HOME/.local/share/icons/hicolor/256x256/apps/prismview.png"
cp "$SCRIPT_DIR/io.github.prismview.PrismView.mime.xml" "$HOME/.local/share/mime/packages/"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q "$HOME/.local/share/applications" || true
fi
if command -v update-mime-database >/dev/null 2>&1; then
  update-mime-database "$HOME/.local/share/mime" || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -f -t "$HOME/.local/share/icons/hicolor" || true
fi

echo "PrismView installed for user $USER."
echo "  Binary:  $HOME/.local/bin/prismview"
echo "  Desktop: $HOME/.local/share/applications/io.github.prismview.PrismView.desktop"
echo "  Icon:    $HOME/.local/share/icons/hicolor/scalable/apps/prismview.svg"
echo "           $HOME/.local/share/icons/hicolor/256x256/apps/prismview.png"
echo "  AppData: $HOME/.local/share/metainfo/io.github.prismview.PrismView.appdata.xml"
echo "  MIME:    $HOME/.local/share/mime/packages/io.github.prismview.PrismView.mime.xml"
