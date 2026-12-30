/**
 * AEROTEST OPS — Agent 01: Story Intelligence Workspace
 * Modes: Prompt Mode (primary prompt + optional URL + AI inference),
 *        Jira Mode (honest connection config + labeled DEMO stories + mandatory URL),
 *        Upload Mode (JSON/CSV/XLS/XLSX drag-and-drop import & validation).
 */

import { store, invalidateDownstream } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { validatePromptInput, resolveTargetWebsite } from '../core/validators.js';
import { PROMPT_EXAMPLES, DEMO_JIRA_PROJECTS, DEMO_JIRA_STORIES } from '../services/demoData.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { navigateTo } from '../core/router.js';
import { showToast } from '../components/toast.js';

export function renderAgent01(state) {
  const tab = state.ui.agent01Tab || 'prompt';
  const si = state.storyInput;
  const story = si.generatedStory;
  const agent = state.agents.agent01;

  const urlRes = resolveTargetWebsite(
    tab === 'prompt' ? si.promptText : '',
    tab === 'prompt' ? si.optionalUrl : si.jira.targetUrl,
    state.websites
  );
  const validation = validatePromptInput({
    promptText: tab === 'prompt' ? si.promptText : '',
    explicitUrl: tab === 'prompt' ? si.optionalUrl : si.jira.targetUrl,
    mode: tab,
    savedWebsites: state.websites,
  });

  return `
    <div class="workspace-container view-enter">
      <div class="guided-hint">
        ${icon('sparkles', 16)}
        <div>
          <strong>Step 1 of 6 — Story Intelligence:</strong> Describe what you want to test in plain English, pick a Jira story, or upload an existing requirements file. The Prompt Validator automatically guards against accidental passwords or API keys while you are in Agent 01.
        </div>
      </div>

      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title">
            <span>01 · Story Intelligence</span>
            <span class="pill ${agent.status === 'completed' ? 'pill-emerald' : agent.status === 'running' ? 'pill-teal' : 'pill-amber'}">${escapeHtml(agent.status.toUpperCase())}</span>
          </div>
          <p class="view-subtitle">Convert natural-language prompts, Jira stories, or uploaded specs into a verified user story and acceptance criteria.</p>
        </div>
        <div class="view-actions">
          <div class="tabs" role="tablist" aria-label="Story Input Mode">
            <button type="button" class="tab-btn ${tab === 'prompt' ? 'is-active' : ''}" data-a01-tab="prompt" role="tab" aria-selected="${tab === 'prompt'}">Prompt Mode</button>
            <button type="button" class="tab-btn ${tab === 'jira' ? 'is-active' : ''}" data-a01-tab="jira" role="tab" aria-selected="${tab === 'jira'}">Jira Mode</button>
            <button type="button" class="tab-btn ${tab === 'upload' ? 'is-active' : ''}" data-a01-tab="upload" role="tab" aria-selected="${tab === 'upload'}">Upload Mode</button>
          </div>
          <button type="button" class="btn btn-primary" id="a01-run-btn" ${agent.status === 'running' || (tab !== 'upload' && !validation.canProceed) ? 'disabled' : ''}>
            ${icon('play', 14)} ${agent.status === 'running' ? 'Analyzing...' : 'Generate User Story'}
          </button>
        </div>
      </div>

      <div class="split-asymmetric">
        <!-- Left: Primary Input Mode Panel -->
        <div class="panel">
          <div class="panel-header">
            <div class="panel-title">
              ${icon(tab === 'prompt' ? 'story' : tab === 'jira' ? 'globe' : 'upload', 15)}
              <span>${tab === 'prompt' ? 'Natural-Language Testing Prompt' : tab === 'jira' ? 'Jira User Story Integration' : 'Structured Document Import (JSON / CSV / XLS / XLSX)'}</span>
            </div>
            ${state.serviceMode === 'demo' ? '<span class="demo-badge">DEMO SERVICE</span>' : '<span class="live-badge">LIVE API</span>'}
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:14px;">
            ${tab === 'prompt' ? renderPromptMode(si, urlRes, state) : tab === 'jira' ? renderJiraMode(si, state) : renderUploadMode(si)}
          </div>
        </div>

        <!-- Right: Structured Editable User Story Output -->
        <div class="panel">
          <div class="panel-header">
            <div class="panel-title">
              ${icon('check', 15)}
              <span>Structured User Story</span>
              <span class="pill mono">${escapeHtml(story.id)}</span>
              ${story.isDemo ? '<span class="demo-badge">DEMO</span>' : ''}
            </div>
            <button type="button" class="btn btn-sm btn-primary" id="a01-proceed-a02">Proceed to Agent 02 &rarr;</button>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:12px;">
            ${si.stale ? `
              <div class="callout callout-amber" style="padding:9px 12px;">
                ${icon('alert', 15)}
                <div>
                  <strong>Story Out of Sync:</strong> ${escapeHtml(si.staleReason || 'Prompt or target website changed.')} Click <strong>Generate User Story</strong> to refresh Agent 01 and downstream artifacts.
                </div>
              </div>
            ` : ''}
            <div class="field">
              <label class="field-label" for="story-title-input">Story Title</label>
              <input id="story-title-input" class="input" type="text" value="${escapeHtml(story.title)}" />
            </div>
            <div class="grid-2">
              <div class="field">
                <label class="field-label" for="story-persona-input">Primary Persona</label>
                <input id="story-persona-input" class="input" type="text" value="${escapeHtml(story.persona)}" />
              </div>
              <div class="field">
                <label class="field-label" for="story-url-display">Confirmed Target URL</label>
                <input id="story-url-display" class="input mono" type="text" value="${escapeHtml(story.targetUrl)}" />
              </div>
            </div>
            <div class="field">
              <label class="field-label" for="story-narrative-input">User Story Narrative</label>
              <textarea id="story-narrative-input" class="textarea" style="min-height:84px;">${escapeHtml(story.narrative)}</textarea>
            </div>
            <div class="field">
              <div class="field-label">
                <span>Acceptance Criteria (${story.acceptanceCriteria.length})</span>
                <button type="button" class="btn btn-sm" id="a01-add-ac">${icon('plus', 12)} Add Criterion</button>
              </div>
              <div style="display:flex;flex-direction:column;gap:6px;">
                ${story.acceptanceCriteria.map((ac, idx) => `
                  <div style="display:flex;gap:6px;align-items:center;">
                    <input class="input" data-ac-idx="${idx}" type="text" value="${escapeHtml(ac)}" style="font-size:var(--text-xs);" />
                    <button type="button" class="btn btn-ghost btn-icon" data-del-ac="${idx}" aria-label="Remove criterion">${icon('x', 13)}</button>
                  </div>
                `).join('')}
              </div>
            </div>
            <div style="display:flex;justify-content:flex-end;gap:8px;">
              <button type="button" class="btn btn-sm" id="a01-save-story">${icon('check', 13)} Save Story Edits</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderPromptMode(si, urlRes, state) {
  return `
    <div style="display:flex;flex-direction:column;gap:6px;">
      <span class="eyebrow">Quick Prompt Presets (Click to Load)</span>
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        ${PROMPT_EXAMPLES.map((ex) => `
          <button type="button" class="btn btn-sm" data-prompt-example="${ex.id}">${escapeHtml(ex.title)}</button>
        `).join('')}
      </div>
    </div>

    <div class="field">
      <label class="field-label" for="a01-prompt-textarea">
        <span>Natural-Language Testing Instructions (Primary Input)</span>
        <span class="mono muted">${(si.promptText || '').length} chars</span>
      </label>
      <textarea id="a01-prompt-textarea" class="textarea" style="min-height:150px;" placeholder="Describe the user journey, validations, edge cases, and expected outcomes...">${escapeHtml(si.promptText)}</textarea>
    </div>

    <div class="field">
      <label class="field-label" for="a01-optional-url">
        <span>Optional Target URL (Secondary — auto-inferred if omitted)</span>
        <span class="muted">http:// or https://</span>
      </label>
      <input id="a01-optional-url" class="input mono" type="url" value="${escapeHtml(si.optionalUrl || '')}" placeholder="https://staging.example.com/checkout (optional)" />
    </div>

    <!-- Intelligent Website Identification & Target Confirmation -->
    <div class="callout ${urlRes.status === 'resolved' ? 'callout-teal' : urlRes.status === 'invalid' ? 'callout-rose' : 'callout-amber'}">
      ${icon(urlRes.status === 'resolved' ? 'globe' : 'alert', 16)}
      <div style="flex:1;display:flex;flex-direction:column;gap:6px;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
          <strong>${urlRes.status === 'resolved' ? `Resolved Target: ${escapeHtml(urlRes.label)}` : urlRes.status === 'invalid' ? 'Invalid URL Format' : 'Clarification Required: Target Website Unidentified'}</strong>
          ${urlRes.status === 'resolved' ? `<span class="pill pill-teal">${Math.round(urlRes.confidence * 100)}% match · ${escapeHtml(urlRes.source.replace(/_/g, ' '))}</span>` : ''}
        </div>
        ${urlRes.status === 'resolved' ? `
          <div class="mono" style="font-size:11.5px;">${escapeHtml(urlRes.url)}</div>
          <label class="checkbox-row">
            <input type="checkbox" id="a01-confirm-target" ${si.targetConfirmed ? 'checked' : ''} />
            <span>Confirm this resolved target URL for Agent 02–04 downstream artifacts</span>
          </label>
        ` : `
          <p class="secondary">Select a saved Website Profile below or enter an explicit URL above to disambiguate the application under test:</p>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            ${state.websites.map((w) => `
              <button type="button" class="btn btn-sm" data-pick-site-url="${escapeHtml(w.url)}">Use ${escapeHtml(w.name)} (${escapeHtml(w.environment)})</button>
            `).join('')}
          </div>
        `}
      </div>
    </div>
  `;
}

function renderJiraMode(si, state) {
  const jira = si.jira;
  const projectStories = DEMO_JIRA_STORIES.filter((s) => s.projectKey === jira.selectedProject);
  const selectedStory = DEMO_JIRA_STORIES.find((s) => s.key === jira.selectedStoryKey) || projectStories[0];

  return `
    <div class="callout callout-amber">
      ${icon('alert', 16)}
      <div style="flex:1;">
        <strong>Honest Integration Notice:</strong> Real Jira REST API connectivity requires Codex backend credentials on the server.
        ${state.serviceMode === 'demo' ? 'Below you can explore clearly labeled <strong>DEMO</strong> Jira stories without fabricating a live Jira login.' : 'Live Jira endpoints are currently stubbed (HTTP 501) until Codex backend is connected.'}
      </div>
    </div>

    <div class="grid-2">
      <div class="field">
        <label class="field-label" for="jira-base-url">Jira Base URL</label>
        <input id="jira-base-url" class="input mono" type="url" value="${escapeHtml(jira.baseUrl)}" />
      </div>
      <div class="field">
        <label class="field-label">Connection Status</label>
        <div style="display:flex;align-items:center;gap:8px;height:36px;">
          <span class="pill ${jira.connected ? 'pill-emerald' : 'pill-amber'}">${jira.connected ? 'CONNECTED (LIVE)' : 'NOT CONNECTED LIVE · DEMO CATALOG'}</span>
          <button type="button" class="btn btn-sm" id="jira-test-btn">${icon('refresh', 12)} Test Connection</button>
        </div>
      </div>
    </div>

    ${jira.lastError ? `
      <div class="callout callout-rose">
        ${icon('shieldAlert', 15)}
        <div><strong>Authentication / Backend Status:</strong> ${escapeHtml(jira.lastError)}</div>
      </div>
    ` : ''}

    <div class="grid-2">
      <div class="field">
        <label class="field-label" for="jira-project-select">Jira Project</label>
        <select id="jira-project-select" class="select">
          ${DEMO_JIRA_PROJECTS.map((p) => `<option value="${p.key}" ${p.key === jira.selectedProject ? 'selected' : ''}>${escapeHtml(p.key)} — ${escapeHtml(p.name)}</option>`).join('')}
        </select>
      </div>
      <div class="field">
        <label class="field-label" for="jira-story-select">User Story (DEMO Catalog)</label>
        <select id="jira-story-select" class="select">
          ${projectStories.map((s) => `<option value="${s.key}" ${s.key === selectedStory?.key ? 'selected' : ''}>${escapeHtml(s.key)} · ${escapeHtml(s.summary)}</option>`).join('')}
        </select>
      </div>
    </div>

    <div class="field">
      <label class="field-label" for="jira-target-url">
        <span>Mandatory Target Application URL <span style="color:var(--accent-rose);">*</span></span>
        <span class="muted">Required in Jira Mode</span>
      </label>
      <input id="jira-target-url" class="input mono" type="url" value="${escapeHtml(jira.targetUrl || '')}" placeholder="https://staging.example.com/..." required />
    </div>

    ${selectedStory ? `
      <div class="panel" style="padding:12px;gap:8px;background:var(--bg-elevated);">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
          <div style="display:flex;align-items:center;gap:8px;">
            <span class="pill pill-indigo mono">${escapeHtml(selectedStory.key)}</span>
            <span class="demo-badge">DEMO STORY</span>
            <span class="pill">${escapeHtml(selectedStory.priority)}</span>
          </div>
          <span class="muted" style="font-size:11px;">Assignee: ${escapeHtml(selectedStory.assignee)}</span>
        </div>
        <strong style="font-size:var(--text-sm);">${escapeHtml(selectedStory.summary)}</strong>
        <p class="secondary" style="font-size:var(--text-xs);">${escapeHtml(selectedStory.description)}</p>
        <ul style="margin:4px 0 0 18px;font-size:var(--text-xs);color:var(--text-secondary);">
          ${selectedStory.acceptanceCriteria.map((c) => `<li>${escapeHtml(c)}</li>`).join('')}
        </ul>
      </div>
    ` : ''}
  `;
}

function renderUploadMode(si) {
  const up = si.upload;
  return `
    <div id="a01-dropzone" class="dropzone" tabindex="0" role="button" aria-label="Upload JSON, CSV, XLS, or XLSX requirements file">
      ${icon('upload', 26)}
      <strong style="font-size:var(--text-sm);">Drag &amp; drop a requirements or test spec file here</strong>
      <span class="secondary" style="font-size:var(--text-xs);">Supported formats: <code>.json</code>, <code>.csv</code>, <code>.xls</code>, <code>.xlsx</code></span>
      <input id="a01-file-input" type="file" accept=".json,.csv,.xls,.xlsx" hidden />
      <div style="display:flex;gap:8px;margin-top:6px;">
        <button type="button" class="btn btn-sm btn-primary" id="a01-browse-file">Browse File</button>
        <button type="button" class="btn btn-sm" id="a01-load-sample-csv">Load Sample CSV Preview (DEMO)</button>
      </div>
    </div>

    ${up.warnings.length ? `
      <div class="callout callout-rose">
        ${icon('alert', 16)}
        <div>
          <strong>Validation Warnings:</strong>
          <ul style="margin:4px 0 0 16px;">${up.warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join('')}</ul>
        </div>
      </div>
    ` : ''}

    ${up.fileName ? `
      <div class="panel" style="padding:12px;gap:10px;">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <div>
            <strong>${escapeHtml(up.fileName)}</strong>
            <span class="pill" style="margin-left:6px;">${escapeHtml(up.fileType || 'file')}</span>
          </div>
          <span class="pill pill-emerald">${up.importedCount} row(s) parsed</span>
        </div>
        ${up.previewRows.length ? `
          <div class="table-wrap" style="max-height:220px;">
            <table class="data-table">
              <thead><tr>${Object.keys(up.previewRows[0]).slice(0, 5).map((k) => `<th>${escapeHtml(k)}</th>`).join('')}</tr></thead>
              <tbody>
                ${up.previewRows.slice(0, 6).map((row) => `
                  <tr>${Object.values(row).slice(0, 5).map((v) => `<td>${escapeHtml(v)}</td>`).join('')}</tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        ` : ''}
      </div>
    ` : '<p class="muted" style="font-size:var(--text-xs);">Upload a JSON or CSV file to parse live in-browser; binary XLS/XLSX files validate extension/headers here and hand off to Python pandas/openpyxl on the Codex backend.</p>'}
  `;
}

export function bindAgent01Events(root, state) {
  root.querySelectorAll('[data-a01-tab]').forEach((btn) => {
    btn.addEventListener('click', () => store.updateUi({ agent01Tab: btn.dataset.a01Tab }));
  });

  const markStoryStale = (s, reason) => {
    const cascaded = invalidateDownstream(s, 'agent01', reason);
    return {
      agents: cascaded.agents,
      approvals: cascaded.approvals,
      storyInput: { ...s.storyInput, stale: true, staleReason: reason },
    };
  };

  root.querySelectorAll('[data-prompt-example]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const ex = PROMPT_EXAMPLES.find((e) => e.id === btn.dataset.promptExample);
      if (!ex) return;
      store.setState((s) => {
        const inv = markStoryStale(s, `Loaded prompt preset "${ex.title}"`);
        return {
          ...s,
          ...inv,
          storyInput: { ...inv.storyInput, promptText: ex.prompt, optionalUrl: ex.url, targetConfirmed: Boolean(ex.url) },
        };
      });
    });
  });

  root.querySelector('#a01-prompt-textarea')?.addEventListener('input', (e) => {
    const val = e.target.value;
    store.setState((s) => {
      const inv = markStoryStale(s, 'Prompt text modified');
      return { ...s, ...inv, storyInput: { ...inv.storyInput, promptText: val } };
    });
  });

  root.querySelector('#a01-optional-url')?.addEventListener('input', (e) => {
    const val = e.target.value;
    store.setState((s) => {
      const inv = markStoryStale(s, 'Target URL modified');
      return { ...s, ...inv, storyInput: { ...inv.storyInput, optionalUrl: val } };
    });
  });

  root.querySelector('#a01-confirm-target')?.addEventListener('change', (e) => {
    store.setState((s) => ({ ...s, storyInput: { ...s.storyInput, targetConfirmed: e.target.checked } }));
  });

  root.querySelectorAll('[data-pick-site-url]').forEach((btn) => {
    btn.addEventListener('click', () => {
      store.setState((s) => ({ ...s, storyInput: { ...s.storyInput, optionalUrl: btn.dataset.pickSiteUrl, targetConfirmed: true } }));
    });
  });

  // Jira controls
  root.querySelector('#jira-base-url')?.addEventListener('change', (e) => {
    store.setState((s) => ({ ...s, storyInput: { ...s.storyInput, jira: { ...s.storyInput.jira, baseUrl: e.target.value } } }));
  });
  root.querySelector('#jira-project-select')?.addEventListener('change', (e) => {
    const proj = e.target.value;
    const first = DEMO_JIRA_STORIES.find((st) => st.projectKey === proj);
    store.setState((s) => ({
      ...s,
      storyInput: {
        ...s.storyInput,
        jira: {
          ...s.storyInput.jira,
          selectedProject: proj,
          selectedStoryKey: first?.key || '',
          targetUrl: first?.suggestedUrl || s.storyInput.jira.targetUrl,
        },
      },
    }));
  });
  root.querySelector('#jira-story-select')?.addEventListener('change', (e) => {
    const found = DEMO_JIRA_STORIES.find((st) => st.key === e.target.value);
    store.setState((s) => ({
      ...s,
      storyInput: {
        ...s.storyInput,
        jira: { ...s.storyInput.jira, selectedStoryKey: e.target.value, targetUrl: found?.suggestedUrl || s.storyInput.jira.targetUrl },
      },
    }));
  });
  root.querySelector('#jira-target-url')?.addEventListener('input', (e) => {
    store.setState((s) => ({ ...s, storyInput: { ...s.storyInput, jira: { ...s.storyInput.jira, targetUrl: e.target.value } } }));
  });
  root.querySelector('#jira-test-btn')?.addEventListener('click', async () => {
    const res = await apiAdapter.testJiraConnection({ baseUrl: store.getState().storyInput.jira.baseUrl });
    store.setState((s) => ({
      ...s,
      storyInput: { ...s.storyInput, jira: { ...s.storyInput.jira, connected: Boolean(res.ok), lastError: res.ok ? null : res.error } },
    }));
    showToast(res.ok ? 'Jira connected.' : res.error, res.ok ? 'teal' : 'amber', 4500);
  });

  // Upload Mode
  const handleFile = async (file) => {
    if (!file) return;
    const ext = file.name.split('.').pop().toLowerCase();
    const allowed = ['json', 'csv', 'xls', 'xlsx'];
    if (!allowed.includes(ext)) {
      store.setState((s) => ({
        ...s,
        storyInput: { ...s.storyInput, upload: { fileName: file.name, fileType: ext, sizeBytes: file.size, previewRows: [], warnings: [`Unsupported extension .${ext}. Allowed: JSON, CSV, XLS, XLSX.`], importedCount: 0 } },
      }));
      return;
    }

    if (ext === 'xls' || ext === 'xlsx') {
      store.setState((s) => ({
        ...s,
        storyInput: {
          ...s.storyInput,
          upload: {
            fileName: file.name,
            fileType: ext.toUpperCase(),
            sizeBytes: file.size,
            previewRows: [{ File: file.name, Format: ext.toUpperCase(), Size: `${Math.round(file.size / 1024)} KB`, Status: 'Validated for backend openpyxl parser' }],
            warnings: ['Binary Excel parsing runs on the Python backend when Codex live endpoints are connected.'],
            importedCount: 1,
          },
        },
      }));
      showToast(`${file.name} validated for backend Excel import.`, 'amber');
      return;
    }

    try {
      const text = await file.text();
      let rows = [];
      if (ext === 'json') {
        const parsed = JSON.parse(text);
        rows = Array.isArray(parsed) ? parsed : [parsed];
      } else {
        const lines = text.trim().split(/\r?\n/);
        const headers = lines[0].split(',').map((h) => h.trim().replace(/^"|"$/g, ''));
        rows = lines.slice(1).filter(Boolean).map((line) => {
          const vals = line.split(',').map((v) => v.trim().replace(/^"|"$/g, ''));
          return Object.fromEntries(headers.map((h, i) => [h, vals[i] || '']));
        });
      }
      store.setState((s) => ({
        ...s,
        storyInput: { ...s.storyInput, upload: { fileName: file.name, fileType: ext.toUpperCase(), sizeBytes: file.size, previewRows: rows, warnings: [], importedCount: rows.length } },
      }));
      showToast(`Imported ${rows.length} row(s) from ${file.name}.`, 'teal');
    } catch (err) {
      store.setState((s) => ({
        ...s,
        storyInput: { ...s.storyInput, upload: { fileName: file.name, fileType: ext.toUpperCase(), sizeBytes: file.size, previewRows: [], warnings: [`Parse error: ${err.message}`], importedCount: 0 } },
      }));
    }
  };

  const dz = root.querySelector('#a01-dropzone');
  const fileInput = root.querySelector('#a01-file-input');
  root.querySelector('#a01-browse-file')?.addEventListener('click', () => fileInput?.click());
  fileInput?.addEventListener('change', (e) => handleFile(e.target.files?.[0]));
  if (dz) {
    dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('is-dragover'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('is-dragover'));
    dz.addEventListener('drop', (e) => {
      e.preventDefault();
      dz.classList.remove('is-dragover');
      handleFile(e.dataTransfer?.files?.[0]);
    });
  }
  root.querySelector('#a01-load-sample-csv')?.addEventListener('click', () => {
    store.setState((s) => ({
      ...s,
      storyInput: {
        ...s.storyInput,
        upload: {
          fileName: 'sample_checkout_requirements.csv (DEMO)',
          fileType: 'CSV',
          sizeBytes: 1420,
          previewRows: [
            { ID: 'REQ-101', Title: 'Apply Promo Code SAVE20', Priority: 'P1', Technique: 'Positive' },
            { ID: 'REQ-102', Title: 'Reject Expired Promo WINTER2024', Priority: 'P1', Technique: 'Negative' },
            { ID: 'REQ-103', Title: 'Cart Quantity 1..99 Bounds', Priority: 'P2', Technique: 'Boundary Value' },
          ],
          warnings: [],
          importedCount: 3,
        },
      },
    }));
    showToast('Loaded demonstration CSV preview.', 'teal');
  });

  // Editable Story Panel
  root.querySelector('#a01-add-ac')?.addEventListener('click', () => {
    store.setState((s) => ({
      ...s,
      storyInput: {
        ...s.storyInput,
        generatedStory: {
          ...s.storyInput.generatedStory,
          acceptanceCriteria: [...s.storyInput.generatedStory.acceptanceCriteria, `AC-0${s.storyInput.generatedStory.acceptanceCriteria.length + 1}: New acceptance criterion`],
        },
      },
    }));
  });

  root.querySelectorAll('[data-del-ac]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const idx = Number(btn.dataset.delAc);
      store.setState((s) => ({
        ...s,
        storyInput: {
          ...s.storyInput,
          generatedStory: {
            ...s.storyInput.generatedStory,
            acceptanceCriteria: s.storyInput.generatedStory.acceptanceCriteria.filter((_, i) => i !== idx),
          },
        },
      }));
    });
  });

  root.querySelector('#a01-save-story')?.addEventListener('click', () => {
    const title = root.querySelector('#story-title-input')?.value.trim();
    const persona = root.querySelector('#story-persona-input')?.value.trim();
    const targetUrl = root.querySelector('#story-url-display')?.value.trim();
    const narrative = root.querySelector('#story-narrative-input')?.value.trim();
    const acs = Array.from(root.querySelectorAll('[data-ac-idx]')).map((el) => el.value.trim()).filter(Boolean);
    store.setState((s) => {
      const cascaded = invalidateDownstream(s, 'agent02', 'User Story manually edited');
      return {
        ...s,
        agents: cascaded.agents,
        approvals: cascaded.approvals,
        storyInput: {
          ...s.storyInput,
          stale: false,
          staleReason: '',
          generatedStory: { ...s.storyInput.generatedStory, title, persona, targetUrl, narrative, acceptanceCriteria: acs },
        },
        currentRun: { ...s.currentRun, targetUrl: targetUrl || s.currentRun.targetUrl },
      };
    });
    showToast('Story updated. Downstream test design & approvals marked outdated.', 'amber');
  });

  root.querySelector('#a01-run-btn')?.addEventListener('click', async () => {
    const st = store.getState();
    const mode = st.ui.agent01Tab;
    const res = await apiAdapter.runAgent('agent01', {
      mode,
      promptText: st.storyInput.promptText,
      targetUrl: mode === 'jira' ? st.storyInput.jira.targetUrl : st.storyInput.optionalUrl || st.currentRun.targetUrl,
      jiraStoryKey: st.storyInput.jira.selectedStoryKey,
    });
    if (!res.ok) showToast(res.error || 'Agent 01 failed.', 'rose');
    else showToast('Agent 01 Story Intelligence completed.', 'teal');
  });

  root.querySelector('#a01-proceed-a02')?.addEventListener('click', () => navigateTo('agent02'));
}
