import { mailPanel, mountMail } from './personalMail.js';
import { wirelessMobilePanel, mountWirelessMobile } from './mobileStudio.js';
import { wireSearch, searchPanel } from './search.js';
import { escapeHtml as esc } from './core/sanitize.js';
import { api } from './services/liveApi.js';
import { explorer } from './explorer.js';
import { icon } from './core/icons.js';

const $ = (id) => document.getElementById(id);
const pre = (value) => `<pre>${esc(JSON.stringify(value, null, 2))}</pre>`;
const action = (id, text, primary = false) => `<button type="button" class="btn btn-sm ${primary ? 'btn-primary' : ''}" id="tool-${id}">${text}</button>`;
const card = (title, body, iconName = '', badge = '') => `
  <section class="card-live panel-reveal">
    <div class="card-head">
      <h2>${iconName ? icon(iconName, 16) : ''}<span>${title}</span></h2>
      ${badge}
    </div>
    ${body}
  </section>`;
const select = (id, options) => `<select aria-label="${id}" id="${id}">${options.map((x) => `<option>${esc(x)}</option>`).join('')}</select>`;
const input = (id, label) => `<input autocomplete="off" id="${id}" aria-label="${label}" placeholder="${label}">`;
const views = { agent02: 'Cases', agent06: 'Defects', agent05: 'Reports', explorer: 'Cases' };

export function extra(r, route) {
  if (!r) return '';
  const grid = searchPanel(r, route) + (views[route] && !(route === 'explorer' && location.hash.startsWith('#records?')) ? '<section class="card-live panel-reveal" id="explorer"></section>' : '');
  if (route === 'agent05') {
    return grid + card(
      'Combined Agent Log (Log4j2)',
      (r.logging_error ? `<p class="muted-note" style="color:var(--accent-rose);">${esc(r.logging_error)}</p>` : '') +
      `<pre class="log-live">${esc((r.agent_logs || []).join('\n'))}</pre>`,
      'terminal',
      `<span class="status-pill" data-tone="active">${(r.agent_logs || []).length} lines</span>`
    );
  }
  return grid;
}

