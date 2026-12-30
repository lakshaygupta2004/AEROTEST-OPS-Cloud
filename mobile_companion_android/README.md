# AEROTEST Companion — Zero-Debugging Android APK (`com.aerotest.companion`)

## Compatibility Matrix (Audited & Verified)
| Component | Pinned Version | Notes |
|---|---|---|
| **Gradle Wrapper** | `8.7` (bundled `gradlew`, `gradlew.bat`, `gradle-wrapper.jar`) | Zero manual Gradle installation needed |
| **Android Gradle Plugin (AGP)** | `8.5.2` | Compatible with Gradle `8.7` & JDK `17` |
| **Kotlin** | `1.9.24` | Compatible with AGP `8.5.2` |
| **JDK (Build / CI)** | **Temurin JDK 17** (also compatible with JDK 21) | Do **not** use JDK 25 with Gradle 8.7 |
| **Android SDK** | `compileSdk = 34`, `targetSdk = 34`, `minSdk = 30` | Supports Android 11+ & Motorola `moto g(60)` |
| **QR Scanner** | `com.journeyapps:zxing-android-embedded:4.3.0` | Offline camera QR + manual JSON paste fallback |
| **Signing** | Android Keystore ECDSA P-256 (`SHA256withECDSA`) | Device-local signing key for exported evidence JSON |

## Minimal Hardened Permissions
- `android.permission.CAMERA` (requested at runtime only when tapping **Scan Test QR**)
- `android.permission.INTERNET` (used only when operator explicitly enables Optional Live Mode with HTTPS)
- `android.permission.BIND_NOTIFICATION_LISTENER_SERVICE` (explicit user-granted Notification Access)
- **Zero** `AccessibilityService`, SMS, Contacts, external storage, USB debugging, wireless debugging, or root.
- `android:allowBackup="false"`, `android:usesCleartextTraffic="false"`, explicit Android 12+ backup exclusions.
- Supports both standard Gmail notifications and **Gmail InboxStyle bundled notifications** (`EXTRA_TEXT_LINES`) while immediately discarding all unrelated/OTP notification text in memory.

## Build Option A — Automated GitHub Actions CI (Approved Private Repository)
1. Create an **approved private GitHub repository** containing **only** the extracted contents of `AEROTEST-Companion-Android-Source.zip` (never upload company source, databases, or signing keys).
2. *(Optional)* To sign with your own release keystore, add private repository secrets: `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`. If omitted, the workflow safely generates an ephemeral testing keystore inside `$RUNNER_TEMP` (never committed or logged).
3. Run workflow **Build Signed AEROTEST Companion APK** (`.github/workflows/build-companion-apk.yml`).
4. Download the `aerotest-companion-signed-apk` artifact containing:
   - `aerotest-companion-signed.apk`
   - `aerotest-companion-signed.apk.sha256`
   - `aerotest-companion-build-meta.json`
   - Unit test & Android Lint reports

## Build Option B — Personal Windows Laptop (No Android Studio Needed)
1. Install **Eclipse Temurin JDK 17** and **Android SDK Command-Line Tools** (`platforms;android-34` and `build-tools;34.0.0`).
2. Extract `AEROTEST-Companion-Android-Source.zip` and run:
   ```powershell
   .\scripts\build-companion-apk.ps1
   ```
   *(On macOS/Linux: `./scripts/build-companion-apk.sh`)*
3. Output files are created in `dist/`: `aerotest-companion-signed.apk`, `aerotest-companion-signed.apk.sha256`, and `aerotest-companion-build-meta.json`.

## Integrating the Signed APK Back into AEROTEST OPS
1. Copy `aerotest-companion-signed.apk` (and optionally `aerotest-companion-build-meta.json`) to:
   `AEROTEST-OPS-Interactive-2300\data\companion\`
2. Refresh **Email & Mobile → Mobile Companion — Zero Debugging** on `http://127.0.0.1:5051/live`:
   - The **Download Signed APK** button automatically enables.
   - Version, package, file size, SHA-256, and build status appear automatically.

## Simple Android Installation & Notification Test Steps (`moto g(60)`)
1. Transfer `aerotest-companion-signed.apk` to your **moto g(60)** via a company-approved method and tap to install (enable *Install unknown apps* once if prompted).
2. Open **AEROTEST Companion** → tap **Notification Access** → enable **AEROTEST Synthetic Notification Observer**.
3. Tap **Copy Signing Key** → register your device in AEROTEST OPS (paste public key) → enter the returned **Device ID** in the phone app.
4. In AEROTEST OPS, click **Generate Test QR** → scan it in the phone app → tap **Start Notification Test**.
5. Click **Prepare Gmail notification** in AEROTEST OPS → confirm recipient and send 1 approved synthetic email.
6. When Gmail arrives, tap **Share Latest JSON** (or **Save Evidence File**), transfer via an approved channel, and import it into AEROTEST OPS.
