package com.aerotest.companion

import android.Manifest
import android.content.BroadcastReceiver
import android.content.ClipData
import android.content.ClipboardManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.app.AppCompatDelegate
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import com.google.android.material.switchmaterial.SwitchMaterial
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * AEROTEST OPS Zero-Debugging Android Companion UI (Material 3 Light & Dark).
 *
 * Features:
 * - Welcome & privacy guarantee, device metadata, Android Keystore ECDSA P-256 enrollment key
 * - Explicit Android Notification Access status & shortcut
 * - Offline QR Mode (default, zero network needed) & Optional Live Mode (HTTPS + Bearer)
 * - QR challenge scanner (ZXing) + JSON paste fallback
 * - Bounded Start / Stop notification test session with live countdown & automatic timeout record
 * - Verification result history (Passed / Failed / Timeout, arrival timestamp, latency, signature)
 * - Android Share sheet & Save-to-Files (SAF) JSON export
 * - Clear Test Evidence & Disconnect / Revoke Device
 */
class MainActivity : AppCompatActivity() {
    private lateinit var storage: CompanionStorage
    private val uiHandler = Handler(Looper.getMainLooper())
    private var loadedChallenge: QrChallenge? = null
    private var pendingSaveJson: JSONObject? = null

    private lateinit var tvDeviceInfo: TextView
    private lateinit var tvNotifPermission: TextView
    private lateinit var etDeviceId: EditText
    private lateinit var swLiveMode: SwitchMaterial
    private lateinit var tvModeDesc: TextView
    private lateinit var boxLiveConfig: LinearLayout
    private lateinit var etLiveEndpoint: EditText
    private lateinit var etLiveToken: EditText
    private lateinit var etChallengeJson: EditText
    private lateinit var tvActiveStatus: TextView
    private lateinit var listHistory: LinearLayout

    private val qrLauncher = registerForActivityResult(ScanContract()) { result ->
        val raw = result.contents ?: return@registerForActivityResult
        etChallengeJson.setText(raw)
        parseAndLoadChallenge(raw)
    }