export function workbench(r, route) {
  if (route === 'explorer' || route === 'logs') return '';
  if (route === 'datasets') {
    return card(
      'Test Data Management Agent',
      `<p class="muted-note">Generate or import synthetic datasets only. Approved dataset snapshots bind cleanly to both pytest parameters and Java TestNG DataProviders.</p>
      <div class="row">
        ${input('dataset-name', 'Dataset name')}
        <label>Start <input id="start-value" type="number" value="1" style="width:78px;"></label>
        <label>Rows <input id="count-value" type="number" min="1" max="30" value="3" style="width:72px;"></label>
        ${input('expected-value', 'Expected text')}
        ${action('generate', `${icon('sparkles', 12)} Generate &amp; save`, true)}
      </div>
      <div class="row">
        <label>Environment <input id="environment" value="QA" style="width:110px;"></label>
        ${select('strategy', ['sequence', 'seeded', 'DOM', 'AI'])}
        ${select('case-type', ['Positive', 'Negative', 'Boundary'])}
        <label>Seed <input id="seed" value="1" type="number" style="width:76px;"></label>
        ${input('selector', 'Observed CSS selector')}
      </div>
      <div class="row">
        <input type="file" id="dataset-file" accept=".csv,.xls,.xlsx,.json">
        ${action('import', `${icon('upload', 12)} Import to editor`)}
      </div>
      <p class="muted-note">Use synthetic values only. For multiple fields use HTML IDs, e.g. <code>{"inputs":{"quantity":2,"note":""},"expected":"Accepted"}</code>. Use the same IDs in every row. Never include credentials.</p>
      <label style="display:block;margin-top:8px;">Custom rows as JSON
        <textarea id="data-rows" spellcheck="false" style="margin-top:6px;">[{"value":"0","expected":"Rejected"}]</textarea>
      </label>
      <div class="row">${action('custom', `${icon('plus', 12)} Save as new dataset`, true)}</div>`,
      'layers',
      '<span class="status-pill" data-tone="verified">Synthetic Only</span>'
    ) + card(
      'Reusable Dataset Library &amp; Approval Governance',
      `<div class="row">
        <select aria-label="Saved datasets" id="data-library"></select>
        ${action('copy', `${icon('copy', 12)} Copy rows to editor`)}
        ${action('delete', `${icon('trash', 12)} Delete`)}
        <label style="display:inline-flex;align-items:center;gap:6px;margin-left:auto;"><input id="data-mask" type="checkbox" checked> Mask grid inputs</label>
      </div>
      <div id="data-preview"></div>
      <div class="row" style="margin-top:12px;">
        <label>Base case ${select('base-case', (r.documents.body?.cases || []).map((c) => c.id))}</label>
        ${action('approve', `${icon('shieldCheck', 12)} Approve version`, true)}
        ${action('revise', 'Save grid as new version')}
        ${action('apply', 'Add cases for Gate 1')}
      </div>`,
      'table',
      '<span class="status-pill" data-tone="active">Versioned</span>'
    );
  }
  if (route === 'support') {
    return card(
      'Local Support &amp; Collaboration Requests',
      `<p class="muted-note">Track operator triage requests linked directly to cases, defects, and recorded browser evidence. Use team aliases and omit credentials.</p>
      <div class="row">
        <select id="ticket" aria-label="Request">
          <option value="">New request</option>
          ${(r.tickets || []).map((t) => `<option value="${t.id}">${esc(t.title)} · ${esc(t.history.at(-1).status)}</option>`).join('')}
        </select>
        ${input('ticket-title', 'Request title')}
        ${input('owner', 'Owner alias')}
        ${select('severity-rank', ['P0', 'P1', 'P2', 'P3', 'P4'])}
        ${select('ticket-status', ['Open', 'Investigating', 'Resolved'])}
      </div>
      <div class="row">
        ${select('ticket-severity', ['Medium', 'High', 'Critical', 'Low'])}
        <label>Case ${select('ticket-case', ['', ...(r.documents.body?.cases || []).map((c) => c.id)])}</label>
        <label>Defect ${select('ticket-defect', ['', ...r.defects.map((d) => d.id)])}</label>
        <label>Evidence ${select('ticket-frame', ['', ...r.attempts.flatMap((a) => (a.frames || []).map((f) => a.id + '/' + f.frame))])}</label>
      </div>
      <textarea id="ticket-note" placeholder="Describe the issue, evidence reference, or status update..." style="min-height:92px;"></textarea>
      <div class="row">${action('ticket', `${icon('check', 12)} Save update`, true)}</div>
      <div id="timeline"></div>`,
      'message',
      `<span class="status-pill" data-tone="active">${(r.tickets || []).length} Requests</span>`
    );
  }
  if (route === 'connections') {
    const attachment = r.mail_preview?.attachment;
    const validationPreview = r.mail_preview?.validationPreview;
    return mailPanel() + wirelessMobilePanel() + `<div class="split"><details><summary>Legacy gateway controls (separate configuration)</summary>` +
      card(
        'Outlook · MCP Gateway',
        `<p class="muted-note">Preview a masked quality summary for the recipient configured on this host before drafting, scheduling, or sending.</p>
        <div class="row">
          <label>Operation <select id="mail-action"><option value="draft">Create draft</option><option value="mail">Send now</option><option value="queue">Schedule summary</option></select></label>
          ${select('mail-kind', ['Report', 'Defects', 'Update', 'Approval', 'Failure', 'Support', 'Summary'])}
          <label>Report attachment <select id="mail-attachment"><option value="none">None</option><option value="validation">Validation JSON</option><option value="extent">Native Extent report + offline assets (ZIP)</option></select></label>
          <label>Schedule Summary <input type="datetime-local" id="send-at"></label>
        </div>
        <div class="row">
          ${action('preview', `${icon('eye', 12)} Prepare preview`, true)}
          ${action('probe', `${icon('activity', 12)} Check Outlook tools`)}
        </div>
        ${pre(r.outlook_capabilities ? Object.fromEntries(['at', 'draft', 'mail', 'queue'].map(k => [k, r.outlook_capabilities[k]])) : 'Unchecked')}
        ${r.mail_preview
          ? pre(Object.fromEntries(['action', 'revision', 'recipient', 'subject', 'body', 'sendAt', 'attachment'].map(k => [k, r.mail_preview[k]]))) +
            (attachment?.kind === 'extent' ? `<a target="_blank" rel="noopener noreferrer" href="/api/runs/${encodeURIComponent(r.run_id)}/reports/extent?attempt=${encodeURIComponent(attachment.attempt)}&amp;preview=1">Inspect this attempt’s native report</a>` : '') +
            (validationPreview ? `<details><summary>Inspect reviewed validation JSON</summary>${pre(validationPreview)}</details>` : '') +
            '<p class="muted-note">Attachments are limited to 2 MiB. A gateway acknowledgment is not proof of mailbox delivery.</p>' +
            '<label><input type="checkbox" id="mail-reviewed"> I reviewed the operation, recipient, message, schedule and attachments.</label><div class="row">' +
            (r.mail_preview.recipient === 'Unconfigured'
              ? '<span class="status-pill" data-tone="pending">Configure a recipient and prepare a new preview</span>'
              : ({ queue: action('queue', 'Confirm scheduled summary', true), draft: action('draft', 'Create Outlook draft'),
                   mail: action('send', 'Confirm send', true) }[r.mail_preview.action] || 'Prepare an operation-specific preview.')) + '</div>'
          : ''}
        <details style="margin-top:8px;"><summary style="cursor:pointer;font-size:12px;">Delivery &amp; draft history (${(r.mail_history || []).length})</summary>${pre(r.mail_history || [])}</details>`,
        'send',
        `<span class="status-pill" data-tone="${r.outlook_capabilities ? 'active' : 'idle'}">${r.outlook_capabilities ? 'Probed' : 'Unchecked'}</span>`
      ) + '</details>' +
      card(
        'Android Notification Testing',
        `<p class="muted-note">App-scoped notification assertions via a dedicated Appium test session. Grant/revoke operations modify only the configured synthetic app permission.</p>
        <div class="row">
          ${select('device-action', ['present', 'absent', 'unique', 'foreground', 'background', 'tap', 'dismiss', 'granted', 'denied', 'grant', 'revoke'])}
          ${input('notification', 'Exact synthetic title')}
          ${input('content-check', 'Optional exact body')}
          ${input('activity-check', 'Optional tap activity')}
        </div>
        <div class="row">
          ${action('devices', `${icon('mobile', 12)} Discover ADB devices`)}
          ${action('mobile', `${icon('play', 12)} Run device check`, true)}
          <label style="display:inline-flex;align-items:center;gap:6px;"><input type="checkbox" id="capture-view"> Capture configured synthetic app view only</label>
          ${action('schedule', 'Review check for next execution')}
        </div>
        ${pre(r.android_devices || [])}
        ${r.notification_review ? '<p>Review this assertion and configured target (fingerprints only):</p>' + pre({ ...r.notification_review.assertion, endpoint: r.notification_review.endpoint, deviceSession: r.notification_review.scope.device, app: r.notification_review.scope.app }) + action('confirm-schedule', 'Schedule this reviewed check', true) : ''}
        ${r.next_notification ? '<p>Scheduled check:</p>' + pre(r.next_notification) : ''}
        ${r.next_notification || r.notification_review ? action('unschedule', 'Clear schedule and review') : ''}
        <details style="margin-top:8px;"><summary style="cursor:pointer;font-size:12px;">Recent notification checks (${(r.mobile_checks || []).length})</summary>${pre(r.mobile_checks || [])}</details>`,
        'bell',
        `<span class="status-pill" data-tone="${(r.mobile_checks || []).length ? 'active' : 'idle'}">${(r.mobile_checks || []).length} Checks</span>`
      ) +
    `</div>`;
  }
}

