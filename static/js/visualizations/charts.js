/**
 * AEROTEST OPS — Accessible SVG Data Visualizations
 * Zero external CDN dependencies, theme-aware, responsive, with clean legends and tooltips.
 */

import { escapeHtml } from '../core/sanitize.js';

export function renderDonutChart({ segments = [], centerLabel = '', centerSub = '', size = 164 }) {
  const total = segments.reduce((s, x) => s + (x.value || 0), 0);
  const r = 56;
  const cx = 82;
  const cy = 82;
  const circ = 2 * Math.PI * r;
  let offset = 0;

  const rings = total > 0
    ? segments.filter((s) => s.value > 0).map((seg) => {
        const frac = seg.value / total;
        const dash = frac * circ;
        const arc = `
          <circle cx="${cx}" cy="${cy}" r="${r}" fill="none"
            stroke="${seg.color}" stroke-width="15"
            stroke-dasharray="${dash.toFixed(2)} ${(circ - dash).toFixed(2)}"
            stroke-dashoffset="${(-offset).toFixed(2)}"
            transform="rotate(-90 ${cx} ${cy})">
            <title>${escapeHtml(seg.label)}: ${seg.value} (${Math.round(frac * 100)}%)</title>
          </circle>`;
        offset += dash;
        return arc;
      }).join('')
    : `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="var(--bg-active)" stroke-width="15"/>`;

  const legend = segments.map((s) => `
    <span class="legend-item">
      <span class="legend-swatch" style="background:${s.color};"></span>
      <span>${escapeHtml(s.label)}: <strong class="tabular">${s.value}</strong></span>
    </span>
  `).join('');

  return `
    <div style="display:flex;align-items:center;gap:18px;flex-wrap:wrap;">
      <svg width="${size}" height="${size}" viewBox="0 0 164 164" role="img" aria-label="${escapeHtml(centerLabel)} chart">
        <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="var(--bg-active)" stroke-width="15"/>
        ${rings}
        <text x="${cx}" y="${cy - 2}" text-anchor="middle" fill="var(--text-primary)" font-size="22" font-weight="700" font-family="var(--font-display)">${escapeHtml(centerLabel)}</text>
        <text x="${cx}" y="${cy + 15}" text-anchor="middle" fill="var(--text-muted)" font-size="10" font-family="var(--font-mono)">${escapeHtml(centerSub)}</text>
      </svg>
      <div style="display:flex;flex-direction:column;gap:7px;font-size:var(--text-xs);">
        ${legend}
      </div>
    </div>
  `;
}

export function renderBarChart({ items = [], height = 190, unit = '' }) {
  const maxVal = Math.max(1, ...items.map((i) => i.value || 0));
  const vbW = Math.max(360, items.length * 64);
  const vbH = height;
  const chartBottom = vbH - 34;
  const chartTop = 18;
  const chartH = chartBottom - chartTop;

  const bars = items.map((item, idx) => {
    const slotW = vbW / Math.max(1, items.length);
    const barW = Math.min(34, slotW * 0.56);
    const x = idx * slotW + (slotW - barW) / 2;
    const barH = Math.max(3, ((item.value || 0) / maxVal) * chartH);
    const y = chartBottom - barH;
    const color = item.color || 'var(--accent-teal)';
    return `
      <g>
        <rect x="${x}" y="${y}" width="${barW}" height="${barH}" rx="4" fill="${color}" opacity="0.88">
          <title>${escapeHtml(item.label)}: ${item.value}${escapeHtml(unit)}</title>
        </rect>
        <text x="${x + barW / 2}" y="${y - 5}" text-anchor="middle" fill="var(--text-secondary)" font-size="10" font-family="var(--font-mono)">${escapeHtml(item.displayValue ?? item.value)}</text>
        <text x="${x + barW / 2}" y="${vbH - 12}" text-anchor="middle" fill="var(--text-muted)" font-size="10" font-family="var(--font-sans)">${escapeHtml(item.shortLabel || item.label)}</text>
      </g>
    `;
  }).join('');

  return `
    <svg width="100%" height="${height}" viewBox="0 0 ${vbW} ${vbH}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Bar chart">
      <line x1="8" y1="${chartBottom}" x2="${vbW - 8}" y2="${chartBottom}" stroke="var(--border-subtle)" stroke-width="1"/>
      ${bars}
    </svg>
  `;
}

export function renderTrendChart({ points = [], height = 180, color = 'var(--accent-indigo)' }) {
  if (!points.length) return '<div class="muted" style="padding:20px;">No trend data reported.</div>';
  const maxVal = Math.max(1, ...points.map((p) => p.value || 0));
  const vbW = 460;
  const vbH = height;
  const padL = 22;
  const padR = 22;
  const top = 20;
  const bottom = vbH - 30;
  const spanX = vbW - padL - padR;
  const spanY = bottom - top;

  const coords = points.map((p, idx) => {
    const x = padL + (points.length === 1 ? spanX / 2 : (idx / (points.length - 1)) * spanX);
    const y = bottom - ((p.value || 0) / maxVal) * spanY;
    return { ...p, x, y };
  });

  const poly = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
  const area = `${padL},${bottom} ${poly} ${coords[coords.length - 1].x.toFixed(1)},${bottom}`;

  const dots = coords.map((c) => `
    <g>
      <circle cx="${c.x}" cy="${c.y}" r="4.2" fill="${color}" stroke="var(--bg-surface)" stroke-width="2">
        <title>${escapeHtml(c.label)}: ${escapeHtml(c.displayValue ?? c.value)}</title>
      </circle>
      <text x="${c.x}" y="${c.y - 9}" text-anchor="middle" fill="var(--text-secondary)" font-size="9.5" font-family="var(--font-mono)">${escapeHtml(c.displayValue ?? c.value)}</text>
      <text x="${c.x}" y="${vbH - 9}" text-anchor="middle" fill="var(--text-muted)" font-size="9.5" font-family="var(--font-mono)">${escapeHtml(c.label)}</text>
    </g>
  `).join('');

  return `
    <svg width="100%" height="${height}" viewBox="0 0 ${vbW} ${vbH}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Trend line chart">
      <polygon points="${area}" fill="${color}" opacity="0.14"/>
      <polyline points="${poly}" fill="none" stroke="${color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
      ${dots}
    </svg>
  `;
}

export function renderHorizontalBars(items = []) {
  const maxVal = Math.max(1, ...items.map((i) => i.value || 0));
  return `
    <div style="display:flex;flex-direction:column;gap:10px;">
      ${items.map((it) => {
        const pct = Math.min(100, Math.round(((it.value || 0) / maxVal) * 100));
        return `
          <div style="display:flex;flex-direction:column;gap:4px;">
            <div style="display:flex;justify-content:space-between;font-size:var(--text-xs);">
              <span>${escapeHtml(it.label)}</span>
              <span class="mono tabular secondary">${escapeHtml(it.displayValue ?? it.value)}</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill" style="width:${pct}%;background:${it.color || 'var(--accent-teal)'};"></div>
            </div>
          </div>
        `;
      }).join('')}
    </div>
  `;
}
