/**
 * AEROTEST OPS — Interactive 7-Stage Traceability Explorer
 * User Story -> Requirement -> Scenario -> Test Case -> Automation -> Execution Result -> Defect
 */

import { store } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';

function buildTraceGraph(state) {
  const story = state.storyInput.generatedStory;
  const reqs = state.documents.requirements;
  const scenarios = state.documents.scenarios;
  const tcs = state.documents.testCases;
  const files = state.automation.files.filter((f) => f.engine === state.automation.engine);
  const results = state.execution.attempts[0]?.results || [];
  const defects = state.defects;

  const nodes = [];
  const edges = [];

  nodes.push({ id: story.id, col: 0, kind: 'User Story', title: story.title, meta: story.key });
  reqs.forEach((r) => {
    nodes.push({ id: r.id, col: 1, kind: 'Requirement', title: r.title, meta: `${r.priority} · ${r.status}` });
    edges.push([story.id, r.id]);
  });
  scenarios.forEach((sc) => {
    nodes.push({ id: sc.id, col: 2, kind: 'Scenario', title: sc.title, meta: `${sc.technique} · ${sc.suite}` });
    edges.push([sc.reqId, sc.id]);
  });
  tcs.forEach((tc) => {
    nodes.push({ id: tc.id, col: 3, kind: 'Test Case', title: tc.title, meta: `${tc.priority}/${tc.severity} · ${tc.technique}` });
    edges.push([tc.scenarioId, tc.id]);
  });
  files.forEach((f) => {
    nodes.push({ id: f.id, col: 4, kind: 'Automation', title: f.path, meta: `Rev ${f.revision} · ${f.status}` });
    (f.linkedTestCases || []).forEach((tcId) => edges.push([tcId, f.id]));
  });
  results.forEach((res) => {
    const resId = `RES-${res.testId}`;
    nodes.push({ id: resId, col: 5, kind: 'Execution', title: `${res.testId}: ${res.status.toUpperCase()}`, meta: res.negativeExpectedPass ? 'Negative PASS' : `${(res.durationMs / 1000).toFixed(2)}s`, status: res.status });
    edges.push([res.testId, resId]);
    files.forEach((f) => {
      if ((f.linkedTestCases || []).includes(res.testId)) edges.push([f.id, resId]);
    });
  });
  defects.forEach((d) => {
    nodes.push({ id: d.id, col: 6, kind: 'Defect', title: d.title, meta: `${d.classification} · ${d.severity}` });
    edges.push([`RES-${d.testId}`, d.id]);
    edges.push([d.testId, d.id]);
  });

  return { nodes, edges };
}

function getConnectedSet(selectedId, edges) {
  const linked = new Set([selectedId]);
  // Traverse undirected neighbors transitively in two passes for clean lineage highlight
  let changed = true;
  let hops = 0;
  while (changed && hops < 6) {
    changed = false;
    hops += 1;
    edges.forEach(([a, b]) => {
      if (linked.has(a) && !linked.has(b)) { linked.add(b); changed = true; }
      if (linked.has(b) && !linked.has(a)) { linked.add(a); changed = true; }
    });
  }
  return linked;
}

export function renderTraceability(state) {
  const { nodes, edges } = buildTraceGraph(state);
  const selectedId = state.ui.traceSelectedNodeId || state.storyInput.generatedStory.id;
  const connected = getConnectedSet(selectedId, edges);
  const selectedNode = nodes.find((n) => n.id === selectedId) || nodes[0];

  const colHeaders = ['1. User Story', '2. Requirements', '3. Scenarios', '4. Test Cases', '5. Automation', '6. Exec Results', '7. Defects'];

  return `
    <div class="workspace-container view-enter">
      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title">
            <span>Traceability Explorer</span>
            <span class="pill pill-teal">${connected.size} Linked Artifacts Highlighted</span>
          </div>
          <p class="view-subtitle">Click any artifact across the 7 lifecycle stages to inspect its complete upstream and downstream lineage.</p>
        </div>
      </div>

      ${selectedNode ? `
        <div class="callout callout-teal" style="justify-content:space-between;align-items:center;flex-wrap:wrap;">
          <div>
            <span class="pill pill-teal mono">${escapeHtml(selectedNode.id)}</span>
            <strong style="margin-left:8px;">${escapeHtml(selectedNode.kind)}:</strong> ${escapeHtml(selectedNode.title)}
            <span class="muted" style="margin-left:8px;">(${escapeHtml(selectedNode.meta)})</span>
          </div>
          <span class="mono muted" style="font-size:11px;">Connected chain: ${[...connected].join(' → ')}</span>
        </div>
      ` : ''}

      <div class="trace-columns">
        ${colHeaders.map((hdr, colIdx) => {
          const colNodes = nodes.filter((n) => n.col === colIdx);
          return `
            <div class="trace-col">
              <div class="eyebrow" style="padding:2px 4px 6px;border-bottom:1px solid var(--border-hairline);">${hdr} (${colNodes.length})</div>
              ${colNodes.map((n) => {
                const isSel = n.id === selectedId;
                const isLink = !isSel && connected.has(n.id);
                const isDim = !connected.has(n.id);
                return `
                  <button type="button" class="trace-node ${isSel ? 'is-selected' : isLink ? 'is-linked' : isDim ? 'is-dimmed' : ''}" data-trace-id="${escapeHtml(n.id)}">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;">
                      <strong class="mono">${escapeHtml(n.id)}</strong>
                      ${n.status ? `<span class="pill ${n.status === 'passed' ? 'pill-emerald' : n.status === 'failed' ? 'pill-rose' : 'pill-amber'}" style="font-size:9px;padding:0 5px;">${escapeHtml(n.status)}</span>` : ''}
                    </div>
                    <span style="line-height:1.35;">${escapeHtml(n.title.slice(0, 62))}${n.title.length > 62 ? '…' : ''}</span>
                    <span class="muted" style="font-size:10px;">${escapeHtml(n.meta)}</span>
                  </button>
                `;
              }).join('')}
            </div>
          `;
        }).join('')}
      </div>
    </div>
  `;
}

export function bindTraceabilityEvents(root) {
  root.querySelectorAll('[data-trace-id]').forEach((b) => {
    b.addEventListener('click', () => store.updateUi({ traceSelectedNodeId: b.dataset.traceId }));
  });
}
