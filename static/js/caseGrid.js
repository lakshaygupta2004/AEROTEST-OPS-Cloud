// Edit the same document sent for revision locking. Never store separate drafts.
// Legacy markers are projected into the editor only. Saving creates a new revision.
import { oracleEditor, reviewReason } from './oracleEditor.js';
export function uiDraft(item, linked = false) {
  if (item.assertions?.length || item.assertion_review) return { ...item, expected_ui_text: item.expected_ui_text ?? '' };
  if (Object.hasOwn(item, 'expected_ui_text')) return item;
  const text = String(item.expected ?? '');
  if (linked) return { ...item, expected_ui_text: text };
  const match = text.match(/^([\s\S]*?)\nUI text = ("[^\n]*")$/);
  if (match) {
    try {
      const value = JSON.parse(match[2]);
      if (typeof value === 'string') return { ...item, expected: match[1], expected_ui_text: value };
    } catch { /* Request clarification in the editor. */ }
  }
  return { ...item, expected_ui_text: /^\S+$/.test(text) ? text : '' };
}

export function mountCases(source, host, report, links = {}) {
  const fields = ['id', 'title', 'requirement', 'scenario', 'preconditions', 'steps', 'data', 'expected', 'expected_ui_text', 'suite', 'technique', 'priority', 'severity'];
  const labels = { expected: 'Business expectation', expected_ui_text: 'Expected UI Text' };
  const initial = source.value;
  const approve = document.getElementById('approve-documents');
  const reminder = document.createElement('p');
  reminder.setAttribute('role', 'status');
  function review() {
    const issues = new Map();
    for(const c of doc.cases){
      const reason=reviewReason(c);
      if(reason)issues.set(reason,[...(issues.get(reason)||[]), c.id || 'New case']);
    }
    const dirty = source.value !== initial;
    reminder.style.whiteSpace='pre-line';
    reminder.textContent = issues.size
      ? [...issues].map(([reason,ids])=>ids.join(', ')+' — '+reason).join('\n')
      : dirty ? 'Save cases before approving the new revision.' : '';
    if (approve) approve.disabled = dirty || !!issues.size;
  }
  const choices = {
    suite: ['Smoke', 'Sanity', 'Regression', 'Functional', 'Integration'],
    technique: ['Positive', 'Negative', 'Boundary', 'Equivalence', 'Functional', 'Integration'],
    priority: ['P0', 'P1', 'P2', 'P3', 'P4'],
    severity: ['S1', 'S2', 'S3', 'S4', 'S5'],
  };
  let doc;
  const undo = [];
  function save() {
    undo.push(source.value);
    if (undo.length > 30) undo.shift();
    source.value = JSON.stringify(doc, null, 2);
    review();
  }
  function draw() {
    host.replaceChildren();
    try {
      doc = JSON.parse(source.value);
      if (!Array.isArray(doc.cases) || doc.cases.some((c) => !c || typeof c !== 'object' || Array.isArray(c))) {
        throw Error('Expected test case records');
      }
    } catch (e) {
      report(e.message);
      return;
    }
    doc.cases = doc.cases.map(c => uiDraft(c, !!links[c.id]));
    review();
    const bar = document.createElement('div');
    bar.className = 'row';
    bar.style.justifyContent = 'space-between';

    const left = document.createElement('div');
    left.className = 'row';
    left.style.margin = '0';

    const add = document.createElement('button');
    add.id = 'case-add';
    add.type = 'button';
    add.className = 'btn btn-sm btn-primary';
    add.textContent = 'Add test case';
    add.onclick = () => {
      doc.cases.push(Object.fromEntries(fields.map((k) => [k, choices[k]?.[0] ?? (k === 'steps' ? [] : '')])));
      save();
      draw();
      host.querySelector('tbody tr:last-child textarea')?.focus();
    };

    const revert = document.createElement('button');
    revert.type = 'button';
    revert.className = 'btn btn-sm';
    revert.textContent = 'Undo edit';
    revert.disabled = !undo.length;
    revert.onclick = () => {
      if (undo.length) {
        source.value = undo.pop();
        draw();
      }
    };

    const filter = document.createElement('input');
    filter.type = 'search';
    filter.placeholder = 'Filter test cases';
    filter.style.minWidth = '220px';

    const countBadge = document.createElement('span');
    countBadge.className = 'status-pill';
    countBadge.dataset.tone = 'active';
    const checks = doc.cases.reduce((n,c)=>n+(c.assertions?.length || 0),0);
    countBadge.textContent = `${doc.cases.length} cases` + (checks ? ` · ${checks} structured checks` : '');

    left.append(add, revert, filter);
    bar.append(left, countBadge);

    const wrap = document.createElement('div');
    wrap.className = 'table-wrap';
    const table = document.createElement('table');
    wrap.append(table);
    host.append(bar, reminder, wrap);

    const head = table.createTHead().insertRow();
    for (const k of fields) {
      const th = document.createElement('th');
      const sort = document.createElement('button');
      sort.type = 'button';
      sort.className = 'btn btn-sm btn-ghost';
      sort.style.cssText = 'padding:2px 6px;font-family:var(--font-mono);font-size:11px;text-transform:uppercase;';
      sort.textContent = k==='expected_ui_text' ? 'Ordered assertions / Expected UI Text' : labels[k] || k;
      sort.onclick = () => {
        doc.cases.sort((a, b) => String(a[k]).localeCompare(String(b[k])));
        save();
        draw();
      };
      th.append(sort);
      head.append(th);
    }
    const actionTh = document.createElement('th');
    actionTh.textContent = 'Action';
    head.append(actionTh);

    const body = table.createTBody();
    filter.oninput = () => {
      let visible = 0;
      doc.cases.forEach((item, i) => {
        const hide = !JSON.stringify(Object.values(item)).toLowerCase().includes(filter.value.toLowerCase());
        body.rows[i].hidden = hide;
        if (!hide) visible += 1;
      });
      countBadge.textContent = `${visible} / ${doc.cases.length} cases`;
    };

    doc.cases.forEach((item, i) => {
      const row = body.insertRow();
      for (const k of fields) {
        const editor = document.createElement(choices[k] ? 'select' : 'textarea');
        editor.setAttribute('aria-label', (labels[k] || k) + ' ' + (i + 1));
        if (k === 'expected_ui_text') {
          editor.placeholder = 'Enter exact visible text';
          editor.required = true;
          editor.readOnly = !!links[item.id];
          if (editor.readOnly) editor.title = 'Edit the linked row in Test Data';
        }
        if (choices[k]) for (const choice of choices[k]) editor.add(new Option(choice, choice));
        editor.style.cssText = choices[k]
          ? 'min-width:6.8rem;padding:6px 8px;font-size:12px;'
          : 'min-width:10.5rem;min-height:2.2rem;height:3.2rem;padding:6px 8px;font-size:12px;';
        editor.value = Array.isArray(item[k]) ? item[k].join('\n') : item[k] ?? '';
        editor.oninput = () => {
          item[k] = k === 'steps' ? editor.value.split('\n') : editor.value;
          save();
          revert.disabled = !undo.length;
        };
        editor.onpaste = (e) => {
          const text = e.clipboardData.getData('text/plain');
          if (!text.includes('\t')) return;
          e.preventDefault();
          const rows = text.trimEnd().split(/\r?\n/).map((line) => line.split('\t'));
          const start = fields.indexOf(k);
          if (
            filter.value ||
            rows.length + i > doc.cases.length ||
            rows.some((cols) => cols.length + start > fields.length ||
              cols.some((v, j) => choices[fields[j + start]] && !choices[fields[j + start]].includes(v)))
          ) {
            return report('Clear filters and check paste dimensions and choices');
          }
          rows.forEach((cols, n) => cols.forEach((v, j) => {
            const key = fields[j + start];
            doc.cases[i + n][key] = key === 'steps' ? [v] : v;
          }));
          save();
          draw();
        };
        const cell=row.insertCell();
        if(k==='expected_ui_text' && !links[item.id])oracleEditor(cell,item,editor,()=>{save();revert.disabled=false;},draw);
        else cell.append(editor);
      }
      const actions = document.createElement('div');
      actions.style.cssText = 'display:flex;gap:5px;';
      const copy = document.createElement('button');
      copy.type = 'button';
      copy.className = 'btn btn-sm';
      copy.textContent = 'Duplicate';
      copy.onclick = () => { doc.cases.splice(i + 1, 0, { ...structuredClone(item), id: '' }); save(); draw(); };
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'btn btn-sm btn-danger';
      remove.textContent = 'Remove';
      remove.onclick = () => {
        if (confirm('Remove this case from the draft?')) {
          doc.cases.splice(i, 1);
          save();
          draw();
        }
      };
      actions.append(copy, remove);
      row.insertCell().append(actions);
    });
  }
  source.oninput = () => { if (approve) approve.disabled = true; };
  source.onchange = draw;
  draw();
}
