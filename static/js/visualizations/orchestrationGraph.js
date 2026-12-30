/**
 * AEROTEST OPS — Interactive Zoomable/Pannable 6-Agent Orchestration Graph
 * Workflow: A01 -> A02 -> Gate 1 -> A03 -> Gate 2 -> A04 -> A05 -> A06
 * State-driven animations only (no fictional idle movement in live mode).
 */

import { escapeHtml } from '../core/sanitize.js';
import { formatDuration, formatNumber } from '../core/utils.js';

const NODE_LAYOUT = [
  { id: 'agent01', kind: 'agent', code: 'A01', title: 'Story Intelligence', x: 24, y: 122, w: 162, h: 100, artifact: 'User Story & ACs' },
  { id: 'agent02', kind: 'agent', code: 'A02', title: 'Test Design', x: 246, y: 122, w: 162, h: 100, artifact: 'Req / Scn / TCs' },
  { id: 'gate1', kind: 'gate', code: 'GATE 1', title: 'Doc Approval', x: 468, y: 128, w: 124, h: 88, artifact: 'Human Sign-off' },
  { id: 'agent03', kind: 'agent', code: 'A03', title: 'Automation Eng', x: 652, y: 122, w: 162, h: 100, artifact: 'Playwright / Java' },
  { id: 'gate2', kind: 'gate', code: 'GATE 2', title: 'Code Approval', x: 874, y: 128, w: 124, h: 88, artifact: 'Human Sign-off' },
  { id: 'agent04', kind: 'agent', code: 'A04', title: 'Test Execution', x: 1058, y: 122, w: 162, h: 100, artifact: 'Evidence & Logs' },
  { id: 'agent05', kind: 'agent', code: 'A05', title: 'Reporting', x: 1284, y: 44, w: 162, h: 98, artifact: 'Log / Extent / Allure' },
  { id: 'agent06', kind: 'agent', code: 'A06', title: 'BugHunter', x: 1284, y: 198, w: 162, h: 98, artifact: 'Defects & Jira' },
];

const EDGES = [
  { from: 'agent01', to: 'agent02', label: 'Story' },
  { from: 'agent02', to: 'gate1', label: 'Docs' },
  { from: 'gate1', to: 'agent03', label: 'Approved' },
  { from: 'agent03', to: 'gate2', label: 'Scripts' },
  { from: 'gate2', to: 'agent04', label: 'Approved' },
  { from: 'agent04', to: 'agent05', label: 'Results' },
  { from: 'agent04', to: 'agent06', label: 'Findings' },
  { from: 'agent05', to: 'agent06', label: 'Metrics' },
];

function statusColor(status) {
  switch (status) {
    case 'completed':
    case 'approved':
      return 'var(--accent-emerald)';
    case 'running':
      return 'var(--accent-teal)';
    case 'pending':
    case 'awaiting_approval':
    case 'outdated':
      return 'var(--accent-amber)';
    case 'failed':
    case 'rejected':
    case 'cancelled':
      return 'var(--accent-rose)';
    default:
      return 'var(--text-muted)';
  }
}

