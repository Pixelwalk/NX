#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DIST_DIR="${REPO_ROOT}/dist"
VERSION="${NX_VERSION:-0.1.0}"
ICON_SRC="${REPO_ROOT}/NX icon.png"

if ! command -v rpmbuild >/dev/null 2>&1; then
  echo "[rpm] Skipping: rpmbuild is not installed on this host."
  exit 0
fi

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT

mkdir -p "${WORK}/BUILD" "${WORK}/RPMS" "${WORK}/SOURCES" "${WORK}/SPECS" "${WORK}/SRPMS"
STAGE="${WORK}/nx-${VERSION}"
mkdir -p "${STAGE}/src" "${STAGE}/assets" "${STAGE}/packaging" "${STAGE}/icons"

cp -r "${REPO_ROOT}/src/nx" "${STAGE}/src/"
cp -r "${REPO_ROOT}/assets/devices" "${STAGE}/assets/"
cp "${SCRIPT_DIR}/io.github.pixelwalk.nx.desktop" "${STAGE}/packaging/"
python3 "${SCRIPT_DIR}/prepare-icons.py" "${ICON_SRC}" "${STAGE}/icons"

tar -C "${WORK}" -czf "${WORK}/SOURCES/nx-${VERSION}.tar.gz" "nx-${VERSION}"
cp "${SCRIPT_DIR}/nx.spec" "${WORK}/SPECS/nx.spec"

rpmbuild \
  --define "_topdir ${WORK}" \
  --define "version ${VERSION}" \
  -bb "${WORK}/SPECS/nx.spec"

mkdir -p "${DIST_DIR}"
cp "${WORK}"/RPMS/noarch/*.rpm "${DIST_DIR}/"
echo "[rpm] Built RPM in ${DIST_DIR}"
