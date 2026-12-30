import { api } from './services/liveApi.js';
import { escapeHtml as esc } from './core/sanitize.js';

const $ = (id) => document.getElementById(id);

const QR_TONE = {
  generating_qr: 'active',
  ready_to_scan: 'active',
  waiting_for_device: 'running',
  device_discovered: 'running',
  pairing_in_progress: 'running',
  establishing_connection: 'running',
  connected: 'verified',
  expired: 'warning',
  network_unreachable: 'failed',
  pairing_failed: 'failed',
};

export function wirelessMobilePanel() {
  return `
  <section class="card-live panel-reveal" id="mobile-companion-panel">
    <div class="card-head">
      <h2>Mobile Companion — Zero Debugging (Recommended)</h2>
      <span class="status-pill" id="comp-build-pill" data-tone="verified">Offline QR · Zero ADB</span>
    </div>
    <p class="muted-note">Recommended for managed corporate networks where Zscaler or endpoint firewalls block peer-to-peer ADB TCP ports. Verifies designated <code>AEROTEST-*</code> notifications on Android 11+ (including moto g(60)) with <strong>zero USB debugging, zero wireless debugging, zero Node.js, and zero root</strong>. Never reads OTPs or personal messages.</p>

    <div class="row" id="comp-downloads" style="margin:10px 0;">
      <a class="btn btn-sm btn-primary" id="comp-dl-apk" href="/api/mobile/companion/download/apk" style="color:#06121a;font-weight:600;text-decoration:none;" hidden>Download Signed APK</a>
      <a class="btn btn-sm btn-primary" id="comp-dl-source" href="/api/mobile/companion/download/source" style="color:#06121a;font-weight:600;text-decoration:none;" hidden>Download Sanitized Android Source (.zip)</a>
      <span class="kbd-chip" id="comp-apk-version">v2.0.0 · Android 11+ (SDK 30–34)</span>
      <span class="kbd-chip" id="comp-apk-size" hidden>0 B</span>
      <span class="kbd-chip" id="comp-apk-sha" hidden style="font-family:var(--font-mono);">SHA-256</span>
    </div>
    <p class="muted-note" id="comp-artifact-note" style="font-size:12px;margin-top:4px;">Checking build artifacts...</p>

    <details style="margin:8px 0 12px;padding:10px 12px;border-radius:8px;background:var(--bg-elevated);border:1px solid var(--border-subtle);">
      <summary style="cursor:pointer;font-weight:600;">Setup instructions (Android 11+ / moto g(60) · Offline QR workflow)</summary>
      <ol class="muted-note" style="margin:8px 0 0 18px;font-size:12.5px;line-height:1.55;">
        <li>Build and install <strong>AEROTEST Companion</strong> from the sanitized Gradle/Kotlin source ZIP on an approved Android build machine or CI (or download the signed APK when available).</li>
        <li>Open the app on your phone, tap <strong>Notification Access</strong>, and explicitly grant access to <em>AEROTEST Synthetic Notification Observer</em>.</li>
        <li>Tap <strong>Copy Signing Key</strong> in the app and register your device below (pasting its ECDSA P-256 public key for cryptographic verification). Enter the returned <strong>Device ID</strong> in the phone app.</li>
        <li>Click <strong>Generate Test QR</strong> below, scan it in the Companion app, tap <strong>Start Notification Test</strong>, and click <strong>Prepare Gmail notification</strong> to send one approved synthetic email.</li>
        <li>Once Gmail displays the notification on your phone, tap <strong>Share Latest JSON</strong> or <strong>Save Evidence File</strong>, transfer via a company-approved channel, and upload it under <strong>Import Verification Evidence</strong> below.</li>
      </ol>
    </details>

    <div class="split">
      <!-- Left: Device Registration + Generate Offline QR Challenge -->
      <div style="padding:12px;border-radius:10px;background:var(--bg-elevated);border:1px solid var(--border-subtle);">
        <h3 style="margin-top:0;">1. Register Companion Device</h3>
        <div class="row">
          <input id="comp-name" placeholder="Device name (e.g. moto g(60))" autocomplete="off">
          <input id="comp-marker" placeholder="Optional default marker (AEROTEST-...)" autocomplete="off">
        </div>
        <textarea id="comp-pubkey" rows="2" placeholder="Optional Android Keystore ECDSA P-256 Public Key (PEM or Base64) for signed evidence verification" style="width:100%;margin-top:6px;font-family:var(--font-mono);font-size:11.5px;"></textarea>
        <div class="row" style="margin-top:6px;">
          <button type="button" class="btn btn-sm btn-primary" id="comp-register">Register device</button>
          <button type="button" class="btn btn-sm btn-ghost" id="comp-refresh">Refresh</button>
        </div>
        <pre id="comp-token-once" hidden style="border:2px solid var(--accent-amber);padding:8px;font-size:11.5px;overflow:auto;"></pre>
        <div id="comp-list" style="margin-top:8px;"></div>

        <hr style="border:0;border-top:1px solid var(--border-hairline);margin:14px 0;">

        <h3 style="margin-top:0;">2. Generate Offline Test QR Challenge</h3>
        <p class="muted-note" style="font-size:12px;">Generates a bounded challenge QR (<code>aerotest.mobile.challenge.v1</code> — NOT an ADB pairing QR, contains zero secrets).</p>
        <div class="row">
          <select id="comp-ch-device" aria-label="Target companion device"><option value="">Any registered device</option></select>
          <input id="comp-ch-pkg" value="com.google.android.gm" placeholder="Source package" style="min-width:160px;">
        </div>
        <div class="row">
          <input id="comp-ch-marker" placeholder="Auto-generated AEROTEST-SYNC-..." autocomplete="off">
          <label style="font-size:12px;">Timeout (s) <input id="comp-ch-timeout" type="number" min="15" max="600" value="120" style="width:72px;"></label>
        </div>
        <div class="row">
          <button type="button" class="btn btn-sm btn-primary" id="comp-gen-qr">Generate Test QR</button>
          <button type="button" class="btn btn-sm" id="comp-prep-gmail" disabled>Prepare Gmail notification</button>
          <button type="button" class="btn btn-sm btn-ghost" id="comp-copy-ch" disabled>Copy challenge JSON</button>
        </div>
        <div id="comp-qr-stage" hidden style="margin-top:10px;display:flex;gap:12px;align-items:flex-start;flex-wrap:wrap;">
          <img id="comp-qr-img" alt="Offline Mobile Companion Test Challenge QR" width="196" height="196" style="border-radius:10px;background:#fff;padding:8px;border:1px solid var(--border-subtle);">
          <div style="flex:1;min-width:190px;">
            <div class="row" style="margin-top:0;">
              <span class="status-pill" id="comp-ch-badge" data-tone="active">Active</span>
              <span class="kbd-chip" id="comp-ch-countdown">Valid</span>
            </div>
            <pre id="comp-ch-meta" style="font-size:11.5px;max-height:145px;overflow:auto;margin-top:6px;"></pre>
          </div>
        </div>
      </div>

      <!-- Right: Import Verification Evidence + Results & Reports -->
      <div style="padding:12px;border-radius:10px;background:var(--bg-elevated);border:1px solid var(--border-subtle);">
        <h3 style="margin-top:0;">3. Import Verification Evidence</h3>
        <p class="muted-note" style="font-size:12px;">Validates JSON schema, challenge nonce, expiry, device enrollment, replay/duplicate protection, clock consistency, and ECDSA signature. Offline imported evidence is clearly distinguished from live connected devices.</p>
        <div class="row">
          <input type="file" id="comp-ev-file" accept=".json,application/json" aria-label="Companion evidence JSON file">
          <button type="button" class="btn btn-sm btn-primary" id="comp-import-file">Import JSON file</button>
        </div>
        <textarea id="comp-ev-json" rows="4" placeholder="Or paste exported aerotest-evidence-*.json here..." style="width:100%;margin-top:6px;font-family:var(--font-mono);font-size:11.5px;"></textarea>
        <div class="row" style="margin-top:6px;">
          <button type="button" class="btn btn-sm" id="comp-import-text">Validate &amp; import pasted JSON</button>
        </div>
        <p role="status" id="comp-status" class="muted-note" style="font-weight:600;margin-top:6px;"></p>
        <pre id="comp-import-out" hidden style="max-height:150px;overflow:auto;font-size:11.5px;"></pre>

        <hr style="border:0;border-top:1px solid var(--border-hairline);margin:14px 0;">

        <h3 style="margin-top:0;">4. Companion Notification Results &amp; Reports</h3>
        <div id="comp-results-list" style="max-height:280px;overflow:auto;"></div>
      </div>
    </div>

    <details style="margin-top:10px;">
      <summary style="cursor:pointer;font-size:12.5px;font-weight:600;">Optional Live Mode (requires separately configured HTTPS bridge)</summary>
      <p class="muted-note" style="font-size:12px;margin-top:6px;">Flask port <code>5051</code> remains loopback-only (<code>127.0.0.1</code>). Live event submission (<code>POST /api/mobile/companion/report</code> with <code>Authorization: Bearer &lt;one-time-token&gt;</code>) is optional and never required for offline QR verification. Do not expose port 5051 directly to the internet.</p>
    </details>
  </section>

  <section class="card-live panel-reveal" id="wireless-mobile-panel">
    <div class="card-head">
      <h2>Wireless Android Device Manager — Advanced Automation Engine (Python UIAutomator2 · Zero Node.js)</h2>
      <span class="status-pill" id="mob-runtime-pill" data-tone="active">Checking...</span>
    </div>
    <p class="muted-note">Native Android 11+ Wireless Debugging via pure-Python <code>uiautomator2</code> + <code>adbutils</code> + local <code>qrcode</code> for full UI control when peer-to-peer LAN TCP is permitted. Pairing secrets remain in memory only and are never logged or stored.</p>

    <div class="row" role="tablist" aria-label="Android wireless pairing mode" style="margin:10px 0;">
      <button type="button" class="btn btn-sm btn-primary" role="tab" aria-selected="true" id="mob-tab-qr">Pair with QR Code (ADB Wi-Fi)</button>
      <button type="button" class="btn btn-sm" role="tab" aria-selected="false" id="mob-tab-manual">Pair with Code (Manual Fallback)</button>
      <button type="button" class="btn btn-sm btn-ghost" id="mob-refresh" style="margin-left:auto;">Discover &amp; refresh</button>
    </div>

    <div id="mob-pane-qr" role="tabpanel" style="padding:12px;border-radius:10px;background:var(--bg-elevated);border:1px solid var(--border-subtle);margin-bottom:12px;">
      <div class="split">
        <div style="display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;min-height:240px;">
          <img id="mob-qr-img" alt="Native Android ADB Wi-Fi Pairing QR Code" width="220" height="220" style="border-radius:10px;background:#fff;padding:8px;border:1px solid var(--border-subtle);" hidden>
          <p id="mob-qr-placeholder" class="muted-note" style="text-align:center;">Click <strong>Generate QR Code</strong> to start a one-time native Android Wi-Fi pairing session.</p>
          <div class="row" style="justify-content:center;margin:0;">
            <button type="button" class="btn btn-sm btn-primary" id="mob-qr-start">Generate QR Code</button>
            <button type="button" class="btn btn-sm" id="mob-qr-regen" hidden>Regenerate QR</button>
            <button type="button" class="btn btn-sm btn-danger" id="mob-qr-cancel" hidden>Cancel</button>
          </div>
        </div>
        <div>
          <div class="row" style="justify-content:space-between;margin-top:0;">
            <span class="status-pill" id="mob-qr-state" data-tone="idle">Idle</span>
            <span class="kbd-chip" id="mob-qr-countdown" hidden>Expires in 120s</span>
          </div>
          <p id="mob-qr-detail" style="margin:8px 0;font-weight:500;">Scan with Android 11+ Wireless Debugging: <strong>Settings → Developer options → Wireless debugging → Pair device with QR code</strong>.</p>
          <ul id="mob-qr-diag" class="muted-note" style="margin:6px 0 0 18px;font-size:12px;"></ul>
          <p class="muted-note" style="margin-top:8px;font-size:11.5px;">Note: Wireless ADB requires direct LAN TCP connectivity and cannot bypass Zscaler, corporate endpoint firewalls, or Wi-Fi client isolation. On managed laptops where peer-to-peer LAN TCP is blocked, use <strong>Mobile Companion — Zero Debugging</strong> above.</p>
        </div>
      </div>
    </div>

    <div id="mob-pane-manual" role="tabpanel" hidden style="padding:12px;border-radius:10px;background:var(--bg-elevated);border:1px solid var(--border-subtle);margin-bottom:12px;">
      <p class="muted-note">Manual fallback: register your phone's LAN IP and dynamic 5-digit Wireless Debugging Connect port, then enter the one-time Pairing port and 6-digit code.</p>
      <div class="row">
        <input id="mob-name" placeholder="Device alias (e.g. moto g(60))" autocomplete="off">
        <input id="mob-host" placeholder="Wi-Fi IP (e.g. 192.168.1.50)" autocomplete="off">
        <input id="mob-port" type="number" min="1024" max="65535" value="5555" style="width:96px;" aria-label="Connect port">
        <input id="mob-pkg" value="com.google.android.gm" placeholder="Default package" autocomplete="off">
        <button type="button" class="btn btn-sm btn-primary" id="mob-register">Register device</button>
      </div>
      <div class="row" id="mob-pair-box" style="margin-top:8px;">
        <select id="mob-pair-device" aria-label="Device to pair"></select>
        <button type="button" class="btn btn-sm" id="mob-find-port">Find pairing port</button>
        <input id="mob-pair-port" type="number" min="1024" max="65535" placeholder="Pairing port" style="width:120px;">
        <input id="mob-pair-code" type="password" inputmode="numeric" maxlength="6" autocomplete="off" placeholder="6-digit code" style="width:120px;">
        <button type="button" class="btn btn-sm btn-primary" id="mob-do-pair">Pair wirelessly</button>
      </div>
    </div>

    <h3 style="margin:10px 0 6px;">Previously Paired &amp; Registered Devices</h3>
    <div id="mob-device-list"></div>
    <p role="status" id="mob-status" class="muted-note"></p>
  </section>

  <section class="card-live panel-reveal" id="mobile-studio-panel">
    <div class="card-head">
      <h2>Mobile Execution Studio &amp; Live ADB Notification Verification</h2>
      <span class="status-pill" id="mob-active-pill" data-tone="idle">No active device</span>
    </div>
    <div class="split">
      <div>
        <div class="row">
          <label>Quality <input id="mob-quality" type="range" min="25" max="95" value="70"></label>
          <label><input id="mob-redact" type="checkbox" checked> Redact top status bar</label>
          <button type="button" class="btn btn-sm btn-primary" id="mob-shot">Capture screen</button>
          <button type="button" class="btn btn-sm" id="mob-hierarchy">Inspect UI hierarchy</button>
        </div>
        <div class="row">
          <button type="button" class="btn btn-sm" data-mob-key="back">Back</button>
          <button type="button" class="btn btn-sm" data-mob-key="home">Home</button>
          <button type="button" class="btn btn-sm" data-mob-key="recent">Recents</button>
          <button type="button" class="btn btn-sm" id="mob-notif-shade">Open notifications</button>
          <select id="mob-ori" aria-label="Orientation"><option value="natural">Portrait</option><option value="left">Landscape L</option><option value="right">Landscape R</option></select>
          <button type="button" class="btn btn-sm" id="mob-set-ori">Rotate</button>
          <button type="button" class="btn btn-sm btn-danger" id="mob-stop">Stop</button>
        </div>
        <div class="row">
          <button type="button" class="btn btn-sm" data-mob-scroll="up">Scroll Up</button>
          <button type="button" class="btn btn-sm" data-mob-scroll="down">Scroll Down</button>
          <input id="mob-text-in" placeholder="Synthetic text input" autocomplete="off">
          <button type="button" class="btn btn-sm" id="mob-send-text">Type text</button>
          <input id="mob-launch-pkg" value="com.google.android.gm" placeholder="Package name" autocomplete="off">
          <button type="button" class="btn btn-sm" id="mob-launch">Launch app</button>
        </div>
        <div style="margin-top:8px;text-align:center;background:var(--bg-elevated);border:1px solid var(--border-subtle);border-radius:10px;padding:8px;">
          <img id="mob-screen-img" alt="Wireless Android screen preview (click to tap)" style="max-width:100%;max-height:460px;cursor:crosshair;border-radius:6px;" hidden>
          <p id="mob-screen-empty" class="muted-note">Connect a wireless device and click <strong>Capture screen</strong> to inspect and interact.</p>
        </div>
      </div>
      <div>
        <h3>Designated Synthetic Notification Verification (Live ADB)</h3>
        <p class="muted-note">Observes ONLY notifications matching the target app AND synthetic marker (never reads OTPs or personal messages). Separate from Gmail SMTP acceptance.</p>
        <div class="row">
          <input id="mob-ver-pkg" value="com.google.android.gm" placeholder="Target package">
          <input id="mob-ver-marker" placeholder="Correlation marker (e.g. AEROTEST-SYNC-01)">
          <button type="button" class="btn btn-sm" id="mob-gen-marker">New marker</button>
        </div>
        <div class="row">
          <select id="mob-ver-action" aria-label="Notification action">
            <option value="observe">Observe arrival only</option>
            <option value="tap">Observe &amp; tap designated notification</option>
            <option value="dismiss">Observe &amp; dismiss designated notification</option>
          </select>
          <label>Timeout (s) <input id="mob-ver-timeout" type="number" min="2" max="120" value="25" style="width:72px;"></label>
          <button type="button" class="btn btn-sm btn-primary" id="mob-verify-notif">Verify notification</button>
        </div>
        <pre id="mob-verify-out" style="max-height:180px;overflow:auto;"></pre>
        <details style="margin-top:8px;"><summary style="cursor:pointer;font-weight:600;">Discovered UI Locators</summary><pre id="mob-locators" style="max-height:200px;overflow:auto;"></pre></details>
        <details style="margin-top:8px;"><summary style="cursor:pointer;font-weight:600;">Mobile Run History &amp; Reports</summary><div id="mob-history"></div></details>
      </div>
    </div>
  </section>`;
}