let mailExpiryTimer;
export function wireTools(r, route, update, guard) {
  clearTimeout(mailExpiryTimer);
  if (!r) return;
  if (route==='connections') { guard(()=>mountMail(r))(); guard(()=>mountWirelessMobile(r))(); }
  explorer(r, views[route]);
  wireSearch(r, route, guard);
  const click = (id, fn) => { if ($('tool-' + id)) $('tool-' + id).onclick = guard(fn); };
  const post = (name, data) => update('tools/' + name, 'POST', data);
  document.querySelectorAll('[data-verify]').forEach((b) => { b.onclick = guard(() => post('verify', { attempt: b.dataset.verify })); });

  if (route === 'datasets') {
    const library = $('data-library');
    const load = guard(async () => {
      const [{ datasets }, { usage }] = await Promise.all([api('datasets'), api('datasets/usage')]);
      if (!library.isConnected) return;
      library.innerHTML = datasets.map((x) => `<option value="${x.id}">${esc(x.name)} v${x.version || 1} ${esc(x.status)} · ${x.rows.length} rows</option>`).join('');
      const current = () => datasets.find((x) => x.id === library.value);
      library.onchange = () => {
        const x = current(), uses = usage.filter((u) => u.id === x?.id);
        $('data-preview').innerHTML = x
          ? `<div class="row">
               <span class="status-pill" data-tone="active">${esc(x.environment)}</span>
               <span class="status-pill" data-tone="active">${esc(x.type)}</span>
               <span class="status-pill" data-tone="${x.status === 'Approved' ? 'verified' : 'pending'}">${esc(x.status)}</span>
               <span class="kbd-chip">${uses.filter((u) => u.attempt).length} executed rows</span>
               ${['json', 'csv', 'xls', 'xlsx'].map((k) => `<a class="btn btn-sm" href="/api/datasets/${x.id}/${k}">${k.toUpperCase()}</a>`).join('')}
             </div>
             ${x.rows.map((row) => `<div class="row data-row">${row.inputs ? Object.entries(row.inputs).map(([key, val]) => `<label>${esc(key)} (JSON)<input autocomplete="off" class="synthetic-value" data-column="${esc(key)}" value="${esc(JSON.stringify(val))}"></label>`).join('') : `<input autocomplete="off" class="synthetic-value" aria-label="Value" value="${esc(row.value)}">`}<input aria-label="Expected" value="${esc(row.expected)}" style="flex:1;"></div>`).join('')}
             <details open style="margin-top:8px;"><summary style="cursor:pointer;font-size:12px;">Dependencies and history</summary>${pre(uses)}</details>`
          : '<p class="muted-note">No datasets saved</p>';
      };
      click('approve', () => current() && confirm('Approve this saved version? Unsaved grid changes are excluded.') && post('dataset/approve', { id: library.value, confirmed: true, version: current().version, hash: current().hash }));
      click('revise', () => {
        const x = current();
        if (x) {
          return post('dataset/create', {
            parent: x.id, name: x.name, type: x.type, environment: x.environment || 'local', selector: x.selector, mode: x.mode,
            rows: [...document.querySelectorAll('.data-row')].map((el) => {
              const cells = [...el.querySelectorAll('[data-column]')];
              const input = cells.length ? { inputs: Object.fromEntries(cells.map(c => [c.dataset.column, JSON.parse(c.value)])) } : { value: el.children[0].value };
              return { ...input, expected: el.lastElementChild.value };
            }),
          });
        }
      });
      $('data-mask').onchange = () => $('data-preview').classList.toggle('masked-grid', $('data-mask').checked);
      $('data-mask').onchange();
      library.onchange();
      click('copy', () => { if (current()) $('data-rows').value = JSON.stringify(current().rows, null, 2); });
      click('delete', () => current() && confirm('Delete this shared dataset? Existing cases are retained.') && post('dataset/delete', { id: library.value }));
      click('apply', () => current() && confirm('Append rows and invalidate downstream approvals?') && post('dataset/apply', { case: $('base-case').value, id: library.value, dataset_hash: current().hash, version: current().version, hash: r.documents.hash }));
    });
    load();
    click('import', async () => { const data = new FormData(); data.append('file', $('dataset-file').files[0]); $('data-rows').value = JSON.stringify((await api('datasets/parse', 'POST', data)).rows, null, 2); });
    const meta = () => ({ environment: $('environment').value, type: $('case-type').value });
    click('generate', () => post('dataset/create', { ...meta(), mode: $('strategy').value, selector: $('selector').value, seed: $('seed').value, name: $('dataset-name').value, start: $('start-value').value, count: $('count-value').value, expected: $('expected-value').value }));
    click('custom', () => post('dataset/create', { ...meta(), name: $('dataset-name').value, rows: JSON.parse($('data-rows').value) }));
  }

  if (route === 'support') {
    const current = () => r.tickets?.find((t) => t.id === $('ticket').value);
    $('ticket').onchange = () => {
      const t = current(), last = t?.history.at(-1);
      $('ticket-title').disabled = !!t;
      $('ticket-title').value = t?.title || '';
      $('ticket-severity').value = last?.severity || 'Medium';
      $('ticket-case').value = t?.case || '';
      $('ticket-defect').value = t?.defect || '';
      $('ticket-frame').value = t?.frame ? t.attempt + '/' + t.frame : '';
      $('owner').value = last?.owner || '';
      $('severity-rank').value = last?.priority || 'P2';
      $('ticket-status').value = last?.status || 'Open';
      $('timeline').innerHTML = t
        ? `<div style="display:grid;gap:8px;margin-top:12px;">
            ${t.history.map((h, i) => `
              <div style="padding:10px 12px;border-radius:8px;background:var(--bg-elevated);border:1px solid var(--border-hairline);">
                <div class="row" style="margin:0 0 6px;justify-content:space-between;">
                  <div class="row" style="margin:0;">
                    <span class="kbd-chip">#${i + 1}</span>
                    <span class="status-pill" data-tone="${h.status === 'Resolved' ? 'verified' : 'active'}">${esc(h.status)}</span>
                    <span class="status-pill" data-tone="warning">${esc(h.priority)} · ${esc(h.severity || '')}</span>
                    <strong>${esc(h.owner || 'Unassigned')}</strong>
                  </div>
                  <small class="muted-note" style="font-family:var(--font-mono);">${h.at ? esc(new Date(h.at * 1000).toLocaleString()) : ''}</small>
                </div>
                <p style="margin:0;font-size:13px;">${esc(h.note || '')}</p>
              </div>
            `).join('')}
          </div>`
        : '';
    };
    $('ticket').onchange();
    click('ticket', () => post('ticket', {
      id: $('ticket').value, title: $('ticket-title').value, version: current()?.history.length,
      case: $('ticket-case').value, defect: $('ticket-defect').value, severity: $('ticket-severity').value,
      attempt: $('ticket-frame').value.split('/')[0], frame: $('ticket-frame').value.split('/')[1],
      priority: $('severity-rank').value, status: $('ticket-status').value, owner: $('owner').value, note: $('ticket-note').value,
    }));
  }

  click('probe', () => post('probe', {}));
  click('devices', () => post('devices', {}));
  click('draft', () => confirm('Create this draft in the configured Outlook account?') && post('draft', { kind: r.mail_preview.kind, id: r.mail_preview.id, confirmed: true }));
  click('queue', () => confirm('Authorize one scheduled Outlook summary at the reviewed UTC time?') && post('queue', { kind: 'Summary', id: r.mail_preview.id, confirmed: true }));
  if ($('mail-attachment')) {
    const preview = r.mail_preview;
    const caps = r.outlook_capabilities;
    const review = $('mail-reviewed');
    if (preview) {
      $('mail-action').value = preview.action || 'draft';
      $('mail-kind').value = preview.kind;
      $('mail-attachment').value = preview.attachment?.kind || 'none';
      if (preview.sendAt) {
        const date = new Date(preview.sendAt);
        $('send-at').value = new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
      }
    }
    const buttons = () => {
      for (const [id, op] of [['send', 'mail'], ['draft', 'draft'], ['queue', 'queue']]) {
        const button = $('tool-' + id);
        if (button) button.disabled = !review?.checked || op !== preview?.action || !caps?.[op] || caps.scope !== preview.target ||
          Date.now() / 1000 >= Math.min(preview.at, caps.at) + 900;
      }
    };
    const syncOptions = () => {
      const scheduled = $('mail-action').value === 'queue';
      $('send-at').disabled = !scheduled;
      if (!scheduled) $('send-at').value = '';
      $('mail-kind').disabled = scheduled;
      if (scheduled) $('mail-kind').value = 'Summary';
      $('mail-attachment').disabled = $('mail-kind').value !== 'Report';
      if ($('mail-attachment').disabled) $('mail-attachment').value = 'none';
    };
    syncOptions();
    for (const id of ['mail-action', 'mail-kind', 'send-at', 'mail-attachment']) $(id).oninput = () => {
      syncOptions();
      if (review) { review.checked = false; review.disabled = true; }
      buttons();
    };
    if (review) {
      review.onchange = buttons;
      const remaining = (Math.min(preview.at, caps?.at || 0) + 900) * 1000 - Date.now();
      if (remaining > 0) mailExpiryTimer = setTimeout(() => { if (review.isConnected) buttons(); }, Math.ceil(remaining));
    }
    buttons();
  }
  click('preview', () => post('preview', { action: $('mail-action').value, sendAt: $('send-at').value ? new Date($('send-at').value).toISOString() : '', attachment: $('mail-attachment').value, kind: $('mail-kind').value }));
  click('send', () => confirm('Send this preview to the configured Outlook recipient?') && post('mail', { id: r.mail_preview.id, kind: r.mail_preview.kind, confirmed: true }));
  click('schedule', () => post('schedule', { review: true, capture: $('capture-view').checked, operation: $('device-action').value, title: $('notification').value, content: $('content-check').value }));
  click('confirm-schedule', () => confirm('Schedule the displayed reviewed assertion on that exact target?') && post('schedule', { operation: 'confirm', id: r.notification_review.id, confirmed: true }));
  click('unschedule', () => post('schedule', { operation: 'cancel' }));
  click('mobile', () => confirm('Perform the selected Android action on the configured device?') && post('mobile', { operation: $('device-action').value, title: $('notification').value, content: $('content-check').value, activity: $('activity-check').value, confirmed: true }));
}
