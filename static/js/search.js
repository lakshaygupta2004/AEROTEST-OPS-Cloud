import { api } from './services/liveApi.js';
import { escapeHtml as esc } from './core/sanitize.js';
import { icon } from './core/icons.js';

const fields = 'run attempt Status Priority Severity Type Suite Outcome Browser Engine Website Jira Owner Agent Level'.split(' ');
const kinds = 'Cases Results Defects Reports Requirements Scenarios Datasets Support Logs Runs Activity Trends'.split(' ');
const defaults = {
  agent01: 'Requirements', agent02: 'Cases', agent03: 'Cases', agent04: 'Results', agent05: 'Reports',
  agent06: 'Defects', explorer: 'Cases', support: 'Support', datasets: 'Datasets', history: 'Runs', logs: 'Logs', trace: 'Requirements', tokens: 'Trends', overview: 'Activity',
};
const options = (items, value) => items.map((k) => `<option ${k === value ? 'selected' : ''}>${esc(k)}</option>`).join('');
const button = (id, text) => `<button class="btn btn-sm" type="button" id="find-${id}">${text}</button>`;
const get = (id) => document.getElementById('find-' + id);
const link = (q, label, extraStyle = '') => `<a class="btn btn-sm" style="${extraStyle}" href="#records?${esc(new URLSearchParams(q))}">${esc(label)}</a>`;

export function metrics(r, a) {
  const base = { run: r.run_id, kind: 'Results', attempt: a.id };
  const toneBorder = (k) => k === 'passed' ? 'border-color:color-mix(in srgb,var(--accent-emerald) 45%,transparent);color:var(--accent-emerald);'
    : k === 'failed' ? 'border-color:var(--accent-rose-border);color:var(--accent-rose);'
    : k === 'skipped' ? 'border-color:var(--accent-amber-border);color:var(--accent-amber);'
    : '';
  const group = (field, values) => Object.entries(values).map(([key, n]) => link({ ...base, [field]: key }, key + ' ' + n, field === 'Outcome' ? toneBorder(key) : '')).join('');
  const counts = Object.fromEntries(['passed', 'failed', 'skipped', 'blocked', 'cancelled'].map((k) => [k, a.metrics?.counts?.[k] || 0]));
  return `<div class="row">${group('Outcome', counts)}</div>` + Object.entries({ Priority: 'priority', Severity: 'severity', Type: 'technique', Suite: 'suite' }).map(([field, k]) => {
    const values = new Map();
    for (const c of a.cases || []) if (a.results[c.id]) values.set(c[k], (values.get(c[k]) || 0) + 1);
    return `<div class="row"><span class="kbd-chip">${field}</span> ${group(field, Object.fromEntries(values))}</div>`;
  }).join('');
}

export function searchPanel(r, route) {
  if (!defaults[route]) return '';
  const categories = new Set(r.defects.map((d) => d.category));
  const breakdown = ['overview', 'agent06'].includes(route) && categories.size
    ? `<div class="row">${[...categories].map((Status) => link({ run: r.run_id, kind: 'Defects', Status }, Status + ' ' + r.defects.filter((d) => d.category === Status).length)).join('')}</div>`
    : '';
  const files = route === 'logs'
    ? `<div class="card-live"><div class="card-head"><h2>${icon('terminal', 15)}<span>Agent Log Streams &amp; Rolled Archives</span></h2><a class="btn btn-sm btn-primary" href="/api/logs/archives.zip">${icon('download', 12)} All rolled archives</a></div><div class="row">${['combined', ...new Set((r.agent_logs || []).map((l) => (l.startsWith('{') ? JSON.parse(l).agent : l.split(' ')[0])))].map((k) => `<a class="btn btn-sm" href="/api/runs/${r.run_id}/logs/${encodeURIComponent(k)}">${esc(k)}</a>`).join('')}</div></div>`
    : '';
  return breakdown + files + `<details class="card-live" id="find-panel" ${['logs', 'explorer'].includes(route) ? 'open' : ''}><summary>${icon('search', 14)} Search records · filters and exports</summary><div id="find-body"></div></details>`;
}

