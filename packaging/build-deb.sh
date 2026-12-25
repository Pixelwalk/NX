#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DIST_DIR="${REPO_ROOT}/dist"
VERSION="${NX_VERSION:-0.1.0}"
ICON_SRC="${REPO_ROOT}/NX icon.png"

if ! command -v dpkg-deb >/dev/null 2>&1; then
  echo "[deb] Skipping: dpkg-deb is not installed on this host."
  exit 0
fi

STAGE="$(mktemp -d)"
trap 'rm -rf "${STAGE}"' EXIT

mkdir -p \
  "${STAGE}/DEBIAN" \
  "${STAGE}/usr/bin" \
  "${STAGE}/usr/share/nx/src" \
  "${STAGE}/usr/share/nx/assets" \
  "${STAGE}/usr/share/applications"

cp -r "${REPO_ROOT}/src/nx" "${STAGE}/usr/share/nx/src/"
cp -r "${REPO_ROOT}/assets/devices" "${STAGE}/usr/share/nx/assets/"
cp "${SCRIPT_DIR}/io.github.pixelwalk.nx.desktop" "${STAGE}/usr/share/applications/"

python3 "${SCRIPT_DIR}/prepare-icons.py" "${ICON_SRC}" "${STAGE}/usr/share/icons/hicolor"

cat > "${STAGE}/usr/bin/nx" <<'EOF'
#!/usr/bin/env bash
export PYTHONPATH="/usr/share/nx/src${PYTHONPATH:+:${PYTHONPATH}}"
exec python3 -m nx.ui.app "$@"
EOF
chmod 0755 "${STAGE}/usr/bin/nx"

cat > "${STAGE}/usr/bin/nx-probe" <<'EOF'
#!/usr/bin/env bash
export PYTHONPATH="/usr/share/nx/src${PYTHONPATH:+:${PYTHONPATH}}"
exec python3 -m nx.cli_probe "$@"
EOF
chmod 0755 "${STAGE}/usr/bin/nx-probe"

cat > "${STAGE}/DEBIAN/control" <<EOF
Package: nx
Version: ${VERSION}
Section: sound
Priority: optional
Architecture: all
Depends: python3 (>= 3.11), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, bluez
Recommends: pulseaudio-utils, libnotify-bin, gir1.2-ayatanaappindicator3-0.1
Maintainer: NX Contributors
Description: Native Linux companion app for Nothing audio devices
 GTK4 / Libadwaita desktop companion app supporting Nothing Ear and Headphone
 devices over Bluetooth Classic RFCOMM.
EOF

cat > "${STAGE}/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
exit 0
EOF
chmod 0755 "${STAGE}/DEBIAN/postinst"

cp "${STAGE}/DEBIAN/postinst" "${STAGE}/DEBIAN/postrm"
chmod 0755 "${STAGE}/DEBIAN/postrm"

mkdir -p "${DIST_DIR}"
OUT="${DIST_DIR}/nx_${VERSION}_all.deb"
dpkg-deb --build --root-owner-group "${STAGE}" "${OUT}"
echo "[deb] Built ${OUT}"
