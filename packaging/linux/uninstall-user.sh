#!/usr/bin/env bash
set -euo pipefail

rm -f "$HOME/.local/bin/prismview"
rm -f "$HOME/.local/share/applications/io.github.prismview.PrismView.desktop"
rm -f "$HOME/.local/share/metainfo/io.github.prismview.PrismView.appdata.xml"
rm -f "$HOME/.local/share/icons/hicolor/scalable/apps/prismview.svg"
rm -f "$HOME/.local/share/icons/hicolor/256x256/apps/prismview.png"
rm -f "$HOME/.local/share/mime/packages/io.github.prismview.PrismView.mime.xml"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q "$HOME/.local/share/applications" || true
fi
if command -v update-mime-database >/dev/null 2>&1; then
  update-mime-database "$HOME/.local/share/mime" || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -f -t "$HOME/.local/share/icons/hicolor" || true
fi

echo "PrismView uninstalled for user $USER."