    private val cameraPermLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            launchQrScanner()
        } else {
            toast("Camera permission denied. You can still paste the challenge JSON below.")
        }
    }

    private val saveDocLauncher = registerForActivityResult(
        ActivityResultContracts.CreateDocument("application/json")
    ) { uri ->
        val payload = pendingSaveJson ?: return@registerForActivityResult
        uri ?: return@registerForActivityResult
        runCatching {
            contentResolver.openOutputStream(uri)?.use { out ->
                out.write(payload.toString(2).toByteArray(Charsets.UTF_8))
            }
            toast("Saved verification evidence JSON.")
        }.onFailure {
            toast("Could not save file: ${it.message}")
        }
    }

    private val updateReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            refreshUi()
            toast("Designated AEROTEST notification observed!")
        }
    }

    private val ticker = object : Runnable {
        override fun run() {
            checkSessionTicker()
            uiHandler.postDelayed(this, 1000L)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        storage = CompanionStorage(this)
        applyStoredTheme()
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        tvDeviceInfo = findViewById(R.id.tv_device_info)
        tvNotifPermission = findViewById(R.id.tv_notif_permission)
        etDeviceId = findViewById(R.id.et_device_id)
        swLiveMode = findViewById(R.id.sw_live_mode)
        tvModeDesc = findViewById(R.id.tv_mode_desc)
        boxLiveConfig = findViewById(R.id.box_live_config)
        etLiveEndpoint = findViewById(R.id.et_live_endpoint)
        etLiveToken = findViewById(R.id.et_live_token)
        etChallengeJson = findViewById(R.id.et_challenge_json)
        tvActiveStatus = findViewById(R.id.tv_active_status)
        listHistory = findViewById(R.id.list_history)

        loadedChallenge = storage.loadActiveChallenge()
        etDeviceId.setText(storage.deviceId)
        etLiveEndpoint.setText(storage.liveEndpoint)
        etLiveToken.setText(storage.liveToken)
        swLiveMode.isChecked = storage.liveModeEnabled

        findViewById<Button>(R.id.btn_theme_toggle).setOnClickListener { toggleTheme() }
        findViewById<Button>(R.id.btn_open_access).setOnClickListener {
            startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
        }
        findViewById<Button>(R.id.btn_copy_pubkey).setOnClickListener {
            runCatching {
                val pem = KeystoreSigner.publicKeyPem()
                val cm = getSystemService(CLIPBOARD_SERVICE) as ClipboardManager
                cm.setPrimaryClip(ClipData.newPlainText("AEROTEST Device Public Key", pem))
                toast("Copied ECDSA P-256 public key (${KeystoreSigner.publicKeyFingerprint()}). Enroll it in AEROTEST OPS.")
            }.onFailure { toast("Keystore unavailable: ${it.message}") }
        }

        swLiveMode.setOnCheckedChangeListener { _, checked ->
            storage.liveModeEnabled = checked
            updateModeUi()
        }

        findViewById<Button>(R.id.btn_save_live).setOnClickListener {
            val ep = etLiveEndpoint.text.toString().trim()
            if (ep.isNotEmpty() && !ep.startsWith("https://")) {
                toast("Optional Live Mode requires an approved HTTPS URL (https://...).")
                return@setOnClickListener
            }
            storage.deviceId = etDeviceId.text.toString()
            storage.liveEndpoint = ep
            storage.liveToken = etLiveToken.text.toString()
            toast("Live bridge settings saved.")
        }

        findViewById<Button>(R.id.btn_scan_qr).setOnClickListener {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
                launchQrScanner()
            } else {
                cameraPermLauncher.launch(Manifest.permission.CAMERA)
            }
        }

        findViewById<Button>(R.id.btn_paste_qr).setOnClickListener {
            parseAndLoadChallenge(etChallengeJson.text.toString())
        }

        findViewById<Button>(R.id.btn_start_test).setOnClickListener { startNotificationTest() }
        findViewById<Button>(R.id.btn_stop_test).setOnClickListener { stopNotificationTest() }

        findViewById<Button>(R.id.btn_export_latest).setOnClickListener {
            val latest = storage.loadHistory().firstOrNull()
            if (latest == null) toast("No verification evidence recorded yet.") else shareEvidence(latest)
        }

        findViewById<Button>(R.id.btn_save_file).setOnClickListener {
            val latest = storage.loadHistory().firstOrNull()
            if (latest == null) {
                toast("No verification evidence recorded yet.")
            } else {
                pendingSaveJson = latest
                val tid = latest.optString("test_id", "evidence")
                saveDocLauncher.launch("aerotest-evidence-$tid.json")
            }
        }

        findViewById<Button>(R.id.btn_clear_evidence).setOnClickListener {
            AlertDialog.Builder(this)
                .setTitle("Clear Test Evidence?")
                .setMessage("Remove all locally stored verification results on this phone?")
                .setPositiveButton("Clear") { _, _ ->
                    storage.clearEvidence()
                    refreshUi()
                    toast("Local evidence cleared.")
                }
                .setNegativeButton("Cancel", null)
                .show()
        }

        findViewById<Button>(R.id.btn_disconnect_revoke).setOnClickListener {
            AlertDialog.Builder(this)
                .setTitle("Disconnect & Revoke Device?")
                .setMessage("Stops monitoring, wipes local tokens and evidence, and deletes this device's Android Keystore signing key. Also revoke this device in AEROTEST OPS.")
                .setPositiveButton("Disconnect & Wipe") { _, _ ->
                    storage.disconnectAndRevoke()
                    loadedChallenge = null
                    etDeviceId.setText("")
                    etLiveEndpoint.setText("")
                    etLiveToken.setText("")
                    etChallengeJson.setText("")
                    swLiveMode.isChecked = false
                    refreshUi()
                    toast("Device disconnected, local data wiped, and Keystore key deleted.")
                }
                .setNegativeButton("Cancel", null)
                .show()
        }

        updateModeUi()
        refreshUi()
    }

    override fun onStart() {
        super.onStart()
        ContextCompat.registerReceiver(
            this,
            updateReceiver,
            IntentFilter(AeroTestNotificationService.ACTION_EVIDENCE_UPDATED),
            ContextCompat.RECEIVER_NOT_EXPORTED,
        )
        uiHandler.post(ticker)
        refreshUi()
    }

    override fun onStop() {
        super.onStop()
        storage.deviceId = etDeviceId.text.toString()
        uiHandler.removeCallbacks(ticker)
        runCatching { unregisterReceiver(updateReceiver) }
    }

    private fun applyStoredTheme() {
        val mode = when (storage.darkModePref) {
            1 -> AppCompatDelegate.MODE_NIGHT_NO
            2 -> AppCompatDelegate.MODE_NIGHT_YES
            else -> AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM
        }
        AppCompatDelegate.setDefaultNightMode(mode)
    }

    private fun toggleTheme() {
        val next = when (storage.darkModePref) {
            2 -> 1
            1 -> 2
            else -> AppCompatDelegate.MODE_NIGHT_YES
        }
        storage.darkModePref = if (next == 1) 1 else 2
        applyStoredTheme()
    }

    private fun updateModeUi() {
        val live = swLiveMode.isChecked
        boxLiveConfig.visibility = if (live) View.VISIBLE else View.GONE
        tvModeDesc.text = if (live) {
            "Optional Live Mode enabled: also posts marker match to your approved HTTPS bridge. Offline JSON export still works."
        } else {
            "Offline QR Mode active (Recommended): zero phone-to-laptop network connection required."
        }
    }

    private fun isNotificationAccessGranted(): Boolean {
        val flat = Settings.Secure.getString(contentResolver, "enabled_notification_listeners").orEmpty()
        val me = ComponentName(this, AeroTestNotificationService::class.java).flattenToString()
        return flat.split(":").any { it.equals(me, ignoreCase = true) || it.contains(packageName) }
    }

    private fun parseAndLoadChallenge(raw: String) {
        runCatching {
            val ch = QrChallengeParser.parse(raw)
            if (ch.deviceId.isNotEmpty() && etDeviceId.text.isNullOrBlank()) {
                etDeviceId.setText(ch.deviceId)
                storage.deviceId = ch.deviceId
            }
            loadedChallenge = ch
            storage.saveActiveChallenge(ch, active = false, deadlineMs = 0L)
            toast("Challenge loaded: ${ch.marker}. Tap Start Notification Test when ready.")
            refreshUi()
        }.onFailure {
            toast("Invalid QR challenge: ${it.message}")
        }
    }

    private fun startNotificationTest() {
        storage.deviceId = etDeviceId.text.toString()
        if (!isNotificationAccessGranted()) {
            toast("Grant Android Notification Access first before starting a test.")
            return
        }
        val ch = loadedChallenge ?: run {
            toast("Scan an AEROTEST challenge QR (or load challenge JSON) first.")
            return
        }
        val nowMs = System.currentTimeMillis()
        if (ch.isExpired(nowMs)) {
            toast("This QR challenge has expired. Generate a fresh QR in AEROTEST OPS.")
            return
        }
        if (storage.hasRecordedNonce(ch.nonce)) {
            toast("Duplicate prevented: this QR challenge has already been executed.")
            return
        }
        if (ch.deviceId.isEmpty() && storage.deviceId.isEmpty()) {
            toast("Enter your Registered Device ID from AEROTEST OPS first.")
            return
        }
        val deadlineMs = minOf(ch.expiresAtMs, nowMs + ch.timeoutSeconds * 1000L)
        storage.saveActiveChallenge(ch, active = true, deadlineMs = deadlineMs)
        toast("Monitoring started for ${ch.marker} (${ch.sourcePackage}) only.")
        refreshUi()
    }

    private fun stopNotificationTest() {
        val ch = storage.loadActiveChallenge()
        val wasActive = storage.isMonitoringActive()
        storage.stopMonitoring()
        if (wasActive && ch != null && !storage.hasRecordedNonce(ch.nonce)) {
            val rec = storage.buildSignedEvidence(
                challenge = ch,
                status = "failed",
                observedAtMs = null,
                failureReason = "Stopped by operator before designated notification arrived",
            )
            storage.appendHistory(rec)
        }
        refreshUi()
        toast("Notification monitoring stopped.")
    }

    private fun checkSessionTicker() {
        val ch = storage.loadActiveChallenge()
        val deadline = storage.sessionDeadlineMs()
        if (ch != null && deadline > 0L) {
            val nowMs = System.currentTimeMillis()
            if (storage.isMonitoringActive()) {
                val rem = ((deadline - nowMs) / 1000L).coerceAtLeast(0L)
                tvActiveStatus.text = "LISTENING (${rem}s left)\nTest: ${ch.testId}\nPackage: ${ch.sourcePackage}\nMarker: ${ch.marker}"
            } else if (!storage.hasRecordedNonce(ch.nonce) && nowMs >= deadline) {
                storage.stopMonitoring()
                val rec = storage.buildSignedEvidence(
                    challenge = ch,
                    status = "timeout",
                    observedAtMs = null,
                    failureReason = "Designated marker ${ch.marker} not observed within ${ch.timeoutSeconds}s timeout",
                )
                storage.appendHistory(rec)
                refreshUi()
                toast("Timeout recorded — designated notification did not arrive in time.")
            }
        }
    }

    private fun shareEvidence(evidenceJson: JSONObject) {
        runCatching {
            val file = storage.writeExportFile(evidenceJson)
            val uri = FileProvider.getUriForFile(this, "$packageName.fileprovider", file)
            val intent = Intent(Intent.ACTION_SEND).apply {
                type = "application/json"
                putExtra(Intent.EXTRA_STREAM, uri)
                putExtra(Intent.EXTRA_SUBJECT, "AEROTEST Mobile Evidence · ${evidenceJson.optString("test_id")}")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            startActivity(Intent.createChooser(intent, "Export AEROTEST Evidence JSON"))
        }.onFailure { toast("Export failed: ${it.message}") }
    }

    private fun launchQrScanner() {
        val opts = ScanOptions().apply {
            setDesiredBarcodeFormats(ScanOptions.QR_CODE)
            setPrompt("Scan AEROTEST OPS Offline Notification Challenge QR")
            setBeepEnabled(false)
            setOrientationLocked(false)
        }
        qrLauncher.launch(opts)
    }

    private fun refreshUi() {
        val fp = runCatching { KeystoreSigner.publicKeyFingerprint() }.getOrDefault("Unavailable")
        tvDeviceInfo.text = "App: v${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE}) · ${Build.MANUFACTURER} ${Build.MODEL} · Android ${Build.VERSION.RELEASE} (SDK ${Build.VERSION.SDK_INT})\nKeystore ECDSA Key: $fp"

        val granted = isNotificationAccessGranted()
        tvNotifPermission.text = if (granted) {
            "Notification Access: GRANTED (explicitly enabled)"
        } else {
            "Notification Access: NOT GRANTED — tap Notification Access to enable"
        }

        val ch = loadedChallenge ?: storage.loadActiveChallenge()
        if (!storage.isMonitoringActive()) {
            tvActiveStatus.text = if (ch != null) {
                "Loaded challenge ready (monitoring OFF until Start):\nTest: ${ch.testId} · Marker: ${ch.marker}\nPackage: ${ch.sourcePackage}"
            } else {
                "Idle — monitoring disabled when no test is active."
            }
        }

        renderHistory()
    }

    private fun renderHistory() {
        listHistory.removeAllViews()
        val items = storage.loadHistory()
        if (items.isEmpty()) {
            listHistory.addView(TextView(this).apply {
                text = "No verification results yet. Scan a QR challenge from AEROTEST OPS to begin."
                alpha = 0.75f
            })
            return
        }
        val fmt = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US)
        for (item in items) {
            val status = item.optString("status", "unknown").uppercase(Locale.US)
            val marker = item.optString("marker", "")
            val pkg = item.optString("source_package", "")
            val obsMs = item.optLong("observed_at_ms", 0L)
            val latMs = if (item.has("estimated_latency_ms")) "${item.optLong("estimated_latency_ms")} ms" else "n/a"
            val signed = if (item.optString("signature_b64").isNotEmpty()) "ECDSA Signed" else "Unsigned"
            val reason = item.optString("failure_reason", "")
            val obsText = if (obsMs > 0L) fmt.format(Date(obsMs)) else "Not observed"

            val row = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(0, 12, 0, 12)
            }
            row.addView(TextView(this).apply {
                text = "[$status] ${item.optString("test_id")} · $marker ($signed)"
                textSize = 13.5f
            })
            row.addView(TextView(this).apply {
                text = "App: $pkg · Observed: $obsText · Est. latency: $latMs" +
                    if (reason.isNotEmpty()) "\nReason: $reason" else ""
                textSize = 12f
                alpha = 0.8f
            })
            row.addView(Button(this).apply {
                text = "Export JSON"
                setOnClickListener { shareEvidence(item) }
            })
            listHistory.addView(row)
        }
    }

    private fun toast(msg: String) {
        Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
    }
}