export async function mountWirelessMobile(run = null) {
  const panel = $('wireless-mobile-panel');
  const compPanel = $('mobile-companion-panel');
  if (!panel || !compPanel) return;
  const runId = run?.run_id || '';
  const say = (msg) => { if ($('mob-status')) $('mob-status').textContent = msg; };
  const sayComp = (msg) => { if ($('comp-status')) $('comp-status').textContent = msg; };
  const safe = (fn) => async (ev) => { try { say(''); await fn(ev); } catch (e) { say(e.message); } };
  const safeComp = (fn) => async (ev) => { try { sayComp(''); await fn(ev); } catch (e) { sayComp(e.message); } };

  let qrSessionId = null;
  let qrPollTimer = null;
  let activeChallenge = null;
  let chCountdownTimer = null;

  const stopQrPoll = () => {
    if (qrPollTimer) { clearInterval(qrPollTimer); qrPollTimer = null; }
  };

  const stopChCountdown = () => {
    if (chCountdownTimer) { clearInterval(chCountdownTimer); chCountdownTimer = null; }
  };

  const setMode = (mode) => {
    const isQr = mode === 'qr';
    $('mob-pane-qr').hidden = !isQr;
    $('mob-pane-manual').hidden = isQr;
    $('mob-tab-qr').classList.toggle('btn-primary', isQr);
    $('mob-tab-manual').classList.toggle('btn-primary', !isQr);
    $('mob-tab-qr').setAttribute('aria-selected', String(isQr));
    $('mob-tab-manual').setAttribute('aria-selected', String(!isQr));
  };
  $('mob-tab-qr').onclick = () => setMode('qr');
  $('mob-tab-manual').onclick = () => setMode('manual');

  const capture = () => {
    const img = $('mob-screen-img');
    if (!img) return;
    const q = $('mob-quality').value;
    const r = $('mob-redact').checked ? '1' : '0';
    img.src = `/api/mobile/studio/screen?quality=${q}&redact_top=${r}&t=${Date.now()}`;
    img.hidden = false;
    $('mob-screen-empty').hidden = true;
  };

  const renderChallenge = (ch) => {
    activeChallenge = ch;
    stopChCountdown();
    if (!ch) {
      $('comp-qr-stage').hidden = true;
      $('comp-prep-gmail').disabled = true;
      $('comp-copy-ch').disabled = true;
      return;
    }
    $('comp-qr-stage').hidden = false;
    $('comp-qr-img').src = `/api/mobile/companion/challenges/${encodeURIComponent(ch.id)}/qr?t=${Date.now()}`;
    $('comp-prep-gmail').disabled = false;
    $('comp-copy-ch').disabled = false;
    $('comp-ch-meta').textContent = JSON.stringify({
      test_id: ch.test_id,
      marker: ch.marker,
      source_package: ch.source_package,
      run_id: ch.run_id,
      nonce: ch.nonce,
      timeout_seconds: ch.timeout_seconds,
      expires_at: new Date(ch.expires_at_ms).toLocaleTimeString(),
    }, null, 2);
    const updateTick = () => {
      if (!compPanel.isConnected || !activeChallenge) { stopChCountdown(); return; }
      const rem = Math.max(0, Math.round((activeChallenge.expires_at_ms - Date.now()) / 1000));
      $('comp-ch-countdown').textContent = rem > 0 ? `Expires in ${rem}s` : 'Expired';
      $('comp-ch-badge').textContent = rem > 0 ? 'Ready to scan' : 'Expired';
      $('comp-ch-badge').dataset.tone = rem > 0 ? 'verified' : 'warning';
      if (rem === 0) stopChCountdown();
    };
    updateTick();
    chCountdownTimer = setInterval(updateTick, 1000);
  };

  const renderQrState = (st) => {
    if (!panel.isConnected) { stopQrPoll(); return; }
    const badge = $('mob-qr-state');
    badge.textContent = st.state_label || st.state;
    badge.dataset.tone = QR_TONE[st.state] || 'idle';
    $('mob-qr-detail').textContent = st.detail || '';
    $('mob-qr-diag').replaceChildren(...(st.diagnostics || []).map((line) => {
      const li = document.createElement('li');
      li.textContent = line;
      return li;
    }));
    const cd = $('mob-qr-countdown');
    if (st.remaining_seconds > 0 && !['connected', 'expired', 'pairing_failed', 'network_unreachable'].includes(st.state)) {
      cd.textContent = `Expires in ${st.remaining_seconds}s`;
      cd.hidden = false;
    } else {
      cd.hidden = true;
    }
    const img = $('mob-qr-img');
    const ph = $('mob-qr-placeholder');
    if (st.has_qr) {
      const want = `/api/mobile/qr/${encodeURIComponent(st.session_id)}/image`;
      if (!img.src.endsWith(want)) img.src = want;
      img.hidden = false;
      ph.hidden = true;
    } else {
      img.hidden = true;
      img.removeAttribute('src');
      ph.hidden = false;
      ph.textContent = st.state === 'connected'
        ? 'Paired and connected! Mobile Execution Studio is ready below.'
        : 'Click Regenerate QR to start a new one-time pairing session.';
    }
    $('mob-qr-start').hidden = true;
    $('mob-qr-regen').hidden = false;
    const active = ['generating_qr', 'ready_to_scan', 'waiting_for_device', 'device_discovered', 'pairing_in_progress', 'establishing_connection'].includes(st.state);
    $('mob-qr-cancel').hidden = !active;

    if (!active) {
      stopQrPoll();
      if (st.state === 'connected') {
        refresh().then(() => {
          $('mobile-studio-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
          capture();
        });
      }
    }
  };

  const startQr = async () => {
    stopQrPoll();
    $('mob-qr-state').textContent = 'Generating QR';
    $('mob-qr-state').dataset.tone = 'active';
    const st = await api('mobile/qr/start', 'POST', { ttl_seconds: 120 });
    qrSessionId = st.session_id;
    renderQrState(st);
    qrPollTimer = setInterval(async () => {
      if (!panel.isConnected || !qrSessionId) { stopQrPoll(); return; }
      try {
        const next = await api(`mobile/qr/${encodeURIComponent(qrSessionId)}/status`);
        renderQrState(next);
      } catch {
        stopQrPoll();
      }
    }, 1000);
  };

  $('mob-qr-start').onclick = safe(startQr);
  $('mob-qr-regen').onclick = safe(startQr);
  $('mob-qr-cancel').onclick = safe(async () => {
    stopQrPoll();
    if (!qrSessionId) return;
    const st = await api(`mobile/qr/${encodeURIComponent(qrSessionId)}/cancel`, 'POST', {});
    renderQrState(st);
  });

  async function connectDevice(id, action, fields) {
    try {
      await api(`mobile/devices/${id}/${action}`, 'POST', fields);
    } finally {
      await refresh().catch(() => {});
    }
    say('Connected wirelessly.');
  }

  async function refresh() {
    const [data, hist, comp, evList] = await Promise.all([
      api('mobile/devices'),
      api('mobile/history'),
      api('mobile/companion/devices'),
      api('mobile/companion/evidence' + (runId ? `?run_id=${encodeURIComponent(runId)}` : '')),
    ]);
    if (!panel.isConnected) return;

    // Companion artifacts & download controls
    $('comp-dl-apk').hidden = !comp.apk_built;
    $('comp-dl-source').hidden = !comp.source_zip_ready;
    $('comp-build-pill').textContent = comp.apk_built
      ? (comp.apk_signed ? 'Signed APK Ready · Zero Debugging' : 'APK Present · Check Signature')
      : 'Source Package Ready · Offline QR';
    $('comp-build-pill').dataset.tone = comp.apk_built && comp.apk_signed ? 'verified' : 'active';
    $('comp-apk-version').textContent = `${comp.apk_package_name || 'com.aerotest.companion'} v${comp.apk_version_name || '2.0.0'} · Android 11+ (SDK ${comp.apk_min_sdk || 30}–${comp.apk_target_sdk || 34})`;
    if (comp.apk_built) {
      $('comp-apk-size').textContent = `${comp.apk_size.toLocaleString()} B`;
      $('comp-apk-size').hidden = false;
      $('comp-apk-sha').textContent = `APK SHA-256: ${(comp.apk_sha256 || '').slice(0, 16)}…`;
      $('comp-apk-sha').title = comp.apk_sha256 || '';
      $('comp-apk-sha').hidden = false;
      $('comp-artifact-note').textContent = `${comp.apk_build_status} · ${comp.apk_filename} (${comp.apk_size.toLocaleString()} B) · Full SHA-256: ${comp.apk_sha256}`;
    } else if (comp.source_zip_ready) {
      $('comp-apk-size').textContent = `Source ZIP ${comp.source_zip_size.toLocaleString()} B`;
      $('comp-apk-size').hidden = false;
      $('comp-apk-sha').textContent = `ZIP SHA-256: ${(comp.source_zip_sha256 || '').slice(0, 16)}…`;
      $('comp-apk-sha').title = comp.source_zip_sha256 || '';
      $('comp-apk-sha').hidden = false;
      $('comp-artifact-note').textContent = `${comp.apk_build_status}. Source ZIP includes Gradle 8.7 wrapper, GitHub Actions workflow, and build-companion-apk.ps1. Place built aerotest-companion-signed.apk in data/companion/ to enable Download Signed APK.`;
    } else {
      $('comp-apk-size').hidden = true;
      $('comp-apk-sha').hidden = true;
      $('comp-artifact-note').textContent = comp.status_note;
    }

    // Companion device dropdown + list
    const prevCompDev = $('comp-ch-device').value;
    const activeDevs = (comp.devices || []).filter((c) => !c.revoked && c.enabled);
    $('comp-ch-device').replaceChildren(
      new Option('Any registered companion device', ''),
      ...activeDevs.map((c) => new Option(`${c.name} (${c.id.slice(0, 8)}…)`, c.id))
    );
    if (activeDevs.some((c) => c.id === prevCompDev)) $('comp-ch-device').value = prevCompDev;

    $('comp-list').innerHTML = (comp.devices || []).map((c) => `
      <div class="row" style="justify-content:space-between;padding:8px 10px;border-radius:8px;background:var(--bg-surface);border:1px solid var(--border-hairline);margin-top:6px;">
        <div>
          <strong>${esc(c.name)}</strong> · <span class="kbd-chip">${esc(c.id)}</span>
          <span class="status-pill" data-tone="${c.revoked ? 'failed' : c.enabled ? 'verified' : 'idle'}">${c.revoked ? 'Revoked' : c.enabled ? 'Active' : 'Paused'}</span>
          ${c.public_key_fingerprint ? `<span class="kbd-chip">Key ${esc(c.public_key_fingerprint)}</span>` : '<span class="kbd-chip">No signing key</span>'}
          <br><small class="muted-note">${(c.events || []).length} recorded verification${(c.events || []).length === 1 ? '' : 's'}</small>
        </div>
        <div class="row" style="margin:0;">
          ${c.revoked ? '' : `<button type="button" class="btn btn-sm" data-comp-key="${esc(c.id)}">Enroll Key</button><button type="button" class="btn btn-sm" data-comp-toggle="${esc(c.id)}">${c.enabled ? 'Disable' : 'Enable'}</button><button type="button" class="btn btn-sm btn-danger" data-comp-revoke="${esc(c.id)}">Revoke</button>`}
        </div>
      </div>`).join('') || '<p class="muted-note">No companion devices registered yet.</p>';

    compPanel.querySelectorAll('[data-comp-toggle]').forEach((b) => { b.onclick = safeComp(async () => { await api(`mobile/companion/devices/${b.dataset.compToggle}/toggle`, 'POST', {}); await refresh(); }); });
    compPanel.querySelectorAll('[data-comp-revoke]').forEach((b) => { b.onclick = safeComp(async () => { if (confirm('Permanently revoke this companion device?')) { await api(`mobile/companion/devices/${b.dataset.compRevoke}/revoke`, 'POST', {}); await refresh(); } }); });
    compPanel.querySelectorAll('[data-comp-key]').forEach((b) => {
      b.onclick = safeComp(async () => {
        const pem = prompt('Paste the Android Keystore ECDSA P-256 public key (SPKI PEM or Base64) copied from the Companion app:');
        if (!pem || !pem.trim()) return;
        await api(`mobile/companion/devices/${b.dataset.compKey}/enroll-key`, 'POST', { public_key_pem: pem.trim() });
        sayComp('Android Keystore ECDSA public key enrolled for signed evidence verification.');
        await refresh();
      });
    });

    // Companion verification evidence list
    $('comp-results-list').innerHTML = (evList.evidence || []).map((ev) => `
      <div class="row" style="justify-content:space-between;padding:8px 10px;border-radius:8px;background:var(--bg-surface);border:1px solid var(--border-hairline);margin-top:6px;">
        <div>
          <strong>${esc(ev.test_id || ev.id)}</strong> · <code>${esc(ev.marker)}</code>
          <span class="status-pill" data-tone="${ev.status === 'passed' ? 'verified' : 'failed'}">${esc(ev.status)}</span>
          <span class="kbd-chip">${ev.verification_origin === 'offline_imported_device_evidence' ? 'Offline Imported' : 'Live Companion'}</span>
          <span class="kbd-chip">${ev.signature_status === 'verified' ? 'ECDSA Signed' : esc(ev.signature_status || 'Unsigned')}</span><br>
          <small class="muted-note">${esc(ev.device_name || ev.device_id)} · ${esc(ev.source_package)} · ${ev.observed_at_ms ? new Date(ev.observed_at_ms).toLocaleString() : 'Not observed'} · ${ev.delivery_latency_ms != null ? `Latency ${ev.delivery_latency_ms} ms` : (ev.clock_consistent === false ? 'Latency withheld (clock skew)' : 'Latency n/a')}${ev.failure_reason ? ' · ' + esc(ev.failure_reason) : ''}</small>
        </div>
        <a class="btn btn-sm" href="/api/mobile/companion/evidence/${encodeURIComponent(ev.id)}/report" target="_blank" rel="noopener">JSON report</a>
      </div>`).join('') || '<p class="muted-note">No companion verification results imported yet.</p>';

    // Wireless ADB runtime + devices
    const rt = data.runtime;
    const pill = $('mob-runtime-pill');
    pill.textContent = rt.uiautomator2 && rt.adb_available ? 'UIAutomator2 + ADB Ready (No Node.js)' : 'Install uiautomator2 + adbutils';
    pill.dataset.tone = rt.uiautomator2 && rt.adb_available ? 'verified' : 'warning';

    const act = data.active;
    const ap = $('mob-active-pill');
    ap.textContent = act ? `${act.name} · ${act.status} (${act.model})` : 'No active device';
    ap.dataset.tone = act?.status === 'connected' ? 'verified' : 'idle';

    const previousDevice = $('mob-pair-device').value;
    $('mob-pair-device').replaceChildren(...data.devices.map((d) => new Option(`${d.name} (${d.host})`, d.id)));
    if (data.devices.some((d) => d.id === previousDevice)) $('mob-pair-device').value = previousDevice;
    else clearPair();
    $('mob-device-list').innerHTML = data.devices.map((d) => `
      <div class="row" style="justify-content:space-between;padding:8px 10px;border-radius:8px;background:var(--bg-elevated);border:1px solid var(--border-hairline);margin-top:6px;">
        <div>
          <strong>${esc(d.name)}</strong> ${d.active ? '<span class="status-pill" data-tone="verified">Active</span>' : ''}
          <span class="status-pill" data-tone="${d.status === 'connected' ? 'verified' : 'idle'}">${esc(d.status)}</span>
          ${d.paired_via === 'qr' ? '<span class="kbd-chip">QR Paired</span>' : ''}<br>
          <small class="muted-note" style="font-family:var(--font-mono);">${esc(d.host)}:${esc(d.port)} · ${esc(d.manufacturer)} ${esc(d.model)} · Android ${esc(d.android_version)} · ${esc(d.resolution)}</small>
        </div>
        <div class="row" style="margin:0;">
          <input type="number" min="1024" max="65535" value="${esc(d.port)}" data-mob-port="${esc(d.id)}" style="width:88px;" title="Android 11+ Wireless Debugging connect port" aria-label="Connect port for ${esc(d.name)}">
          <button type="button" class="btn btn-sm" data-mob-select="${esc(d.id)}">Select</button>
          <button type="button" class="btn btn-sm btn-primary" data-mob-reconnect="${esc(d.id)}" title="Auto-resolve mDNS port and reconnect">Reconnect</button>
          <button type="button" class="btn btn-sm" data-mob-connect="${esc(d.id)}">Connect</button>
          <button type="button" class="btn btn-sm" data-mob-disconnect="${esc(d.id)}">Disconnect</button>
          <button type="button" class="btn btn-sm btn-danger" data-mob-del="${esc(d.id)}">Remove</button>
        </div>
      </div>`).join('') || '<p class="muted-note">No wireless Android devices registered yet. Scan a QR code above or switch to Manual Fallback.</p>';

    panel.querySelectorAll('[data-mob-select]').forEach((b) => { b.onclick = safe(async () => { await api(`mobile/devices/${b.dataset.mobSelect}/select`, 'POST', {}); await refresh(); }); });
    panel.querySelectorAll('[data-mob-reconnect]').forEach((b) => { b.onclick = safe(async () => { await connectDevice(b.dataset.mobReconnect, 'reconnect', {}); }); });
    panel.querySelectorAll('[data-mob-connect]').forEach((b) => { b.onclick = safe(async () => { const pEl = panel.querySelector(`[data-mob-port="${b.dataset.mobConnect}"]`); const port = pEl ? Number(pEl.value) : undefined; await connectDevice(b.dataset.mobConnect, 'connect', port ? { port } : {}); }); });
    panel.querySelectorAll('[data-mob-disconnect]').forEach((b) => { b.onclick = safe(async () => { await api(`mobile/devices/${b.dataset.mobDisconnect}/disconnect`, 'POST', {}); say('Disconnected.'); await refresh(); }); });
    panel.querySelectorAll('[data-mob-del]').forEach((b) => { b.onclick = safe(async () => { if (confirm('Remove this device profile?')) { await api(`mobile/devices/${b.dataset.mobDel}`, 'DELETE'); await refresh(); } }); });

    $('mob-history').innerHTML = (hist.runs || []).map((h) => `
      <div class="row" style="justify-content:space-between;padding:6px 8px;border-bottom:1px solid var(--border-hairline);">
        <span><strong>${esc(h.marker)}</strong> · ${esc(h.status)} · ${esc(h.package)} ${h.verification_origin ? `(${esc(h.verification_origin)})` : ''} ${h.latency_ms != null ? `(${h.latency_ms} ms)` : ''}</span>
        <a class="btn btn-sm" href="/api/mobile/reports/${encodeURIComponent(h.id)}" target="_blank" rel="noopener">JSON report</a>
      </div>`).join('') || '<p class="muted-note">No mobile notification runs recorded yet.</p>';
  }

  // Companion handlers
  $('comp-refresh').onclick = safeComp(refresh);
  $('comp-register').onclick = safeComp(async () => {
    const res = await api('mobile/companion/devices', 'POST', {
      name: $('comp-name').value.trim(),
      expected_marker: $('comp-marker').value.trim(),
      public_key_pem: $('comp-pubkey').value.trim(),
    });
    $('comp-name').value = '';
    $('comp-pubkey').value = '';
    const box = $('comp-token-once');
    box.textContent = `Registered Device ID (enter in Companion APK): ${res.device.id}\nOptional Live Mode one-time token (never shown again): ${res.one_time_token}`;
    box.hidden = false;
    sayComp(`Registered companion device "${res.device.name}".`);
    await refresh();
  });

  $('comp-gen-qr').onclick = safeComp(async () => {
    const ch = await api('mobile/companion/challenges', 'POST', {
      run_id: runId || undefined,
      device_id: $('comp-ch-device').value || undefined,
      source_package: $('comp-ch-pkg').value.trim() || 'com.google.android.gm',
      marker: $('comp-ch-marker').value.trim() || undefined,
      timeout_seconds: Number($('comp-ch-timeout').value) || 120,
      ttl_seconds: 600,
    });
    $('comp-ch-marker').value = ch.marker;
    renderChallenge(ch);
    sayComp(`Offline challenge QR generated for ${ch.marker}. Scan in AEROTEST Companion APK.`);
  });

  $('comp-copy-ch').onclick = safeComp(async () => {
    if (!activeChallenge) return;
    await navigator.clipboard.writeText(JSON.stringify(activeChallenge.qr_payload));
    sayComp('Challenge JSON copied to clipboard (manual fallback if phone camera is unavailable).');
  });

  $('comp-prep-gmail').onclick = safeComp(async () => {
    if (!activeChallenge) return;
    window.dispatchEvent(new CustomEvent('aerotest:prepare-android-mail', {
      detail: { marker: activeChallenge.marker, challengeId: activeChallenge.id, testId: activeChallenge.test_id },
    }));
    await api(`mobile/companion/challenges/${encodeURIComponent(activeChallenge.id)}/mark-email-sent`, 'POST', {}).catch(() => {});
    $('personal-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    sayComp(`Prepared Gmail synthetic notification email above for ${activeChallenge.marker}. Confirm recipient and send once.`);
  });

  $('comp-import-file').onclick = safeComp(async () => {
    const file = $('comp-ev-file').files?.[0];
    if (!file) return sayComp('Select an exported aerotest-evidence-*.json file first.');
    const fd = new FormData();
    fd.append('file', file);
    const res = await api('mobile/companion/evidence/import', 'POST', fd);
    $('comp-ev-file').value = '';
    $('comp-import-out').textContent = JSON.stringify(res, null, 2);
    $('comp-import-out').hidden = false;
    sayComp(`Accepted ${res.verification_origin_label}: ${res.test_id} (${res.status}).`);
    await refresh();
  });

  $('comp-import-text').onclick = safeComp(async () => {
    const raw = $('comp-ev-json').value.trim();
    if (!raw) return sayComp('Paste exported evidence JSON first.');
    let parsed;
    try { parsed = JSON.parse(raw); } catch { return sayComp('Invalid JSON syntax.'); }
    const res = await api('mobile/companion/evidence/import', 'POST', parsed);
    $('comp-ev-json').value = '';
    $('comp-import-out').textContent = JSON.stringify(res, null, 2);
    $('comp-import-out').hidden = false;
    sayComp(`Accepted ${res.verification_origin_label}: ${res.test_id} (${res.status}).`);
    await refresh();
  });

  // Wireless ADB handlers
  $('mob-register').onclick = safe(async () => {
    await api('mobile/devices', 'POST', { name: $('mob-name').value.trim(), host: $('mob-host').value.trim(), port: Number($('mob-port').value), default_package: $('mob-pkg').value.trim() });
    $('mob-name').value = '';
    say('Device registered. Pair over Android 11+ Wireless Debugging or click Connect.');
    await refresh();
  });
  $('mob-refresh').onclick = safe(refresh);
  const clearPair = () => {
    $('mob-pair-code').value = '';
    $('mob-pair-port').value = '';
  };
  $('mob-pair-device').onchange = clearPair;
  $('mob-find-port').onclick = safe(async () => {
    const id = $('mob-pair-device').value;
    if (!id) return say('Register and select the phone first.');
    clearPair();
    const result = await api(`mobile/devices/${id}/pairing-port`);
    if (!panel.isConnected || $('mob-pair-device').value !== id || $('mob-pair-port').value) return;
    $('mob-pair-port').value = result.port || '';
    say(result.port ? 'Confirm the port matches the open pairing dialog, then enter its code.'
      : 'No unique pairing port found. Enter the port and code from the open Pair device with pairing code dialog.');
  });
  $('mob-do-pair').onclick = safe(async () => {
    const id = $('mob-pair-device').value;
    const code = $('mob-pair-code').value;
    const port = Number($('mob-pair-port').value);
    clearPair();
    if (!id || !Number.isInteger(port) || port < 1024 || port > 65535 || !/^[0-9]{6}$/.test(code))
      return say('Select a phone and enter the pairing dialog port and six-digit code.');
    const button = $('mob-do-pair');
    button.disabled = true;
    try {
      await api(`mobile/devices/${id}/pair`, 'POST', { pair_port: port, pairing_code: code });
    } catch (error) {
      if (/protocol fault/i.test(error.message))
        return say('ADB lost the pairing response. Check Paired devices. If this PC appears, use Reconnect. Otherwise reopen the pairing dialog and use its new port and code.');
      throw error;
    } finally {
      button.disabled = false;
    }
    say('Paired wirelessly! Now enter the main 5-digit Wireless Debugging Connect port and click Connect.');
    await refresh();
  });

  $('mob-shot').onclick = safe(async () => capture());
  $('mob-screen-img').onclick = safe(async (e) => {
    const img = $('mob-screen-img');
    if (!img.naturalWidth) return;
    const rect = img.getBoundingClientRect();
    const x = Math.round(((e.clientX - rect.left) / rect.width) * img.naturalWidth);
    const y = Math.round(((e.clientY - rect.top) / rect.height) * img.naturalHeight);
    await api('mobile/studio/action', 'POST', { action: 'tap', x, y });
    setTimeout(capture, 400);
  });
  $('mob-hierarchy').onclick = safe(async () => {
    const data = await api('mobile/studio/hierarchy');
    $('mob-locators').textContent = JSON.stringify(data, null, 2);
  });
  $('mobile-studio-panel').querySelectorAll('[data-mob-key]').forEach((b) => { b.onclick = safe(async () => { await api('mobile/studio/action', 'POST', { action: 'key', key: b.dataset.mobKey }); setTimeout(capture, 400); }); });
  $('mobile-studio-panel').querySelectorAll('[data-mob-scroll]').forEach((b) => { b.onclick = safe(async () => { await api('mobile/studio/action', 'POST', { action: 'scroll', direction: b.dataset.mobScroll }); setTimeout(capture, 400); }); });
  $('mob-notif-shade').onclick = safe(async () => { await api('mobile/studio/action', 'POST', { action: 'open_notifications' }); setTimeout(capture, 500); });
  $('mob-set-ori').onclick = safe(async () => { await api('mobile/studio/action', 'POST', { action: 'orientation', orientation: $('mob-ori').value }); setTimeout(capture, 500); });
  $('mob-send-text').onclick = safe(async () => { await api('mobile/studio/action', 'POST', { action: 'text', text: $('mob-text-in').value }); $('mob-text-in').value = ''; setTimeout(capture, 400); });
  $('mob-launch').onclick = safe(async () => { await api('mobile/studio/action', 'POST', { action: 'launch_app', package: $('mob-launch-pkg').value.trim() }); setTimeout(capture, 700); });
  $('mob-stop').onclick = safe(async () => { await api('mobile/studio/action', 'POST', { action: 'stop' }); say('Stop signal sent.'); });
  $('mob-gen-marker').onclick = () => { $('mob-ver-marker').value = 'AEROTEST-SYNC-' + Math.random().toString(16).slice(2, 10).toUpperCase(); };
  $('mob-verify-notif').onclick = safe(async () => {
    const res = await api('mobile/notifications/verify', 'POST', {
      package: $('mob-ver-pkg').value.trim(),
      correlation_id: $('mob-ver-marker').value.trim(),
      action: $('mob-ver-action').value,
      timeout: Number($('mob-ver-timeout').value),
    });
    $('mob-verify-out').textContent = JSON.stringify(res, null, 2);
    await refresh();
  });

  await refresh();
}
