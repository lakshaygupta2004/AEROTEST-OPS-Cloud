package com.aerotest.companion

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class CompanionLogicTest {
    private val baseNow = 1_798_468_200_000L

    private fun sampleChallengeJson(
        schema: String = CompanionProtocol.CHALLENGE_SCHEMA,
        marker: String = "AEROTEST-SYNC-1A2B3C4D",
        expiresAt: Long = baseNow + 300_000L,
    ): String = """
        {
          "schema": "$schema",
          "run_id": "ae05322db11d4ad190083a46002d4623",
          "test_id": "MOB-NOTIF-001",
          "marker": "$marker",
          "source_package": "com.google.android.gm",
          "nonce": "abcdefghijklmnop12345678",
          "issued_at_ms": $baseNow,
          "expires_at_ms": $expiresAt,
          "timeout_seconds": 120,
          "device_id": "dev01"
        }
    """.trimIndent()

    @Test
    fun parsesValidOfflineQrChallenge() {
        val ch = QrChallengeParser.parse(sampleChallengeJson(), nowMs = baseNow + 1000L)
        assertEquals("MOB-NOTIF-001", ch.testId)
        assertEquals("AEROTEST-SYNC-1A2B3C4D", ch.marker)
        assertEquals("com.google.android.gm", ch.sourcePackage)
        assertFalse(ch.isExpired(baseNow + 1000L))
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectsAdbPairingQrPayload() {
        QrChallengeParser.parse("WIFI:T:ADB;S:studio-abc123456789;P:secret123456;;", nowMs = baseNow)
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectsExpiredQrChallenge() {
        QrChallengeParser.parse(sampleChallengeJson(expiresAt = baseNow + 5000L), nowMs = baseNow + 10_000L)
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectsNonAerotestMarker() {
        QrChallengeParser.parse(sampleChallengeJson(marker = "PERSONAL-OTP-999999"), nowMs = baseNow)
    }

    @Test
    fun matchesOnlyExactPackageAndDesignatedMarker() {
        assertTrue(
            MarkerMatcher.matches(
                expectedPackage = "com.google.android.gm",
                expectedMarker = "AEROTEST-SYNC-1A2B3C4D",
                actualPackage = "com.google.android.gm",
                title = "AEROTEST OPS · AEROTEST-SYNC-1A2B3C4D",
                text = "Synthetic Android verification",
            )
        )
        // Wrong app (e.g. SMS / WhatsApp) MUST be ignored even if marker appears
        assertFalse(
            MarkerMatcher.matches(
                expectedPackage = "com.google.android.gm",
                expectedMarker = "AEROTEST-SYNC-1A2B3C4D",
                actualPackage = "com.whatsapp",
                title = "AEROTEST-SYNC-1A2B3C4D",
                text = "Forwarded",
            )
        )
        // Personal OTP / unrelated Gmail MUST be ignored
        assertFalse(
            MarkerMatcher.matches(
                expectedPackage = "com.google.android.gm",
                expectedMarker = "AEROTEST-SYNC-1A2B3C4D",
                actualPackage = "com.google.android.gm",
                title = "Your bank OTP is 482910",
                text = "Do not share this code",
            )
        )
        // Gmail InboxStyle bundled notification lines match ONLY when exact marker present
        assertTrue(
            MarkerMatcher.matches(
                expectedPackage = "com.google.android.gm",
                expectedMarker = "AEROTEST-SYNC-1A2B3C4D",
                actualPackage = "com.google.android.gm",
                title = "2 new messages",
                text = "Inbox",
                textLines = listOf("Bank Alert · OTP 999111", "AEROTEST OPS · AEROTEST-SYNC-1A2B3C4D"),
            )
        )
        assertFalse(
            MarkerMatcher.matches(
                expectedPackage = "com.google.android.gm",
                expectedMarker = "AEROTEST-SYNC-1A2B3C4D",
                actualPackage = "com.google.android.gm",
                title = "2 new messages",
                text = "Inbox",
                textLines = listOf("Bank Alert · OTP 999111", "Newsletter update"),
            )
        )
    }

    @Test
    fun jsonEscapingMatchesPythonRules() {
        assertEquals("\"quote \\\" and slash \\\\\"", CompanionProtocol.escapeJsonString("quote \" and slash \\"))
    }

    @Test
    fun canonicalSigningJsonMatchesPythonKeyOrderAndFormat() {
        val rec = EvidenceRecord(
            runId = "ae05322db11d4ad190083a46002d4623",
            testId = "MOB-NOTIF-001",
            challengeNonce = "abcdefghijklmnop12345678",
            deviceId = "dev01",
            sourcePackage = "com.google.android.gm",
            marker = "AEROTEST-SYNC-1A2B3C4D",
            observedAtMs = baseNow + 4500L,
            deviceClockMs = baseNow + 4600L,
            status = "passed",
            failureReason = "",
        )
        val expected = """{"challenge_nonce":"abcdefghijklmnop12345678","device_clock_ms":1798468204600,"device_id":"dev01","failure_reason":"","marker":"AEROTEST-SYNC-1A2B3C4D","observed_at_ms":1798468204500,"run_id":"ae05322db11d4ad190083a46002d4623","schema":"aerotest.mobile.evidence.v1","source_package":"com.google.android.gm","status":"passed","test_id":"MOB-NOTIF-001"}"""
        assertEquals(expected, rec.canonicalSigningString())
    }

    @Test
    fun detectsClockSkewAndWithholdsInvalidLatency() {
        val (ok, lat) = EvidenceRecord.computeClockAndLatency(
            challengeIssuedAtMs = baseNow,
            observedAtMs = baseNow + 5_000L,
            deviceClockMs = baseNow + 5_100L,
        )
        assertTrue(ok)
        assertEquals(5_000L, lat)

        val (skewOk, skewLat) = EvidenceRecord.computeClockAndLatency(
            challengeIssuedAtMs = baseNow,
            observedAtMs = baseNow - 500_000L,
            deviceClockMs = baseNow - 500_000L,
        )
        assertFalse(skewOk)
        assertNull(skewLat)
    }
}
