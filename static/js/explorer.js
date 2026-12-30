import { escapeHtml as esc } from './core/sanitize.js';
import { icon } from './core/icons.js';

const pick = (name, values) => `<label>${name} <select name="${name}"><option value="">All</option>${[...new Set(values.filter(Boolean))].sort().map((v) => `<option>${esc(v)}</option>`).join('')}</select></label>`;
const date = (at) => (at ? new Date(at * 1000).toLocaleDateString('sv-SE') : '');
const kinds = ['Cases', 'Results', 'Defects', 'Reports'];

function detailView(x, r) {
  const { defect, case: test, result, attempt, reports } = x.detail;
  function fields(label, object) {
    if (!object) return '';
    const lines = Object.entries(object).map(([key, value]) => {
      const formatted = Array.isArray(value)
        ? value.map((v) => esc(v)).join('<br>')
        : typeof value === 'object'
          ? esc(JSON.stringify(value))
          : esc(value);
      return '<dt>' + esc(key.replaceAll('_', ' ')) + '</dt><dd>' + formatted + '</dd>';
    }).join('');
    return '<h3>' + label + '</h3><dl>' + lines + '</dl>';
  }
  const files = Object.keys(reports || {}).map((name) =>
    '<a class="btn btn-sm" rel="noopener" target="_blank" href="/api/runs/' +
    encodeURIComponent(r.run_id) + '/reports/' + encodeURIComponent(name) + '?attempt=' + encodeURIComponent(attempt) + '">' + esc(name) + '</a>'
  );
  return '<h2>' + esc(x.title || x.id) + '</h2><div class="row">' + files.join(' ') + '</div>' +
    fields('Defect', defect) + fields('Test case', test) + fields('Execution', result) +
    fields('Verification', x.detail.validation?.checks) + fields('Totals', x.detail.metrics?.counts) +
    '<details><summary style="cursor:pointer;font-size:12px;">Full record</summary><pre>' + esc(JSON.stringify(x.detail, null, 2)) + '</pre></details>';
}

function records(r, kind) {
  const rows = [];
  function add(c, a, result, defect, at, status, id) {
    const detail = { case: c, defect, result, attempt: a?.id };
    if (kind === 'Reports') Object.assign(detail, { metrics: a.metrics, validation: a.validation, reports: a.reports });
    rows.push({
      id, title: defect?.title || c?.title || '', date: date(at), Status: status,
      Priority: defect?.priority || c?.priority, Type: c?.technique, Suite: c?.suite,
      Outcome: result?.status, detail, search: JSON.stringify([id, detail]).toLowerCase(),
    });
  }
  if (kind === 'Cases') {
    for (const c of r.documents.body?.cases || []) {
      const a = r.agents.agent04.status !== 'outdated' && r.attempts.findLast((x) => x.hash === r.automation.hash && x.results[c.id]);
      add(c, a || null, a?.results?.[c.id], undefined, r.documents.at, r.approvals.documents.status, c.id);
    }
  } else if (kind === 'Defects') {
    for (const d of r.defects) {
      const a = r.attempts.find((x) => x.id === d.attempt);
      add(a?.cases?.find((c) => c.id === d.test), a, a?.results[d.test], d, d.at || a?.started,
        d.issue ? 'Submitted' : d.pending ? 'Pending' : d.category, d.test + ' / ' + (d.issue || d.id.slice(0, 8)));
    }
  } else {
    r.attempts.forEach((a, i) => {
      if (kind === 'Reports' && !a.reports) return;
      for (const [id, result] of Object.entries(a.results)) {
        add(a.cases?.find((c) => c.id === id), a, result, undefined, a.started,
          kind === 'Reports' ? (a.report_errors ? 'Partial' : 'Generated') : a.status, `#${i + 1} / ${id}`);
      }
    });
  }
  return rows;
}

export function explorer(r, kind = 'Cases') {
  const root = document.getElementById('explorer');
  if (!root) return;
  const rows = records(r, kind);
  const fields = ['Status', 'Priority', 'Type', 'Suite', 'Outcome'];
  root.innerHTML = `
    <div class="card-head">
      <h2>${icon('layers', 16)}<span>Run Artifact Inspector</span></h2>
      <div class="row" style="margin:0;">${kinds.map((k) => `<button type="button" class="btn btn-sm" aria-pressed="${kind === k}" data-kind="${k}">${k}</button>`).join('')}</div>
    </div>
    <form class="row">
      <input type="search" name="search" placeholder="Search records" aria-label="Search records" style="min-width:190px;">
      ${fields.map((k) => pick(k, rows.map((x) => x[k]))).join('')}
      <label>From <input name="from" type="date"></label>
      <label>Through <input name="until" type="date"></label>
      <button class="btn btn-sm" type="reset">Clear</button>
    </form>
    <p aria-live="polite" class="muted-note" style="font-family:var(--font-mono);font-size:11.5px;"></p>
    <div class="record-grid"><div class="record-list"></div><article></article></div>
  `;
  root.querySelectorAll('[data-kind]').forEach((b) => { b.onclick = () => explorer(r, b.dataset.kind); });
  const form = root.querySelector('form'), list = root.querySelector('.record-list'), panel = root.querySelector('article');
  function filter() {
    const f = Object.fromEntries(new FormData(form));
    const matches = rows.filter((x) => x.search.includes(f.search.trim().toLowerCase()) &&
      fields.every((k) => !f[k] || x[k] === f[k]) && (!f.from || x.date >= f.from) && (!f.until || (x.date && x.date <= f.until)));
    root.querySelector('p').textContent = `${matches.length} / ${rows.length} ${kind === 'Reports' ? 'reported cases' : kind.toLowerCase()}`;
    list.innerHTML = matches.map((x) => `<button type="button" class="nav-item"><strong>${esc(x.id)} · ${esc(x.title)}</strong>
      <small>${esc([x.Priority, x.Type, x.Status, x.Outcome, x.date].filter(Boolean).join(' · '))}</small></button>`).join('');
    panel.innerHTML = '<p class="muted-note">No matching records</p>';
    [...list.children].forEach((b, i) => {
      b.onclick = () => {
        list.querySelector('.active')?.classList.remove('active');
        b.classList.add('active');
        const x = matches[i];
        panel.innerHTML = detailView(x, r);
        panel.scrollTop = 0;
      };
    });
    list.firstElementChild?.click();
  }
  form.onsubmit = (e) => e.preventDefault();
  form.oninput = filter;
  // Read field values after the browser finishes its native reset.
  form.onreset = () => setTimeout(filter, 0);
  filter();
}