export function renderOrchestrationGraphSvg(state, { zoom = 1, panX = 0, panY = 0 } = {}) {
  const selectedId = state.ui.selectedGraphNode || 'agent01';

  const getStatus = (node) => {
    if (node.id === 'gate1') return state.approvals.documents.status;
    if (node.id === 'gate2') return state.approvals.automation.status;
    return state.agents[node.id]?.status || 'idle';
  };

  const nodeMap = Object.fromEntries(NODE_LAYOUT.map((n) => [n.id, n]));

  const edgesMarkup = EDGES.map((edge) => {
    const a = nodeMap[edge.from];
    const b = nodeMap[edge.to];
    const x1 = a.x + a.w;
    const y1 = a.y + a.h / 2;
    const x2 = b.x;
    const y2 = b.y + b.h / 2;
    const midX = (x1 + x2) / 2;
    const pathD = edge.from === 'agent05' && edge.to === 'agent06'
      ? `M ${a.x + a.w / 2} ${a.y + a.h} L ${b.x + b.w / 2} ${b.y}`
      : `M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`;

    const fromStatus = getStatus(a);
    const toStatus = getStatus(b);
    const isFlowing = toStatus === 'running' || fromStatus === 'running';
    const isDone = (fromStatus === 'completed' || fromStatus === 'approved') && (toStatus === 'completed' || toStatus === 'approved' || toStatus === 'running');
    const stroke = isFlowing ? 'var(--accent-teal)' : isDone ? 'var(--accent-emerald)' : 'var(--border-strong)';

    const midY = (y1 + y2) / 2;
    const labelW = Math.max(44, edge.label.length * 6.2 + 10);
    return `
      <path d="${pathD}" fill="none" stroke="${stroke}" stroke-width="${isFlowing ? 2.4 : 1.7}" class="${isFlowing ? 'edge-flowing' : ''}" opacity="${isDone || isFlowing ? 0.92 : 0.45}"/>
      ${edge.from !== 'agent05' ? `
        <rect x="${midX - labelW / 2}" y="${midY - 19}" width="${labelW}" height="15" rx="4" fill="var(--bg-code)" stroke="var(--border-hairline)" stroke-width="0.8"/>
        <text x="${midX}" y="${midY - 8.5}" text-anchor="middle" fill="var(--text-secondary)" font-size="9" font-family="var(--font-mono)">${escapeHtml(edge.label)}</text>
      ` : ''}
    `;
  }).join('');

  const nodesMarkup = NODE_LAYOUT.map((node) => {
    const status = getStatus(node);
    const color = statusColor(status);
    const isSelected = selectedId === node.id;
    const agent = state.agents[node.id];
    const isGate = node.kind === 'gate';
    const revText = node.id === 'gate1'
      ? `Rev ${state.documents.revision}`
      : node.id === 'gate2'
        ? `Rev ${state.automation.revision}`
        : `${formatNumber(agent?.tokens || 0)} tok · ${formatDuration(agent?.durationMs || 0)}`;

    const borderStroke = isSelected ? 'var(--accent-teal)' : color;
    const fillBg = isGate ? 'var(--bg-elevated)' : 'var(--bg-surface)';

    return `
      <g class="graph-node-card" data-graph-node="${node.id}" role="button" tabindex="0" aria-label="${escapeHtml(node.code)} ${escapeHtml(node.title)} status ${escapeHtml(status)}">
        <rect x="${node.x}" y="${node.y}" width="${node.w}" height="${node.h}" rx="${isGate ? 12 : 10}"
              fill="${fillBg}" stroke="${borderStroke}" stroke-width="${isSelected ? 2.2 : 1.3}" />
        <!-- Top accent bar -->
        <rect x="${node.x}" y="${node.y}" width="${node.w}" height="4" rx="2" fill="${color}" opacity="0.9"/>
        <text x="${node.x + 12}" y="${node.y + 22}" fill="${color}" font-size="10" font-weight="700" font-family="var(--font-mono)">${escapeHtml(node.code)}</text>
        <text x="${node.x + node.w - 10}" y="${node.y + 22}" text-anchor="end" fill="${color}" font-size="9" font-weight="700" font-family="var(--font-mono)">${escapeHtml(status.toUpperCase().replace('_', ' '))}</text>
        <text x="${node.x + 12}" y="${node.y + 42}" fill="var(--text-primary)" font-size="12.5" font-weight="650" font-family="var(--font-display)">${escapeHtml(node.title)}</text>
        <text x="${node.x + 12}" y="${node.y + 59}" fill="var(--text-muted)" font-size="10" font-family="var(--font-sans)">${escapeHtml(node.artifact)}</text>
        ${!isGate ? `
          <rect x="${node.x + 12}" y="${node.y + 68}" width="${node.w - 24}" height="4" rx="2" fill="var(--bg-active)"/>
          <rect x="${node.x + 12}" y="${node.y + 68}" width="${Math.max(0, Math.min(100, agent?.progress || 0)) / 100 * (node.w - 24)}" height="4" rx="2" fill="${color}"/>
          <text x="${node.x + 12}" y="${node.y + 88}" fill="var(--text-secondary)" font-size="9.5" font-family="var(--font-mono)">${escapeHtml(revText)}</text>
        ` : `
          <text x="${node.x + 12}" y="${node.y + 76}" fill="var(--accent-amber)" font-size="10" font-weight="600" font-family="var(--font-mono)">${escapeHtml(revText)}</text>
        `}
      </g>
    `;
  }).join('');

  return `
    <svg class="orchestrator-viewport" viewBox="0 0 1470 340" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Six-agent orchestration pipeline graph">
      <g transform="translate(${panX}, ${panY}) scale(${zoom})">
        ${edgesMarkup}
        ${nodesMarkup}
      </g>
    </svg>
  `;
}
