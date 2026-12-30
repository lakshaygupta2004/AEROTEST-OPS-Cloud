/**
 * AEROTEST OPS — Keyboard-Driven Global Command Palette (Ctrl+K)
 */

import { store } from '../core/store.js';
import { ROUTES, navigateTo } from '../core/router.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { showToast } from './toast.js';

export function openCommandPalette() {
  const root = document.getElementById('command-palette-root');
  if (!root) return;

  const actions = [
    ...ROUTES.map((r) => ({
      id: `nav-${r.id}`,
      label: `Go to ${r.label}`,
      group: r.group,
      shortcut: '',
      run: () => navigateTo(r.id),
    })),
    {
      id: 'act-new-run',
      label: 'Create New Testing Run (DEMO)',
      group: 'Actions',
      shortcut: 'N',
      run: async () => {
        await apiAdapter.createRun({ name: 'Quick Interactive Validation Run' });
        navigateTo('agent01');
        showToast('Created new demonstration run.', 'teal');
      },
    },
    {
      id: 'act-pipeline',
      label: 'Run Complete 6-Agent Pipeline',
      group: 'Actions',
      shortcut: '',
      run: async () => {
        const res = await apiAdapter.runPipeline();
        if (res.pausedAt) showToast(res.message, 'amber');
        else if (res.error) showToast(res.error, 'rose');
        else showToast('Pipeline run completed.', 'teal');
      },
    },
    {
      id: 'act-theme',
      label: 'Toggle Dark / Light Theme',
      group: 'Preferences',
      shortcut: 'T',
      run: () => {
        const cur = store.getState().ui.theme;
        store.updateUi({ theme: cur === 'dark' ? 'light' : 'dark' });
      },
    },
    {
      id: 'act-ux-mode',
      label: 'Switch Guided / Advanced Mode',
      group: 'Preferences',
      shortcut: '',
      run: () => {
        const cur = store.getState().ui.uxMode;
        store.updateUi({ uxMode: cur === 'guided' ? 'advanced' : 'guided' });
        showToast(`Switched to ${cur === 'guided' ? 'Advanced' : 'Guided'} Mode.`, 'teal');
      },
    },
    {
      id: 'act-presentation',
      label: 'Enter Executive Presentation Mode',
      group: 'Experience',
      shortcut: 'P',
      run: () => store.updateUi({ presentationMode: true }),
    },
    {
      id: 'act-launch',
      label: 'Re-open 3D Launch Gate & Tour',
      group: 'Experience',
      shortcut: '',
      run: () => store.updateUi({ showLaunchGate: true }),
    },
    {
      id: 'act-copilot',
      label: 'Open AEROTEST AI Copilot (Docked Sidebar)',
      group: 'Assistants',
      shortcut: '',
      run: () => store.updateUi({ activeDock: 'copilot', copilotDisplayMode: 'docked' }),
    },
    {
      id: 'act-repair',
      label: 'Open AI Repair Diagnostic Dock',
      group: 'Assistants',
      shortcut: '',
      run: () => store.updateUi({ activeDock: 'repair' }),
    },
  ];

  root.hidden = false;
  let query = '';
  let focusedIdx = 0;

  const close = () => {
    root.hidden = true;
    root.innerHTML = '';
    document.removeEventListener('keydown', onKey);
  };

  const render = () => {
    const filtered = actions.filter((a) =>
      `${a.label} ${a.group}`.toLowerCase().includes(query.toLowerCase())
    );
    focusedIdx = Math.min(focusedIdx, Math.max(0, filtered.length - 1));

    root.innerHTML = `
      <div class="palette-card" role="dialog" aria-modal="true" aria-label="Command Palette">
        <div class="palette-input-wrap">
          ${icon('search', 16)}
          <input id="palette-search-input" class="palette-input" type="text" value="${escapeHtml(query)}" placeholder="Search agents, workspaces, approvals, or actions..." autocomplete="off"/>
          <span class="kbd">ESC</span>
        </div>
        <div class="palette-list">
          ${filtered.length
            ? filtered.map((item, i) => `
              <button type="button" class="palette-item ${i === focusedIdx ? 'is-focused' : ''}" data-pal-idx="${i}">
                <span>${escapeHtml(item.label)}</span>
                <span class="pill">${escapeHtml(item.group)}</span>
              </button>
            `).join('')
            : '<div class="empty-state" style="padding:24px;">No matching commands found.</div>'}
        </div>
      </div>
    `;

    const input = root.querySelector('#palette-search-input');
    if (input) {
      input.focus();
      input.setSelectionRange(query.length, query.length);
      input.addEventListener('input', (e) => {
        query = e.target.value;
        focusedIdx = 0;
        render();
      });
    }

    root.querySelectorAll('[data-pal-idx]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const item = filtered[Number(btn.dataset.palIdx)];
        close();
        if (item) item.run();
      });
    });
  };

  const onKey = (e) => {
    if (e.key === 'Escape') {
      close();
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      focusedIdx += 1;
      render();
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      focusedIdx = Math.max(0, focusedIdx - 1);
      render();
    } else if (e.key === 'Enter') {
      const filtered = actions.filter((a) => `${a.label} ${a.group}`.toLowerCase().includes(query.toLowerCase()));
      const picked = filtered[focusedIdx];
      if (picked) {
        e.preventDefault();
        close();
        picked.run();
      }
    }
  };

  root.onclick = (e) => {
    if (e.target === root) close();
  };
  document.addEventListener('keydown', onKey);
  render();
}
