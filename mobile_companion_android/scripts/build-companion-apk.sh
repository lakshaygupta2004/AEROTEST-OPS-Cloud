#!/usr/bin/env bash
# Standalone Linux/macOS build, test, lint, sign, and verify script for AEROTEST Companion APK.
# Requires JDK 17 (recommended) or JDK 21 + Android SDK Platform 34 & Build-Tools 34.0.0.
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${PROJECT_ROOT}"

SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
if [ -z "${SDK}" ] || [ ! -d "${SDK}/platforms/android-34" ]; then
  echo "ERROR: Set ANDROID_HOME to an Android SDK containing platforms/android-34 and build-tools/34.0.0" >&2
  exit 1
fi
BUILD_TOOLS="${SDK}/build-tools/34.0.0"
chmod +x ./gradlew

./gradlew testDebugUnitTest lintDebug lintRelease assembleRelease --stacktrace

RAW_APK="$(find app/build/outputs/apk/release -maxdepth 1 -name '*.apk' | head -n 1)"
mkdir -p dist
ALIGNED_APK="$(mktemp /tmp/aerotest-aligned-XXXXXX.apk)"
SIGNED_APK="${PROJECT_ROOT}/dist/aerotest-companion-signed.apk"
"${BUILD_TOOLS}/zipalign" -f -p 4 "${RAW_APK}" "${ALIGNED_APK}"

KS_FILE="$(mktemp /tmp/aerotest-ephem-XXXXXX.jks)"
rm -f "${KS_FILE}"
EPHEM_PASS="$(openssl rand -hex 24)"
export EPHEM_PASS
trap 'rm -f "${ALIGNED_APK}" "${KS_FILE}"; unset EPHEM_PASS' EXIT

keytool -genkeypair -keystore "${KS_FILE}" -storepass "${EPHEM_PASS}" -keypass "${EPHEM_PASS}" \
  -alias "aerotest-testing" -keyalg RSA -keysize 2048 -validity 365 \
  -dname "CN=AEROTEST Companion Testing, OU=QA, O=AEROTEST OPS, C=IN" >/dev/null 2>&1

"${BUILD_TOOLS}/apksigner" sign --ks "${KS_FILE}" --ks-key-alias "aerotest-testing" \
  --ks-pass "env:EPHEM_PASS" --key-pass "env:EPHEM_PASS" --out "${SIGNED_APK}" "${ALIGNED_APK}"

"${BUILD_TOOLS}/apksigner" verify --verbose --print-certs "${SIGNED_APK}"
BADGING="$("${BUILD_TOOLS}/aapt2" dump badging "${SIGNED_APK}")"
echo "${BADGING}" | grep -q "package: name='com.aerotest.companion'"
if echo "${BADGING}" | grep -qE "ACCESSIBILITY|READ_SMS|READ_CONTACTS"; then
  echo "ERROR: Prohibited permission found!" >&2
  exit 1
fi

SHA256="$(sha256sum "${SIGNED_APK}" | awk '{print $1}')"
SIZE_BYTES="$(wc -c < "${SIGNED_APK}" | tr -d ' ')"
printf '%s  aerotest-companion-signed.apk\n' "${SHA256}" > "${PROJECT_ROOT}/dist/aerotest-companion-signed.apk.sha256"
echo "SUCCESS: ${SIGNED_APK} (${SIZE_BYTES} bytes, SHA-256 ${SHA256})"