function mark(value, term) {
  const s = String(value ?? '');
  if (!term) return esc(s);
  const pos = s.toLowerCase().indexOf(term.toLowerCase());
  return pos < 0 ? esc(s) : esc(s.slice(0, pos)) + '<mark>' + esc(s.slice(pos, pos + term.length)) + '</mark>' + esc(s.slice(pos + term.length));
}

function detail(x, term) {
  const d = x.detail, base = '/api/runs/' + x.run + '/', test = d.case?.id;
  const shots = (d.screenshots || []).map((name, i) => `<a class="btn btn-sm" target="_blank" rel="noopener" href="${base}attempts/${x.attempt}/evidence/${encodeURIComponent(test)}?frame=${encodeURIComponent(name)}">Frame ${i + 1}</a>`);
  const reports = Object.keys(d.reports || {}).map((k) => `<a class="btn btn-sm" href="${base}reports/${encodeURIComponent(k)}?attempt=${x.attempt}">${esc(k)}</a>`);
  return `<h3>${mark(x.title, term)}</h3>
    <div class="row" style="margin-top:0;">
      <span class="kbd-chip">${esc(x.id)}</span>
      ${x.Status ? `<span class="status-pill" data-tone="active">${esc(x.Status)}</span>` : ''}
      ${x.Outcome ? `<span class="status-pill" data-tone="${x.Outcome === 'passed' ? 'verified' : x.Outcome === 'failed' ? 'failed' : 'pending'}">${esc(x.Outcome)}</span>` : ''}
    </div>
    <div class="row">${shots.join(' ')}${reports.join(' ')}<a class="btn btn-sm" href="${base}logs/combined">Run log</a></div>
    <dl>${Object.entries({ ...d, run: x.run, attempt: x.attempt }).filter(([, v]) => v != null).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${mark(typeof v === 'string' ? v : JSON.stringify(v, null, 2), term)}</dd>`).join('')}</dl>`;
}

export function wireSearch(r, route, guard) {
  const panel = get('panel');
  if (!panel) return;
  let q = { kind: defaults[route], run: ['explorer', 'history', 'datasets'].includes(route) ? '' : r.run_id };
  if (route === 'explorer' && location.hash.startsWith('#records?')) {
    const params = new URLSearchParams(location.hash.slice(9));
    for (const key of [...fields, 'kind', 'id', 'sort', 'order', 'page', 'limit', 'from', 'until']) if (params.has(key)) q[key] = params.get(key);
    Object.assign(q, history.state?.filters || {});
  }
  let version = 0;
  const load = guard(async () => {
    const stamp = ++version, body = get('body');
    body.textContent = 'Loading records…';
    const [data, saved] = await Promise.all([api('records', 'POST', q), api('presets')]);
    if (!panel.isConnected || stamp !== version) return;
    const presets = saved.presets.filter((x) => x.kind === 'search');
    const page = Number(q.page || 1), limit = Number(q.limit || 25);
    const date = (k) => (q[k] ? new Date((Number(q[k]) - new Date(Number(q[k]) * 1000).getTimezoneOffset() * 60) * 1000).toISOString().slice(0, 16) : '');
    body.innerHTML = `<form id="find-form"><div class="row">
      <select aria-label="Record type" id="find-kind">${options(kinds, q.kind)}</select>
      <input id="find-search" aria-label="Search records" placeholder="Search records" value="${esc(q.search)}" style="min-width:200px;">
      <select id="find-sort" aria-label="Sort">${options(['at', 'title', 'id', ...fields], q.sort)}</select>
      <select id="find-order" aria-label="Order">${options(['desc', 'asc'], q.order)}</select>
      <button class="btn btn-sm btn-primary">Search</button>${button('reset', 'Reset')}${button('export', 'Export JSON')}
    </div>
    <div class="row">
      ${fields.filter((k) => q[k] || Object.keys(data.facets[k]).length).map((k) => `<label>${k} <input id="find-${k}" list="opt-${k}" value="${esc(q[k])}" size="12"><datalist id="opt-${k}">${options(Object.keys(data.facets[k]))}</datalist></label>`).join('')}
      ${['from', 'until'].map((k) => `<label>${k} <input type="datetime-local" id="find-${k}" value="${date(k)}"></label>`).join('')}
    </div></form>
    <div class="row" style="justify-content:space-between;">
      <div class="row" style="margin:0;">${button('save', 'Save preset')}<select aria-label="Saved search" id="find-preset">${options(presets.map((p) => p.name))}</select>${button('apply', 'Load')}${button('delete', 'Delete preset')}</div>
      <div class="row" style="margin:0;"><span class="kbd-chip">${data.total} records · page ${page}</span>${button('prev', 'Previous')}${button('next', 'Next')}</div>
    </div>
    <div class="record-grid"><div id="find-rows">${data.rows.map((x, i) => `<button type="button" class="btn" data-index="${i}"><strong>${mark(x.title, q.search)}</strong> · ${esc(x.Outcome || x.Status)}<small>${esc(x.id)} · ${x.at ? new Date(x.at * 1000).toLocaleString() : ''}</small></button>`).join('') || '<p class="muted-note">No matching records</p>'}</div><article id="find-detail"></article></div>`;
    const apply = (next) => {
      q = next;
      if (route === 'explorer') {
        const { search, ...safe } = q;
        history.pushState({ filters: q }, '', '#records?' + new URLSearchParams(safe));
      }
      load();
    };
    const inspect = (i) => {
      const x = data.rows[i];
      get('detail').innerHTML = detail(x, q.search);
      get('detail').scrollTop = 0;
      get('rows').querySelectorAll('button').forEach((b, j) => b.setAttribute('aria-pressed', i === j));
    };
    if (data.rows.length) inspect(0);
    get('rows').querySelectorAll('button').forEach((b, i) => { b.onclick = () => apply({ ...q, page: 1, id: data.rows[i].id, run: data.rows[i].run || '', attempt: data.rows[i].attempt || '' }); });
    const read = () => {
      const value = { kind: get('kind').value, search: get('search').value, sort: get('sort').value, order: get('order').value };
      for (const k of fields) if (get(k)?.value) value[k] = get(k).value;
      for (const k of ['from', 'until']) if (get(k).value) value[k] = new Date(get(k).value).getTime() / 1000 + (k === 'until' ? 59.999 : 0);
      return value;
    };
    get('form').onsubmit = (e) => { e.preventDefault(); guard(async () => { const next = read(); await api('records', 'POST', next); apply(next); })(); };
    get('kind').onchange = (e) => apply({ kind: e.target.value, run: q.run || '' });
    get('reset').onclick = () => apply({ kind: q.kind });
    get('prev').disabled = page === 1;
    get('next').disabled = page * limit >= data.total;
    get('prev').onclick = () => apply({ ...q, page: page - 1 });
    get('next').onclick = () => apply({ ...q, page: page + 1 });
    get('save').onclick = guard(async () => { const name = prompt('Preset name'); if (name) { await api('presets', 'POST', { kind: 'search', name, filters: read() }); load(); } });
    get('apply').onclick = () => { const item = presets[get('preset').selectedIndex]; if (item) apply(item.filters); };
    get('delete').onclick = guard(async () => { const name = get('preset').value; if (name && confirm('Delete this preset?')) { await api('presets', 'POST', { kind: 'search', name, delete: true }); load(); } });
    get('export').onclick = guard(async () => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(await api('records/export', 'POST', q), null, 2)], { type: 'application/json' }));
      const a = document.createElement('a'); a.download = 'records.json'; a.href = url; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    });
  });
  panel.ontoggle = () => { if (panel.open && !version) load(); };
  if (panel.open) load();
  if (route === 'logs') {
    const timer = setInterval(() => { if (!panel.isConnected) clearInterval(timer); else if (panel.open && !panel.contains(document.activeElement) && !document.hidden) load(); }, 5000);
  }
}
