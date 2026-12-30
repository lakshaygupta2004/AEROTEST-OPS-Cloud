/**
 * AEROTEST OPS — Dedicated Token Analyzer & AI Cost Intelligence
 * Distinguishes Measured Backend usage vs Estimated Demonstration usage vs Unavailable.
 */

import { store } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { formatNumber, formatCurrency } from '../core/utils.js';
import { renderBarChart, renderTrendChart, renderHorizontalBars } from '../visualizations/charts.js';
import { showToast } from '../components/toast.js';

export function renderTokenAnalyzer(state) {
  const tk = state.tokens;
  const isLiveUnmeasured = state.serviceMode === 'live' && tk.measuredMode !== 'measured_backend';
  const budgetPct = Math.min(100, Math.round((tk.totalTokens / Math.max(1, tk.budgetLimit)) * 100));
  const overWarning = budgetPct >= 75;

  const agentBars = tk.byAgent.map((a) => ({
    label: a.label,
    shortLabel: a.label.split(' ')[0],
    value: a.input + a.output,
    displayValue: formatNumber(a.input + a.output),
    color: 'var(--accent-indigo)',
  }));

  const suiteBars = tk.bySuite.map((s) => ({
    label: s.suite,
    value: s.tokens,
    displayValue: `${formatNumber(s.tokens)} tok`,
    color: 'var(--accent-teal)',
  }));

  const trendPoints = tk.historicalTrend.map((h) => ({
    label: h.run,
    value: h.tokens,
    displayValue: `${(h.tokens / 1000).toFixed(1)}k`,
  }));

  return `
    <div class="workspace-container view-enter">
      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title">
            <span>Token Analyzer &amp; AI Cost Intelligence</span>
            <span class="pill ${tk.measuredMode === 'measured_backend' ? 'pill-emerald' : 'pill-amber'}">
              ${tk.measuredMode === 'measured_backend' ? 'MEASURED USAGE' : 'ESTIMATED DEMO USAGE'}
            </span>
          </div>
          <p class="view-subtitle">Granular visibility into input/output tokens, per-agent spend, models, retries, AI Repair, Helpdesk, and token budgets.</p>
        </div>
        <div class="view-actions">
          <label style="display:flex;align-items:center;gap:6px;font-size:var(--text-xs);">
            <span class="muted">Budget Cap:</span>
            <input id="tk-budget-input" class="input mono" type="number" step="5000" min="5000" value="${tk.budgetLimit}" style="width:110px;height:32px;"/>
          </label>
        </div>
      </div>

      ${isLiveUnmeasured ? `
        <div class="callout callout-amber">
          ${icon('alert', 16)}
          <div><strong>Live Usage Data Unavailable:</strong> In Live API mode, measured OpenAI token usage is populated once Codex backend reports <code>tokens.updated</code> events.</div>
        </div>
      ` : ''}

      <!-- Budget Utilization Callout -->
      <div class="panel" style="padding:14px 16px;gap:8px;${overWarning ? 'border-color:var(--accent-amber-border);' : ''}">
        <div style="display:flex;justify-content:space-between;align-items:center;font-size:var(--text-xs);">
          <strong>Run Token Budget Consumption ${overWarning ? '· Approaching Threshold' : ''}</strong>
          <span class="mono tabular">${formatNumber(tk.totalTokens)} / ${formatNumber(tk.budgetLimit)} tokens (${budgetPct}%)</span>
        </div>
        <div class="progress-track" style="height:8px;">
          <div class="progress-fill ${budgetPct >= 90 ? 'rose' : budgetPct >= 75 ? 'amber' : ''}" style="width:${budgetPct}%;"></div>
        </div>
      </div>

      <!-- KPI Strip -->
      <div class="telemetry-strip">
        <div class="telemetry-cell"><span class="eyebrow">Input Tokens</span><span class="telemetry-value">${formatNumber(tk.inputTokens)}</span><span class="telemetry-sub">Prompt + context payloads</span></div>
        <div class="telemetry-cell"><span class="eyebrow">Output Tokens</span><span class="telemetry-value">${formatNumber(tk.outputTokens)}</span><span class="telemetry-sub">Structured docs &amp; code</span></div>
        <div class="telemetry-cell"><span class="eyebrow">Total Tokens</span><span class="telemetry-value">${formatNumber(tk.totalTokens)}</span><span class="telemetry-sub">${tk.isDemo ? 'Estimated demo telemetry' : 'Measured backend'}</span></div>
        <div class="telemetry-cell"><span class="eyebrow">Estimated Cost</span><span class="telemetry-value">${formatCurrency(tk.estimatedCostUsd)}</span><span class="telemetry-sub">Blended OpenAI tier estimate</span></div>
        <div class="telemetry-cell"><span class="eyebrow">Retry / Repair / Helpdesk</span><span class="telemetry-value" style="font-size:1.05rem;">${formatNumber(tk.byCategory.retryTokens)} / ${formatNumber(tk.byCategory.repairTokens)} / ${formatNumber(tk.byCategory.helpdeskTokens)}</span><span class="telemetry-sub">Auxiliary intelligence spend</span></div>
      </div>

      <div class="grid-2">
        <div class="panel">
          <div class="panel-header"><div class="panel-title">Per-Agent Token Consumption</div></div>
          <div class="panel-body">${renderBarChart({ items: agentBars })}</div>
        </div>

        <div class="panel">
          <div class="panel-header"><div class="panel-title">Historical Run Token Trend (DEMO)</div></div>
          <div class="panel-body">${renderTrendChart({ points: trendPoints, color: 'var(--accent-indigo)' })}</div>
        </div>

        <div class="panel">
          <div class="panel-header"><div class="panel-title">Per-Model Usage &amp; Estimated Cost</div></div>
          <div class="panel-body-flush">
            <table class="data-table">
              <thead><tr><th>Model</th><th>Input</th><th>Output</th><th>Total</th><th>Est. Cost</th></tr></thead>
              <tbody>
                ${tk.byModel.map((m) => `
                  <tr>
                    <td class="mono"><strong>${escapeHtml(m.model)}</strong></td>
                    <td class="mono tabular">${formatNumber(m.input)}</td>
                    <td class="mono tabular">${formatNumber(m.output)}</td>
                    <td class="mono tabular"><strong>${formatNumber(m.input + m.output)}</strong></td>
                    <td class="mono tabular">${formatCurrency(m.costUsd)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>

        <div class="panel">
          <div class="panel-header"><div class="panel-title">Testing Suite &amp; Per-Conversation Copilot Usage</div></div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:16px;">
            ${renderHorizontalBars(suiteBars)}
            <div>
              <div class="eyebrow" style="margin-bottom:6px;">Copilot Per-Conversation Spend</div>
              ${renderHorizontalBars(state.copilot.conversations.map((c) => ({
                label: c.title,
                value: c.tokensUsed || 0,
                displayValue: `${formatNumber(c.tokensUsed || 0)} tok`,
                color: 'var(--accent-indigo)',
              })))}
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
}

export function bindTokenAnalyzerEvents(root) {
  root.querySelector('#tk-budget-input')?.addEventListener('change', (e) => {
    const val = Math.max(5000, Number(e.target.value) || 50000);
    store.setState((s) => ({ ...s, tokens: { ...s.tokens, budgetLimit: val } }));
    showToast(`Token budget updated to ${formatNumber(val)}.`, 'teal');
  });
}
