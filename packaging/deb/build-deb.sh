#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
VERSION="1.0.0"
PKG_NAME="prismview_${VERSION}_amd64"
STAGE="$ROOT_DIR/build/deb/$PKG_NAME"
DIST="$ROOT_DIR/dist"
RUNTIME="$ROOT_DIR/build/runtime"

if [ ! -d "$RUNTIME/site-packages" ] || [ ! -x "$RUNTIME/bin/prismview" ]; then
  bash "$ROOT_DIR/packaging/build-runtime.sh"
fi

rm -rf "$STAGE"
mkdir -p "$STAGE/DEBIAN" \
         "$STAGE/opt/prismview" \
         "$STAGE/usr/bin" \
         "$STAGE/usr/share/applications" \
         "$STAGE/usr/share/icons/hicolor/scalable/apps" \
         "$STAGE/usr/share/icons/hicolor/256x256/apps" \
         "$STAGE/usr/share/metainfo" \
         "$STAGE/usr/share/mime/packages" \
         "$DIST"

# Relocatable runtime: /opt/prismview/{app,python,site-packages,lib,bin,licenses}
cp -a "$RUNTIME/." "$STAGE/opt/prismview/"
chmod 755 "$STAGE/opt/prismview/bin/prismview"

cat > "$STAGE/usr/bin/prismview" <<'EOF'
#!/usr/bin/env bash
exec /opt/prismview/bin/prismview "$@"
EOF
chmod 755 "$STAGE/usr/bin/prismview"

cp "$ROOT_DIR/packaging/linux/io.github.prismview.PrismView.desktop" "$STAGE/usr/share/applications/"
cp "$ROOT_DIR/packaging/linux/io.github.prismview.PrismView.appdata.xml" "$STAGE/usr/share/metainfo/"
cp "$ROOT_DIR/packaging/linux/prismview.svg" "$STAGE/usr/share/icons/hicolor/scalable/apps/prismview.svg"
cp "$ROOT_DIR/packaging/linux/prismview-256.png" "$STAGE/usr/share/icons/hicolor/256x256/apps/prismview.png"
cp "$ROOT_DIR/packaging/linux/io.github.prismview.PrismView.mime.xml" "$STAGE/usr/share/mime/packages/"

# Desktop / MIME integration package dependencies (runtime libraries for the
# bundled Qt 6 and Python interpreters, verified with ldd on the runtime).
DEPENDS="libc6, libstdc++6, libgcc-s1, libgl1, libegl1, libglx0, libglvnd0, libx11-6, libx11-xcb1, libxcb1, libxcb-glx0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render0, libxcb-render-util0, libxcb-shape0, libxcb-shm0, libxcb-sync1, libxcb-util1, libxcb-xfixes0, libxcb-xkb1, libxau6, libxdmcp6, libxext6, libxfixes3, libxi6, libxinerama1, libxrandr2, libxrender1, libxcomposite1, libxcursor1, libxdamage1, libxkbcommon0, libxkbcommon-x11-0, libfontconfig1, libfreetype6, libdbus-1-3, libglib2.0-0, libzstd1, liblzma5, libbz2-1.0, libssl3, libffi8, libreadline8, libsqlite3-0, libuuid1, libexpat1, libbsd0, libmd0, libpng16-16, libjpeg-turbo8, libgomp1, libbrotli1, libmpdec3, libpcre2-8-0, libgraphite2-3, libharfbuzz0b, libfribidi0, libthai0, libdatrie1, libpixman-1-0, libcairo2, libpango-1.0-0, libpangocairo-1.0-0, libgdk-pixbuf-2.0-0, libgtk-3-0, libatk1.0-0, libatk-bridge2.0-0, libatspi2.0-0, libepoxy0, libwayland-client0, libwayland-cursor0, libwayland-egl1, libselinux1, libmount1, libblkid1, libcap2, libgcrypt20, libgpg-error0, libsystemd0, liblz4-1, libgssapi-krb5-2, libkrb5-3, libk5crypto3, libkrb5support0, libkeyutils1, libgdbm6, libdb5.3, libcom-err2, libtinfo6, libnsl2, libtirpc3, libpcre3"

INSTALLED_SIZE="$(du -sk "$STAGE" | cut -f1)"
cat > "$STAGE/DEBIAN/control" <<EOF
Package: prismview
Version: ${VERSION}
Section: graphics
Priority: optional
Architecture: amd64
Maintainer: PrismView Developers <prismview@example.org>
Installed-Size: ${INSTALLED_SIZE}
Depends: ${DEPENDS}
Description: Universal high-performance Linux image viewer
 PrismView is a modern Qt6-based Linux image viewer supporting JPEG, PNG,
 WebP, GIF, APNG, AVIF, HEIC/HEIF, JPEG XL, SVG, TIFF, RAW camera formats,
 EXR, HDR, PSD, TGA, DDS, JP2, PNM, and XCF.
 It includes a self-contained Python and Qt runtime under /opt/prismview.
EOF

cat > "$STAGE/DEBIAN/postinst" <<'EOF'
#!/usr/bin/env bash
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
if command -v update-mime-database >/dev/null 2>&1; then
  update-mime-database /usr/share/mime || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor || true
fi
exit 0
EOF

cat > "$STAGE/DEBIAN/prerm" <<'EOF'
#!/usr/bin/env bash
set -e
exit 0
EOF

cat > "$STAGE/DEBIAN/postrm" <<'EOF'
#!/usr/bin/env bash
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
if command -v update-mime-database >/dev/null 2>&1; then
  update-mime-database /usr/share/mime || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor || true
fi
exit 0
EOF
chmod 755 "$STAGE/DEBIAN/postinst" "$STAGE/DEBIAN/prerm" "$STAGE/DEBIAN/postrm" "$STAGE/DEBIAN"

# md5sums for dpkg verification
( cd "$STAGE" && find opt usr -type f -print0 | sort -z | xargs -0 md5sum > DEBIAN/md5sums )
chmod 644 "$STAGE/DEBIAN/md5sums" "$STAGE/DEBIAN/control"

dpkg-deb --build --root-owner-group "$STAGE" "$DIST/${PKG_NAME}.deb"
echo "Built Debian package: $DIST/${PKG_NAME}.deb ($(du -h "$DIST/${PKG_NAME}.deb" | cut -f1))"
