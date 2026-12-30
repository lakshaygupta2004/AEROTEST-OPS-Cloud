package com.aerotest.companion

import android.app.Notification
import android.content.Intent
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

/**
 * Zero-debugging NotificationListenerService for designated AEROTEST synthetic markers ONLY.
 *
 * Security & Privacy Invariants:
 * - Immediately returns when no active bounded test session is running (idle = monitoring OFF).
 * - Matches ONLY the exact active source package (e.g. com.google.android.gm) AND exact active
 *   `AEROTEST-*` correlation marker.
 * - Immediately discards all unrelated notifications, OTPs, auth codes, and personal emails.
 * - Never records notification body text, sender address, or private account details.
 * - Ends the active test session upon first match (duplicate prevention).
 * - Optional Live Mode posts over HTTPS ONLY when explicitly enabled by the operator.
 */
class AeroTestNotificationService : NotificationListenerService() {
    private val io = Executors.newSingleThreadExecutor()

    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        sbn ?: return
        val storage = CompanionStorage(this)
        if (!storage.isMonitoringActive()) return

        val challenge = storage.loadActiveChallenge() ?: return
        val nowMs = System.currentTimeMillis()
        if (challenge.isExpired(nowMs)) {
            storage.stopMonitoring()
            return
        }
        if (storage.hasRecordedNonce(challenge.nonce)) {
            storage.stopMonitoring()
            return
        }

        val extras = sbn.notification?.extras ?: return
        val title = extras.getCharSequence(Notification.EXTRA_TITLE)?.toString()
        val text = extras.getCharSequence(Notification.EXTRA_TEXT)?.toString()
        val bigText = extras.getCharSequence(Notification.EXTRA_BIG_TEXT)?.toString()
        val textLines = extras.getCharSequenceArray(Notification.EXTRA_TEXT_LINES)
            ?.mapNotNull { it?.toString() }

        if (!MarkerMatcher.matches(
                expectedPackage = challenge.sourcePackage,
                expectedMarker = challenge.marker,
                actualPackage = sbn.packageName,
                title = title,
                text = text,
                bigText = bigText,
                textLines = textLines,
            )
        ) {
            return
        }

        // Stop monitoring immediately so duplicate deliveries are ignored.
        storage.stopMonitoring()

        val observedMs = if (sbn.postTime > 0L) sbn.postTime else nowMs
        val evidence = storage.buildSignedEvidence(
            challenge = challenge,
            status = "passed",
            observedAtMs = observedMs,
        )
        storage.appendHistory(evidence)

        // Notify UI immediately
        sendBroadcast(Intent(ACTION_EVIDENCE_UPDATED).setPackage(packageName))

        // Optional Live Mode ONLY if explicitly enabled with an HTTPS bridge and Bearer token
        if (storage.liveModeEnabled) {
            val endpoint = storage.liveEndpoint
            val token = storage.liveToken
            if (endpoint.startsWith("https://") && token.length >= 24) {
                val liveBody = JSONObject().apply {
                    put("device_id", evidence.deviceId)
                    put("run_id", evidence.runId)
                    put("test_id", evidence.testId)
                    put("package", evidence.sourcePackage)
                    put("marker", evidence.marker)
                    put("arrived_at_ms", observedMs)
                }.toString()
                io.execute {
                    runCatching {
                        val conn = (URL(endpoint).openConnection() as HttpURLConnection).apply {
                            requestMethod = "POST"
                            connectTimeout = 8000
                            readTimeout = 8000
                            doOutput = true
                            setRequestProperty("Authorization", "Bearer $token")
                            setRequestProperty("Content-Type", "application/json")
                        }
                        conn.outputStream.use { it.write(liveBody.toByteArray(Charsets.UTF_8)) }
                        conn.responseCode
                        conn.disconnect()
                    }
                }
            }
        }
    }

    override fun onDestroy() {
        io.shutdownNow()
        super.onDestroy()
    }

    companion object {
        const val ACTION_EVIDENCE_UPDATED = "com.aerotest.companion.EVIDENCE_UPDATED"
    }
}
