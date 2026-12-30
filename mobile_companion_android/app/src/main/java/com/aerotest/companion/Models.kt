package com.aerotest.companion

import org.json.JSONObject
import kotlin.math.abs

/**
 * Pure Kotlin models, QR challenge parser, strict marker matcher, and canonical JSON builder.
 *
 * Shared protocol with AEROTEST OPS `backend/mobile_companion.py`:
 * - Challenge schema: `aerotest.mobile.challenge.v1`
 * - Evidence schema:  `aerotest.mobile.evidence.v1`
 */
object CompanionProtocol {
    const val CHALLENGE_SCHEMA = "aerotest.mobile.challenge.v1"
    const val EVIDENCE_SCHEMA = "aerotest.mobile.evidence.v1"
    const val MAX_CLOCK_SKEW_MS = 120_000L

    private val PKG_RE = Regex("^[a-zA-Z][a-zA-Z0-9_]*(?:\\.[a-zA-Z0-9_]+)+$")
    private val MARKER_RE = Regex("^AEROTEST-[A-Za-z0-9._:-]{4,72}$")
    private val TEST_ID_RE = Regex("^[A-Za-z0-9._-]{3,64}$")
    private val NONCE_RE = Regex("^[A-Za-z0-9_-]{16,64}$")
    private val RUN_ID_RE = Regex("^(?:unbound|[a-f0-9]{32})$")

    fun isValidPackage(pkg: String): Boolean = PKG_RE.matches(pkg)
    fun isValidMarker(marker: String): Boolean = MARKER_RE.matches(marker)
    fun isValidTestId(testId: String): Boolean = TEST_ID_RE.matches(testId)
    fun isValidNonce(nonce: String): Boolean = NONCE_RE.matches(nonce)
    fun isValidRunId(runId: String): Boolean = RUN_ID_RE.matches(runId)

    /** Deterministic JSON string escaping matching Python `json.dumps(..., ensure_ascii=True)`. */
    fun escapeJsonString(value: String): String {
        val sb = StringBuilder(value.length + 2)
        sb.append('"')
        for (ch in value) {
            when (ch) {
                '"' -> sb.append("\\\"")
                '\\' -> sb.append("\\\\")
                '\b' -> sb.append("\\b")
                '\u000C' -> sb.append("\\f")
                '\n' -> sb.append("\\n")
                '\r' -> sb.append("\\r")
                '\t' -> sb.append("\\t")
                else -> {
                    val code = ch.code
                    if (code < 0x20 || code > 0x7E) {
                        sb.append(String.format("\\u%04x", code))
                    } else {
                        sb.append(ch)
                    }
                }
            }
        }
        sb.append('"')
        return sb.toString()
    }
}

data class QrChallenge(
    val schema: String,
    val runId: String,
    val testId: String,
    val marker: String,
    val sourcePackage: String,
    val nonce: String,
    val issuedAtMs: Long,
    val expiresAtMs: Long,
    val timeoutSeconds: Int,
    val deviceId: String = "",
) {
    fun isExpired(nowMs: Long = System.currentTimeMillis()): Boolean = nowMs > expiresAtMs

    fun toJson(): JSONObject = JSONObject().apply {
        put("schema", schema)
        put("run_id", runId)
        put("test_id", testId)
        put("marker", marker)
        put("source_package", sourcePackage)
        put("nonce", nonce)
        put("issued_at_ms", issuedAtMs)
        put("expires_at_ms", expiresAtMs)
        put("timeout_seconds", timeoutSeconds)
        if (deviceId.isNotEmpty()) put("device_id", deviceId)
    }
}

object QrChallengeParser {
    fun parse(rawJson: String, nowMs: Long = System.currentTimeMillis()): QrChallenge {
        val text = rawJson.trim()
        require(text.startsWith("{") && text.endsWith("}")) {
            "QR content is not a valid AEROTEST challenge JSON (note: this is NOT an ADB Wi-Fi QR)"
        }
        val obj = JSONObject(text)
        val schema = obj.optString("schema", "").trim()
        require(schema == CompanionProtocol.CHALLENGE_SCHEMA) {
            "Unsupported QR schema: expected ${CompanionProtocol.CHALLENGE_SCHEMA}"
        }
        val runId = obj.optString("run_id", "").trim()
        val testId = obj.optString("test_id", "").trim()
        val marker = obj.optString("marker", "").trim()
        val sourcePkg = obj.optString("source_package", "").trim()
        val nonce = obj.optString("nonce", "").trim()
        val issuedAt = obj.optLong("issued_at_ms", 0L)
        val expiresAt = obj.optLong("expires_at_ms", 0L)
        val timeoutSec = obj.optInt("timeout_seconds", 120).coerceIn(15, 600)
        val deviceId = obj.optString("device_id", "").trim()

        require(CompanionProtocol.isValidRunId(runId)) { "Invalid run_id in QR challenge" }
        require(CompanionProtocol.isValidTestId(testId)) { "Invalid test_id in QR challenge" }
        require(CompanionProtocol.isValidMarker(marker)) { "QR challenge marker must start with AEROTEST-" }
        require(CompanionProtocol.isValidPackage(sourcePkg)) { "Invalid source_package in QR challenge" }
        require(CompanionProtocol.isValidNonce(nonce)) { "Invalid challenge nonce" }
        require(issuedAt > 1_600_000_000_000L && expiresAt > issuedAt) { "Invalid challenge timestamps" }
        require(nowMs <= expiresAt) { "QR challenge has already expired; generate a fresh QR in AEROTEST OPS" }

        return QrChallenge(
            schema = schema,
            runId = runId,
            testId = testId,
            marker = marker,
            sourcePackage = sourcePkg,
            nonce = nonce,
            issuedAtMs = issuedAt,
            expiresAtMs = expiresAt,
            timeoutSeconds = timeoutSec,
            deviceId = deviceId,
        )
    }
}

