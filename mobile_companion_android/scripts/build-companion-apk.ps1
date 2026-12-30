<#
.SYNOPSIS
    Standalone Windows build, test, lint, sign, and verify script for AEROTEST Companion APK.
    Run on an approved personal Windows laptop with JDK 17/21 and Android SDK (Platform 34, Build-Tools 34.0.0).
    Zero Node.js, zero npm, zero Android Studio IDE required.
#>
param(
    [string]$KeystorePath = "",
    [string]$KeyAlias = "aerotest-companion"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== 1. Checking JDK 17/21 and Android SDK ==="
$javaExe = (Get-Command java -ErrorAction SilentlyContinue).Source
if (-not $javaExe) { throw "JDK 17 or 21 not found on PATH. Install Eclipse Temurin JDK 17 and set JAVA_HOME." }
$verOut = (& java -version 2>&1) -join "`n"
Write-Host $verOut
if ($verOut -match 'version "25\.') {
    throw "JDK 25 detected. Gradle 8.7 + AGP 8.5.2 require JDK 17 (recommended) or JDK 21. Set JAVA_HOME to JDK 17 and retry."
}

$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } elseif ($env:ANDROID_SDK_ROOT) { $env:ANDROID_SDK_ROOT } else { Join-Path $env:LOCALAPPDATA "Android\Sdk" }
if (-not (Test-Path (Join-Path $sdk "platforms\android-34"))) {
    throw "Android SDK Platform 34 not found at $sdk. Install Android SDK Platform 34 & Build-Tools 34.0.0 and set ANDROID_HOME."
}
$buildTools = Join-Path $sdk "build-tools\34.0.0"
$zipalign = Join-Path $buildTools "zipalign.exe"
$apksigner = Join-Path $buildTools "apksigner.bat"
$aapt2 = Join-Path $buildTools "aapt2.exe"
foreach ($tool in @($zipalign, $apksigner, $aapt2)) {
    if (-not (Test-Path $tool)) { throw "Required Android build-tool missing: $tool" }
}
$env:ANDROID_HOME = $sdk

Write-Host "=== 2. Running Kotlin Unit Tests, Android Lint, and Release Build ==="
& .\gradlew.bat testDebugUnitTest lintDebug lintRelease assembleRelease --stacktrace
if ($LASTEXITCODE -ne 0) { throw "Gradle build/test/lint failed with exit code $LASTEXITCODE" }

$rawApk = Get-ChildItem -Path "app\build\outputs\apk\release" -Filter "*.apk" | Select-Object -First 1
if (-not $rawApk) { throw "Release APK not found in app\build\outputs\apk\release" }

$distDir = Join-Path $ProjectRoot "dist"
New-Item -ItemType Directory -Force -Path $distDir | Out-Null
$alignedApk = Join-Path $env:TEMP "aerotest-companion-aligned.apk"
$signedApk = Join-Path $distDir "aerotest-companion-signed.apk"

Write-Host "=== 3. Zipaligning & Signing Installable APK ==="
& $zipalign -f -p 4 $rawApk.FullName $alignedApk
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

$signingMode = "ephemeral_local_testing_keystore"
$tempKs = ""
if ($KeystorePath -and (Test-Path $KeystorePath)) {
    $signingMode = "local_release_keystore"
    $storePassSec = Read-Host -Prompt "Enter keystore password" -AsSecureString
    $keyPassSec = Read-Host -Prompt "Enter key password" -AsSecureString
    $env:AT_KS_PASS = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($storePassSec))
    $env:AT_KEY_PASS = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($keyPassSec))
    try {
        & $apksigner sign --ks $KeystorePath --ks-key-alias $KeyAlias --ks-pass env:AT_KS_PASS --key-pass env:AT_KEY_PASS --out $signedApk $alignedApk
        if ($LASTEXITCODE -ne 0) { throw "apksigner failed" }
    } finally {
        Remove-Item Env:\AT_KS_PASS -ErrorAction SilentlyContinue
        Remove-Item Env:\AT_KEY_PASS -ErrorAction SilentlyContinue
    }
} else {
    $tempKs = Join-Path $env:TEMP ("aerotest-ephemeral-" + [guid]::NewGuid().ToString("N") + ".jks")
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $env:AT_EPHEM_PASS = [Convert]::ToHexString($bytes)
    try {
        & keytool -genkeypair -keystore $tempKs -storepass $env:AT_EPHEM_PASS -keypass $env:AT_EPHEM_PASS `
            -alias "aerotest-testing" -keyalg RSA -keysize 2048 -validity 365 `
            -dname "CN=AEROTEST Companion Testing, OU=QA, O=AEROTEST OPS, C=IN" | Out-Null
        & $apksigner sign --ks $tempKs --ks-key-alias "aerotest-testing" --ks-pass env:AT_EPHEM_PASS --key-pass env:AT_EPHEM_PASS --out $signedApk $alignedApk
        if ($LASTEXITCODE -ne 0) { throw "apksigner failed" }
    } finally {
        Remove-Item Env:\AT_EPHEM_PASS -ErrorAction SilentlyContinue
        if (Test-Path $tempKs) { Remove-Item $tempKs -Force -ErrorAction SilentlyContinue }
    }
}
Remove-Item $alignedApk -Force -ErrorAction SilentlyContinue

Write-Host "=== 4. Verifying APK Signature, Package Metadata & SHA-256 ==="
& $apksigner verify --verbose --print-certs $signedApk
if ($LASTEXITCODE -ne 0) { throw "APK signature verification failed" }

$badging = (& $aapt2 dump badging $signedApk) -join "`n"
if ($badging -notmatch "package: name='com\.aerotest\.companion'") { throw "Unexpected package name" }
if ($badging -match "ACCESSIBILITY|READ_SMS|READ_CONTACTS") { throw "Prohibited permission detected" }

$sha = (Get-FileHash -Algorithm SHA256 -Path $signedApk).Hash.ToLowerInvariant()
$size = (Get-Item $signedApk).Length
"$sha  aerotest-companion-signed.apk" | Set-Content -Path (Join-Path $distDir "aerotest-companion-signed.apk.sha256") -Encoding ascii

$verName = if ($badging -match "versionName='([^']+)'") { $Matches[1] } else { "2.0.0" }
$verCode = if ($badging -match "versionCode='(\d+)'") { [int]$Matches[1] } else { 2 }
$meta = [ordered]@{
    package_name = "com.aerotest.companion"
    version_name = $verName
    version_code = $verCode
    min_sdk = 30
    target_sdk = 34
    filename = "aerotest-companion-signed.apk"
    size_bytes = $size
    sha256 = $sha
    signing_mode = $signingMode
    apksigner_verified = $true
    built_at_utc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    builder = "personal-windows-script"
}
$meta | ConvertTo-Json -Depth 4 | Set-Content -Path (Join-Path $distDir "aerotest-companion-build-meta.json") -Encoding utf8

Write-Host ""
Write-Host "SUCCESS! Signed APK ready:"
Write-Host "  APK:      $signedApk ($size bytes)"
Write-Host "  SHA-256:  $sha"
Write-Host "  Copy dist\aerotest-companion-signed.apk (and optional build-meta.json) to:"
Write-Host "  AEROTEST-OPS-Interactive-2300\data\companion\"
