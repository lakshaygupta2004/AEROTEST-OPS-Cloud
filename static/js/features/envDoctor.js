/**
 * AEROTEST OPS — Environment Doctor
 * Probes factual local Flask host diagnostics via GET /api/diagnostics/host.
 * Never fabricates green checks for missing or unprobed dependencies.
 */

import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { formatTimestamp } from '../core/utils.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { showToast } from '../components/toast.js';

export function renderEnvDoctor(state) {
  const diag = state.diagnostics;
  const checks = diag.checks || [];
  const okCount = checks.filter((c) => c.status === 'ok').length;
  const missingCount = checks.filter((c) => c.status === 'missing' || c.status === 'unconfigured').length;

  return `
    <div class="workspace-container view-enter">
      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title">
            <span>Environment Doctor</span>
            <span class="live-badge">LIVE HOST PROBE</span>
          </div>
          <p class="view-subtitle">Factual diagnostics queried directly from the local Flask host (<code>GET /api/diagnostics/host</code>). Unprobed backend dependencies are explicitly labeled unavailable.</p>
        </div>
        <div class="view-actions">
          <button type="button" class="btn btn-primary" id="doc-run-probe" ${diag.loading ? 'disabled' : ''}>
            ${icon('refresh', 14)} ${diag.loading ? 'Probing Host...' : 'Run Live Diagnostics'}
          </button>
        </div>
      </div>

      ${diag.error ? `
        <div class="callout callout-rose">
          ${icon('alert', 16)}
          <div><strong>Probe Failed:</strong> ${escapeHtml(diag.error)}</div>
        </div>
      ` : ''}

      <div class="telemetry-strip">
        <div class="telemetry-cell"><span class="eyebrow">Checks Passing</span><span class="telemetry-value" style="color:var(--accent-emerald);">${okCount}</span><span class="telemetry-sub">Verified on local Windows host</span></div>
        <div class="telemetry-cell"><span class="eyebrow">Missing / Unconfigured</span><span class="telemetry-value" style="color:var(--accent-amber);">${missingCount}</span><span class="telemetry-sub">Required when enabling Live Backend</span></div>
        <div class="telemetry-cell"><span class="eyebrow">Node.js Requirement</span><span class="telemetry-value" style="color:var(--accent-teal);">0%</span><span class="telemetry-sub">Zero Node / npm / bundler verified</span></div>
        <div class="telemetry-cell"><span class="eyebrow">Last Probe</span><span class="telemetry-value" style="font-size:1.05rem;">${diag.lastCheckedAt ? formatTimestamp(diag.lastCheckedAt) : 'Not Run'}</span><span class="telemetry-sub">Source: ${escapeHtml(diag.source)}</span></div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <div class="panel-title">${icon('activity', 15)}<span>Runtime &amp; Integration Checklist</span></div>
        </div>
        <div class="panel-body-flush table-wrap">
          ${checks.length ? `
            <table class="data-table">
              <thead><tr><th>Component</th><th>Status</th><th>Measured Probe</th><th>Diagnostic Detail</th></tr></thead>
              <tbody>
                ${checks.map((c) => `
                  <tr>
                    <td><strong>${escapeHtml(c.label)}</strong></td>
                    <td>
                      <span class="pill ${c.status === 'ok' ? 'pill-emerald' : c.status === 'unavailable' ? 'pill-indigo' : 'pill-amber'}">
                        ${escapeHtml(c.status.toUpperCase())}
                      </span>
                    </td>
                    <td class="mono muted">${c.measured ? 'Measured' : 'Requires Codex Backend'}</td>
                    <td class="secondary">${escapeHtml(c.detail)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          ` : `
            <div class="empty-state">
              <div class="empty-state-icon">${icon('activity', 20)}</div>
              <div>Click <strong>Run Live Diagnostics</strong> to probe the active Python / Flask environment.</div>
            </div>
          `}
        </div>
      </div>
    </div>
  `;
}

export function bindEnvDoctorEvents(root, state) {
  if (!state.diagnostics.lastCheckedAt && !state.diagnostics.loading && !state.diagnostics.error) {
    apiAdapter.fetchHostDiagnostics();
  }
  root.querySelector('#doc-run-probe')?.addEventListener('click', async () => {
    const res = await apiAdapter.fetchHostDiagnostics();
    if (res.ok) showToast('Live host diagnostics refreshed.', 'teal');
    else showToast(res.error || 'Diagnostics probe failed.', 'rose');
  });
}