object MarkerMatcher {
    /**
     * Strict synthetic-only matching:
     * - Returns true ONLY if source package matches AND exact AEROTEST-* marker appears
     *   in notification title, text, bigText, or InboxStyle textLines (used by Gmail when
     *   multiple emails are unread).
     * - Never stores or returns notification text, sender, or OTP content.
     */
    fun matches(
        expectedPackage: String,
        expectedMarker: String,
        actualPackage: String?,
        title: String?,
        text: String?,
        bigText: String? = null,
        textLines: List<String>? = null,
    ): Boolean {
        if (!CompanionProtocol.isValidPackage(expectedPackage)) return false
        if (!CompanionProtocol.isValidMarker(expectedMarker)) return false
        if (actualPackage != expectedPackage) return false
        if (title?.contains(expectedMarker) == true) return true
        if (text?.contains(expectedMarker) == true) return true
        if (bigText?.contains(expectedMarker) == true) return true
        return textLines?.any { it.contains(expectedMarker) } == true
    }
}

data class EvidenceRecord(
    val schema: String = CompanionProtocol.EVIDENCE_SCHEMA,
    val runId: String,
    val testId: String,
    val challengeNonce: String,
    val deviceId: String,
    val sourcePackage: String,
    val marker: String,
    val observedAtMs: Long?,
    val deviceClockMs: Long,
    val status: String, // passed | failed | timeout
    val failureReason: String = "",
    val clockConsistent: Boolean = true,
    val latencyMs: Long? = null,
    val signatureAlg: String = "",
    val signatureB64: String = "",
    val manufacturer: String = "",
    val model: String = "",
    val androidVersion: String = "",
) {
    /**
     * Produces canonical UTF-8 JSON matching Python `canonical_evidence_bytes()` byte-for-byte
     * (keys sorted alphabetically, compact separators `,` and `:`, ASCII-safe escaping).
     */
    fun canonicalSigningString(): String {
        val sb = StringBuilder(256)
        sb.append('{')
        sb.append("\"challenge_nonce\":").append(CompanionProtocol.escapeJsonString(challengeNonce)).append(',')
        sb.append("\"device_clock_ms\":").append(deviceClockMs).append(',')
        sb.append("\"device_id\":").append(CompanionProtocol.escapeJsonString(deviceId)).append(',')
        sb.append("\"failure_reason\":").append(CompanionProtocol.escapeJsonString(failureReason)).append(',')
        sb.append("\"marker\":").append(CompanionProtocol.escapeJsonString(marker)).append(',')
        sb.append("\"observed_at_ms\":").append(observedAtMs?.toString() ?: "null").append(',')
        sb.append("\"run_id\":").append(CompanionProtocol.escapeJsonString(runId)).append(',')
        sb.append("\"schema\":").append(CompanionProtocol.escapeJsonString(schema)).append(',')
        sb.append("\"source_package\":").append(CompanionProtocol.escapeJsonString(sourcePackage)).append(',')
        sb.append("\"status\":").append(CompanionProtocol.escapeJsonString(status)).append(',')
        sb.append("\"test_id\":").append(CompanionProtocol.escapeJsonString(testId))
        sb.append('}')
        return sb.toString()
    }

    fun toExportJson(): JSONObject = JSONObject().apply {
        put("schema", schema)
        put("run_id", runId)
        put("test_id", testId)
        put("challenge_nonce", challengeNonce)
        put("device_id", deviceId)
        put("source_package", sourcePackage)
        put("marker", marker)
        put("observed_at_ms", observedAtMs ?: JSONObject.NULL)
        put("device_clock_ms", deviceClockMs)
        put("status", status)
        put("failure_reason", failureReason)
        put("clock_consistent", clockConsistent)
        if (latencyMs != null) put("estimated_latency_ms", latencyMs)
        if (signatureB64.isNotEmpty()) {
            put("signature_alg", signatureAlg.ifEmpty { "SHA256withECDSA" })
            put("signature_b64", signatureB64)
        }
        if (manufacturer.isNotEmpty() || model.isNotEmpty() || androidVersion.isNotEmpty()) {
            put("device_meta", JSONObject().apply {
                if (manufacturer.isNotEmpty()) put("manufacturer", manufacturer)
                if (model.isNotEmpty()) put("model", model)
                if (androidVersion.isNotEmpty()) put("android_version", androidVersion)
            })
        }
    }

    companion object {
        fun computeClockAndLatency(
            challengeIssuedAtMs: Long,
            observedAtMs: Long?,
            deviceClockMs: Long,
        ): Pair<Boolean, Long?> {
            val skewFromIssued = deviceClockMs - challengeIssuedAtMs
            val consistent = skewFromIssued >= -CompanionProtocol.MAX_CLOCK_SKEW_MS
            if (!consistent || observedAtMs == null) return Pair(consistent, null)
            val delta = observedAtMs - challengeIssuedAtMs
            return if (delta in 0..3_600_000L && abs(deviceClockMs - observedAtMs) <= 3_600_000L) {
                Pair(true, delta)
            } else {
                Pair(false, null)
            }
        }
    }
}
