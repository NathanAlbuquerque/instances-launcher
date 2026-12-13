#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG_NAME="instances"
VERSION="2.2.0"
ARCH="all"
BUILD_ROOT="$(mktemp -d)"
PKG_DIR="$BUILD_ROOT/${PKG_NAME}_${VERSION}_${ARCH}"
DIST_DIR="$APP_DIR/dist"
OUT_DEB="$DIST_DIR/${PKG_NAME}_${VERSION}_${ARCH}.deb"

trap 'rm -rf "$BUILD_ROOT"' EXIT

mkdir -p \
  "$PKG_DIR/DEBIAN" \
  "$PKG_DIR/usr/bin" \
  "$PKG_DIR/usr/lib/$PKG_NAME" \
  "$PKG_DIR/usr/share/applications" \
  "$PKG_DIR/usr/share/icons/hicolor/256x256/apps" \
  "$PKG_DIR/usr/share/icons/hicolor/scalable/apps" \
  "$DIST_DIR"

# Copia módulos Python e biblioteca vendor (minecraft-launcher-lib)
for f in mc_instances.py instance_manager.py modpack_installer.py mod_manager.py launcher_engine.py; do
  install -m 644 "$APP_DIR/$f" "$PKG_DIR/usr/lib/$PKG_NAME/$f"
done
cp -r "$APP_DIR/vendor" "$PKG_DIR/usr/lib/$PKG_NAME/vendor"
find "$PKG_DIR/usr/lib/$PKG_NAME/vendor" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
chmod 755 "$PKG_DIR/usr/lib/$PKG_NAME/mc_instances.py"

# Wrapper executável em /usr/bin/instances
cat > "$PKG_DIR/usr/bin/$PKG_NAME" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/instances/mc_instances.py "$@"
EOF
chmod 755 "$PKG_DIR/usr/bin/$PKG_NAME"

# Ícones (SVG + PNG 256x256)
install -m 644 "$APP_DIR/icon.svg" "$PKG_DIR/usr/share/icons/hicolor/scalable/apps/${PKG_NAME}.svg"
python3 - "$APP_DIR/icon.svg" "$PKG_DIR/usr/share/icons/hicolor/256x256/apps/${PKG_NAME}.png" <<'PY'
import sys, gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf
pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(sys.argv[1], 256, 256, True)
pb.savev(sys.argv[2], "png", [], [])
PY
chmod 644 "$PKG_DIR/usr/share/icons/hicolor/256x256/apps/${PKG_NAME}.png"

# Desktop entry
cat > "$PKG_DIR/usr/share/applications/${PKG_NAME}.desktop" <<'EOF'
[Desktop Entry]
Name=Instances
Comment=Gerenciador local de ambientes e pacotes
Exec=/usr/bin/instances
Icon=instances
Terminal=false
Type=Application
Categories=Utility;
Keywords=instances;ambientes;pacotes;
StartupWMClass=dev.nemo.MCInstances
EOF
chmod 644 "$PKG_DIR/usr/share/applications/${PKG_NAME}.desktop"

# Calcula tamanho instalado em KB
INSTALLED_KB="$(du -sk "$PKG_DIR/usr" | awk '{print $1}')"

# DEBIAN/control
cat > "$PKG_DIR/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Installed-Size: ${INSTALLED_KB}
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, python3-pil
Maintainer: Nathan Albuquerque <nathan@local>
Description: Gerenciador nativo de instancias e pacotes
 Aplicativo desktop nativo (GTK4/Libadwaita) para criar, alternar e
 gerenciar instancias isoladas, explorar e importar pacotes (.mrpack/.zip)
 e gerenciar arquivos .jar por instancia.
EOF

# DEBIAN/postinst
cat > "$PKG_DIR/DEBIAN/postinst" <<'EOF'
#!/usr/bin/env bash
set -e
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t /usr/share/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database /usr/share/applications || true
fi
EOF
chmod 755 "$PKG_DIR/DEBIAN/postinst"

# Gera o pacote .deb
dpkg-deb --root-owner-group --build "$PKG_DIR" "$OUT_DEB"
echo "Pacote gerado: $OUT_DEB"
ls -lh "$OUT_DEB"
