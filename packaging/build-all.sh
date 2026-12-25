#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DIST_DIR="${REPO_ROOT}/dist"
ICON_SRC="${REPO_ROOT}/NX icon.png"

mkdir -p "${DIST_DIR}"

if [[ ! -f "${ICON_SRC}" ]]; then
  echo "Error: Missing app icon at ${ICON_SRC}" >&2
  exit 1
fi

# Always verify icon resizing into local dist preview directory
STAGE_ICONS="$(mktemp -d)"
trap 'rm -rf "${STAGE_ICONS}"' EXIT
python3 "${SCRIPT_DIR}/prepare-icons.py" "${ICON_SRC}" "${STAGE_ICONS}"
echo "[icons] Verified 512x512 and 256x256 icon generation from 'NX icon.png'"

"${SCRIPT_DIR}/build-deb.sh"
"${SCRIPT_DIR}/build-rpm.sh"

if command -v makepkg >/dev/null 2>&1; then
  (cd "${SCRIPT_DIR}" && PKGDEST="${DIST_DIR}" makepkg -f --nodeps)
  echo "[arch] Built .pkg.tar.zst in ${DIST_DIR}"
else
  echo "[arch] Skipping: makepkg is not installed on this host."
fi

echo "[done] Local packaging artifacts directory: ${DIST_DIR}"
