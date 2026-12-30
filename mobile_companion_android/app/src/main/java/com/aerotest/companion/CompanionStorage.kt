package com.aerotest.companion

import android.content.Context
import android.os.Build
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Private local storage for active bounded verification sessions and exported JSON evidence.
 * Never persists unrelated notifications, OTPs, or personal message bodies.
 */
class CompanionStorage(private val context: Context) {
    private val prefs = context.getSharedPreferences("aerotest_companion_v2", Context.MODE_PRIVATE)
    private val historyFile: File get() = File(context.filesDir, "evidence_history.json")

    var deviceId: String
        get() = prefs.getString("device_id", "")?.trim().orEmpty()
        set(value) = prefs.edit().putString("device_id", value.trim()).apply()

    var liveModeEnabled: Boolean
        get() = prefs.getBoolean("live_mode_enabled", false)
        set(value) = prefs.edit().putBoolean("live_mode_enabled", value).apply()

    var liveEndpoint: String
        get() = prefs.getString("live_endpoint", "")?.trim().orEmpty()
        set(value) = prefs.edit().putString("live_endpoint", value.trim()).apply()

    var liveToken: String
        get() = prefs.getString("live_token", "")?.trim().orEmpty()
        set(value) = prefs.edit().putString("live_token", value.trim()).apply()

    var darkModePref: Int
        get() = prefs.getInt("theme_mode", -1) // -1 follow system, 1 light, 2 dark
        set(value) = prefs.edit().putInt("theme_mode", value).apply()

    fun saveActiveChallenge(ch: QrChallenge?, active: Boolean, deadlineMs: Long) {
        prefs.edit().apply {
            if (ch == null) {
                remove("active_challenge")
                putBoolean("monitoring_active", false)
                putLong("session_deadline_ms", 0L)
            } else {
                putString("active_challenge", ch.toJson().toString())
                putBoolean("monitoring_active", active)
                putLong("session_deadline_ms", deadlineMs)
            }
        }.apply()
    }

    fun isMonitoringActive(): Boolean {
        if (!prefs.getBoolean("monitoring_active", false)) return false
        val deadline = prefs.getLong("session_deadline_ms", 0L)
        return deadline > System.currentTimeMillis()
    }

    fun sessionDeadlineMs(): Long = prefs.getLong("session_deadline_ms", 0L)

    fun loadActiveChallenge(): QrChallenge? {
        val raw = prefs.getString("active_challenge", null) ?: return null
        return runCatching {
            val obj = JSONObject(raw)
            QrChallenge(
                schema = obj.getString("schema"),
                runId = obj.getString("run_id"),
                testId = obj.getString("test_id"),
                marker = obj.getString("marker"),
                sourcePackage = obj.getString("source_package"),
                nonce = obj.getString("nonce"),
                issuedAtMs = obj.getLong("issued_at_ms"),
                expiresAtMs = obj.getLong("expires_at_ms"),
                timeoutSeconds = obj.optInt("timeout_seconds", 120),
                deviceId = obj.optString("device_id", ""),
            )
        }.getOrNull()
    }

    fun stopMonitoring() {
        prefs.edit().putBoolean("monitoring_active", false).putLong("session_deadline_ms", 0L).apply()
    }

    fun hasRecordedNonce(nonce: String): Boolean {
        return loadHistory().any { it.optString("challenge_nonce") == nonce }
    }

    fun appendHistory(record: EvidenceRecord) {
        val arr = JSONArray()
        arr.put(record.toExportJson())
        for (existing in loadHistory().take(29)) {
            if (existing.optString("challenge_nonce") != record.challengeNonce) {
                arr.put(existing)
            }
        }
        historyFile.writeText(arr.toString(2), Charsets.UTF_8)
    }

    fun loadHistory(): List<JSONObject> {
        if (!historyFile.isFile) return emptyList()
        return runCatching {
            val arr = JSONArray(historyFile.readText(Charsets.UTF_8))
            (0 until arr.length()).map { arr.getJSONObject(it) }
        }.getOrDefault(emptyList())
    }

    fun writeExportFile(evidenceJson: JSONObject): File {
        val dir = File(context.cacheDir, "evidence").apply { mkdirs() }
        val safeTest = evidenceJson.optString("test_id", "evidence").replace(Regex("[^A-Za-z0-9._-]"), "_")
        val file = File(dir, "aerotest-evidence-$safeTest.json")
        file.writeText(evidenceJson.toString(2), Charsets.UTF_8)
        return file
    }

    fun clearEvidence() {
        if (historyFile.isFile) historyFile.delete()
        File(context.cacheDir, "evidence").deleteRecursively()
    }

    fun disconnectAndRevoke() {
        stopMonitoring()
        clearEvidence()
        prefs.edit().clear().apply()
        KeystoreSigner.deleteKey()
    }

    fun buildSignedEvidence(
        challenge: QrChallenge,
        status: String,
        observedAtMs: Long?,
        failureReason: String = "",
    ): EvidenceRecord {
        val nowMs = System.currentTimeMillis()
        val (clockOk, latencyMs) = EvidenceRecord.computeClockAndLatency(
            challengeIssuedAtMs = challenge.issuedAtMs,
            observedAtMs = observedAtMs,
            deviceClockMs = nowMs,
        )
        val effDeviceId = challenge.deviceId.ifEmpty { deviceId.ifEmpty { "unregistered-device" } }
        val unsigned = EvidenceRecord(
            runId = challenge.runId,
            testId = challenge.testId,
            challengeNonce = challenge.nonce,
            deviceId = effDeviceId,
            sourcePackage = challenge.sourcePackage,
            marker = challenge.marker,
            observedAtMs = observedAtMs,
            deviceClockMs = nowMs,
            status = status,
            failureReason = failureReason,
            clockConsistent = clockOk,
            latencyMs = latencyMs,
            manufacturer = Build.MANUFACTURER ?: "",
            model = Build.MODEL ?: "",
            androidVersion = Build.VERSION.RELEASE ?: "",
        )
        val sigB64 = runCatching { KeystoreSigner.signCanonical(unsigned.canonicalSigningString()) }.getOrDefault("")
        return unsigned.copy(
            signatureAlg = if (sigB64.isNotEmpty()) "SHA256withECDSA" else "",
            signatureB64 = sigB64,
        )
    }
}
