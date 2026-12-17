#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOOLING="${ROOT}/tooling"
mkdir -p "${TOOLING}/downloads" "${TOOLING}/ghidra"

JAVA_MAJOR="$(java -version 2>&1 | sed -n '1s/.*version "\([0-9]*\).*/\1/p')"
if [[ "${JAVA_MAJOR}" != "25" ]]; then
  echo "Ghidra 12.2 requires JDK 25; current java major version is: ${JAVA_MAJOR:-unknown}" >&2
  exit 1
fi

GHIDRA_URL="https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_12.2_build/ghidra_12.2_PUBLIC_20261016.zip"
GHIDRA_SHA256="2c2cd776db3c1f6a097ba418922378ac3649cadd5e844a6f5f088ae628a7be67"
GHIDRA_ZIP="${TOOLING}/downloads/ghidra_12.2_PUBLIC_20261016.zip"
if [[ ! -f "${GHIDRA_ZIP}" ]]; then curl -fL "${GHIDRA_URL}" -o "${GHIDRA_ZIP}"; fi
echo "${GHIDRA_SHA256}  ${GHIDRA_ZIP}" | sha256sum -c -
if [[ ! -x "${TOOLING}/ghidra/support/analyzeHeadless" ]]; then
  rm -rf "${TOOLING}/ghidra" "${TOOLING}/ghidra_12.2_PUBLIC"
  unzip -q "${GHIDRA_ZIP}" -d "${TOOLING}"
  mv "${TOOLING}/ghidra_12.2_PUBLIC" "${TOOLING}/ghidra"
fi

BLUTTER_COMMIT="4a60ac648bf448c5a7596437243bcd0b9376fdf0"
if [[ ! -d "${TOOLING}/blutter/.git" ]]; then
  git clone https://github.com/worawit/blutter.git "${TOOLING}/blutter"
fi
git -C "${TOOLING}/blutter" fetch --depth 1 origin "${BLUTTER_COMMIT}"
git -C "${TOOLING}/blutter" checkout --detach "${BLUTTER_COMMIT}"
python3 -m venv "${TOOLING}/blutter/.venv"
"${TOOLING}/blutter/.venv/bin/pip" install --upgrade pip
"${TOOLING}/blutter/.venv/bin/pip" install pyelftools==0.31 requests==2.32.3
mkdir -p "${TOOLING}/blutter/bin"

echo "Provisioned Ghidra 12.2 and Blutter @ ${BLUTTER_COMMIT}."
echo "Blutter may download/build the matching Dart runtime on first use."
