import { api } from './services/liveApi.js';
import { icon } from './core/icons.js';

let dispose;
export function unmountStudio() { dispose?.(); dispose = null; }

const renderedLineKeys = new WeakMap();

function renderLines(pre, lines) {
  const keys = lines.map((line) => JSON.stringify([line.at, line.stream, line.text]));
  const previous = renderedLineKeys.get(pre) || [];
  const append = previous.length <= keys.length && previous.every((key, i) => key === keys[i]);
  if (append && previous.length === keys.length) return;
  const bottom = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 12;
  if (!append) pre.replaceChildren();
  for (const l of lines.slice(append ? previous.length : 0)) {
    pre.append(new Date(l.at * 1000).toLocaleTimeString() + ' ' + l.stream + ' ');
    let color = l.stream === 'stderr' ? '#ea6979' : 'inherit';
    for (const part of l.text.split(/(\x1b\[\d+m)/)) {
      if (part.startsWith('\x1b[')) {
        color = ({ '32': '#38b989', '31': '#ea6979', '33': '#d99e26' })[part.slice(2, -1)] || 'inherit';
        continue;
      }
      const span = document.createElement('span');
      span.style.color = color;
      span.textContent = part;
      pre.append(span);
    }
    pre.append('\n');
  }
  renderedLineKeys.set(pre, keys);
  if (bottom) pre.scrollTop = pre.scrollHeight;
}

export function mountStudio(rid) {
  const root = document.getElementById('live-studio');
  if (!root) return;
  const el = (k) => root.querySelector('#ls-' + k);
  const ops = (names) => names.split(' ').map((k) => `<button type="button" class="btn btn-sm" data-op="${k}">${k}</button>`).join(' ');

  root.className = 'card-live';
  root.innerHTML = `
    <div class="card-head">
      <h2>${icon('monitor', 16)} Live Execution Studio · Browser &amp; Diagnostic Console</h2>
      <div class="topbar-group">
        <span class="status-pill" id="ls-status" data-tone="idle">No session</span>
        <button type="button" class="btn btn-sm" id="ls-studio-fs" title="Fullscreen Studio">${icon('maximize', 13)} Fullscreen Studio</button>
      </div>
    </div>

    <div class="ls-studio-bar">
      <div class="row">
        <button type="button" class="btn btn-sm btn-primary" id="ls-open">${icon('globe', 13)} Open authorized browser</button>
        <select id="ls-command" aria-label="Diagnostic command">
          <option>python diagnostics</option>
          <option>python --version</option>
          <option>java -version</option>
          <option>javac -version</option>
          <option>mvn --version</option>
        </select>
        <button type="button" class="btn btn-sm" id="ls-start">${icon('terminal', 13)} Start console</button>
        <select id="ls-list" aria-label="Sessions"></select>
      </div>
      <div class="row">
        <button type="button" class="btn btn-sm btn-danger" id="ls-stop" hidden>${icon('stop', 13)} Stop session</button>
        <button type="button" class="btn btn-sm" id="ls-ai" hidden>${icon('sparkles', 13)} Diagnose with Copilot</button>
      </div>
    </div>

    <div id="ls-error" role="alert"></div>

    <section id="ls-web" class="ls-pane" hidden>
      <div class="ls-pane-header">
        <span class="ls-pane-title">${icon('monitor', 13)} Integrated Live Browser</span>
        <div class="row" style="margin:0;">
          <button type="button" class="btn btn-sm" data-vp="1280x720" title="Desktop 1280×720">${icon('monitor', 12)} Desktop</button>
          <button type="button" class="btn btn-sm" data-vp="768x1024" title="Tablet 768×1024">${icon('tablet', 12)} Tablet</button>
          <button type="button" class="btn btn-sm" data-vp="390x844" title="Mobile 390×844">${icon('mobile', 12)} Mobile</button>
        </div>
      </div>
      <div id="ls-browser-controls">
        ${ops('observe interactive back forward reload home new next close')}
        <button type="button" class="btn btn-sm" id="ls-size">Resize viewport</button>
        <label style="display:inline-flex;align-items:center;gap:5px;padding:3px 8px;border-radius:6px;background:var(--bg-elevated);border:1px solid var(--border-subtle);cursor:pointer;">
          <input type="checkbox" id="ls-pick"> Inspect
        </label>
      </div>
      <canvas tabindex="0" aria-label="Live browser" style="width:100%;display:block"></canvas>
      <details open style="margin-top:12px;">
        <summary style="cursor:pointer;font-family:var(--font-mono);font-size:12px;font-weight:600;color:var(--accent-teal);">DevTools · locator, DOM and events</summary>
        <div class="ls-devtools-grid">
          <div id="ls-tree" aria-label="DOM tree"></div>
          <pre id="ls-tools" aria-label="Inspector details"></pre>
        </div>
      </details>
    </section>

    <section id="ls-shell" class="ls-pane" hidden>
      <div class="ls-pane-header">
        <span class="ls-pane-title">${icon('terminal', 13)} Authorized Diagnostic Console</span>
        <div class="row" style="margin:0;">
          <input id="ls-search" type="search" placeholder="Search output" style="min-width:160px;">
          <select id="ls-errors" aria-label="Diagnostic error"></select>
          <button type="button" class="btn btn-sm" id="ls-resize">Resize console</button>
          <button type="button" class="btn btn-sm" id="ls-export">${icon('download', 12)} Export</button>
        </div>
      </div>
      <pre id="ls-log" class="log-live" style="overflow:auto;white-space:pre-wrap"></pre>
      <div class="row" style="margin-bottom:0;">
        <input id="ls-line" autocomplete="off" placeholder="help, runtime, packages, platform, exit" style="flex:1;min-width:220px;font-family:var(--font-mono);">
        <button type="button" class="btn btn-sm btn-primary" id="ls-send">${icon('send', 12)} Send</button>
      </div>
    </section>

    <p id="ls-answer" class="muted-note" style="margin-top:10px;"></p>
  `;

  let sid, ack = 0, alive = true, timer, next = 0, history = [], idx = 0, signature = '', details;
  const canvas = root.querySelector('canvas');
  const list = el('list');
  const path = 'studio/runs/' + rid;
  dispose = () => { alive = false; clearTimeout(timer); };
  const fail = (e) => { el('error').textContent = e.message; };

  el('studio-fs').onclick = () => {
    if (document.fullscreenElement === root) document.exitFullscreen?.();
    else root.requestFullscreen?.();
  };

  function select(id) {
    sid = id; ack = 0; next = 0; details = null;
    canvas.width = 1; canvas.height = 1;
    canvas.classList.remove('is-interactive');
    for (const k of ['tools', 'log', 'answer', 'error']) el(k).textContent = '';
    renderedLineKeys.delete(el('log'));
    el('web').hidden = el('shell').hidden = true;
  }

  list.onchange = () => select(list.value);

  async function start(kind) {
    try { select((await api(path, 'POST', { kind, command: el('command').value })).id); }
    catch (e) { fail(e); }
  }

  el('open').onclick = () => start('browser');
  el('start').onclick = () => start('terminal');

  const control = (op, data = {}) => {
    if (!sid) return;
    el('error').textContent = '';
    return api('studio/' + sid + '/control', 'POST', { op, ...data }).catch(fail);
  };

  root.querySelectorAll('[data-op]').forEach((b) => { b.onclick = () => control(b.dataset.op); });
  root.querySelectorAll('[data-vp]').forEach((b) => {
    b.onclick = () => {
      const [width, height] = b.dataset.vp.split('x').map(Number);
      control('resize', { width, height });
    };
  });
  el('stop').onclick = () => control('stop');
  el('size').onclick = () => control('resize', canvas.width > 900 ? { width: 390, height: 844 } : { width: 1280, height: 720 });

  canvas.onclick = (e) => {
    canvas.focus();
    control(el('pick').checked ? 'inspect' : 'click', {
      x: Math.floor(e.offsetX * canvas.width / canvas.clientWidth),
      y: Math.floor(e.offsetY * canvas.height / canvas.clientHeight),
    });
  };
  canvas.onwheel = (e) => { if (details?.frame?.interactive) { e.preventDefault(); control('wheel', { delta: Math.round(e.deltaY) }); } };
  canvas.onkeydown = (e) => {
    if (details?.frame?.interactive && /^(?:\d|Enter|Arrow\w+|Backspace|Escape| )$/.test(e.key)) {
      e.preventDefault(); control('key', { key: e.key === ' ' ? 'Space' : e.key });
    }
  };

  const line = el('line');
  el('send').onclick = () => {
    if (!/^(help|runtime|platform|packages|exit)$/.test(line.value)) return fail(Error('Use a listed diagnostic command'));
    history.push(line.value); idx = history.length;
    control('stdin', { line: line.value }); line.value = '';
  };
  line.onkeydown = (e) => {
    if (e.key === 'Enter') el('send').click();
    if (e.ctrlKey && e.key === 'c') control('stop');
    if (['ArrowUp', 'ArrowDown'].includes(e.key)) {
      idx = Math.min(history.length, Math.max(0, idx + (e.key === 'ArrowUp' ? -1 : 1)));
      line.value = history[idx] || '';
    }
  };

  el('resize').onclick = () => control('resize', { cols: Math.floor(root.clientWidth / 9), rows: details?.size[1] === 24 ? 12 : 24 });
  el('export').onclick = () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([el('log').textContent], { type: 'text/plain' }));
    a.download = 'diagnostics.txt'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  el('ai').onclick = async () => {
    if (!details) return;
    try {
      const reply = await api('helpdesk/chat', 'POST', {
        run_id: rid,
        message: 'Diagnose the latest run and local session. ' + JSON.stringify({
          exit: details.exit,
          errors: el('errors').value || details.lines.filter((l) => l.stream === 'stderr').slice(-4).map((l) => l.text),
          events: details.frame?.events.slice(-5).map(({ at, ...rest }) => rest),
        }),
        context_chips: ['attempts'],
      });
      el('answer').textContent = reply.content;
    } catch (e) { fail(e); }
  };

  async function poll() {
    let delay = document.hidden ? 1400 : 180;
    try {
      if (Date.now() >= next) {
        const { sessions } = await api(path);
        const key = JSON.stringify(sessions);
        if (signature !== key) {
          signature = key;
          list.replaceChildren(...sessions.map((s) => new Option(s.kind + ' ' + s.id.slice(0, 5) + ' · ' + s.status, s.id)));
          if (!sessions.some((s) => s.id === sid)) select(sessions.at(-1)?.id);
          list.value = sid || '';
        }
        next = Date.now() + 1000;
      }
      if (!sid) {
        el('status').textContent = 'No session';
        el('status').dataset.tone = 'idle';
        return;
      }
      const id = sid, s = await api('studio/' + sid + '?ack=' + ack);
      if (!alive || id !== sid) return;
      details = { ...s, frame: s.frame || details?.frame };
      const f = s.frame, term = s.kind === 'terminal', done = ['closed', 'failed'].includes(s.status);
      el('web').hidden = term || done;
      el('shell').hidden = !term;
      el('browser-controls').hidden = false;
      el('stop').hidden = done || s.kind === 'automation' || s.kind === 'selenium';
      el('ai').hidden = false;
      if (term || done || s.status !== 'running' || el('status').dataset.session !== id) {
        el('status').textContent = s.status + (s.exit != null ? ' · exit ' + s.exit : '');
        el('status').dataset.tone = s.status === 'running' ? 'running' : s.status === 'failed' ? 'failed' : 'idle';
      }
      if (term) {
        const pre = el('log');
        pre.style.maxHeight = s.size[1] * 1.4 + 'em';
        pre.style.maxWidth = s.size[0] + 'ch';
        const query = el('search').value.toLowerCase();
        renderLines(pre, s.lines.filter((l) => l.text.toLowerCase().includes(query)));
        const errors = el('errors'), items = s.lines.filter((l) => l.stream === 'stderr').map((l) => l.text);
        if (errors.dataset.items !== JSON.stringify(items)) {
          errors.dataset.items = JSON.stringify(items);
          errors.replaceChildren(new Option('Latest errors', ''), ...items.map((t) => new Option(t, t)));
        }
      }
      if (f) {
        const img = new Image();
        img.src = 'data:image/' + (f.format || 'jpeg') + ';base64,' + f.jpeg;
        await img.decode();
        if (!alive || id !== sid) return;
        el('status').dataset.session = id;
        canvas.width = img.width; canvas.height = img.height;
        canvas.classList.toggle('is-interactive', Boolean(f.interactive || el('pick').checked));
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0);
        if (f.element) {
          ctx.strokeStyle = '#14b8a6';
          ctx.lineWidth = 3;
          ctx.strokeRect(...f.element.box);
        }
        el('status').textContent = (f.interactive ? 'Interactive' : 'Observe') + ' · tab ' + f.tab + '/' + f.tabs + ' · ' + img.width + '×' + img.height + ' · frame ' + f.seq;
        el('status').dataset.tone = f.interactive ? 'running' : 'connected';
        root.querySelector('[data-op="observe"]')?.classList.toggle('is-active', !f.interactive);
        root.querySelector('[data-op="interactive"]')?.classList.toggle('is-active', Boolean(f.interactive));
        el('tools').textContent = [new Date(f.at * 1000).toISOString(), f.test || '', f.step ?? '', f.element, ...f.events.slice().reverse(), ...f.dom].map((v) => JSON.stringify(v)).join('\n');
        const tree = el('tree'), key = JSON.stringify(f.dom);
        if (tree.dataset.key !== key) {
          tree.dataset.key = key;
          tree.replaceChildren(...f.dom.map((node) => {
            const button = document.createElement('button'), [x, y, w, h] = node.box;
            button.className = 'btn btn-sm';
            button.style.cssText = 'display:block;width:100%;text-align:left;margin:3px 0;margin-left:' + Math.min(node.depth, 8) * 0.65 + 'em;font-family:var(--font-mono);font-size:11px;';
            button.textContent = node.tag + ' ' + (node.role || '') + ' ' + node.xpath;
            button.title = node.css;
            button.disabled = !w || !h || x + w / 2 < 0 || y + h / 2 < 0 || x + w / 2 >= img.width || y + h / 2 >= img.height;
            button.onclick = () => control('inspect', { x: Math.floor(x + w / 2), y: Math.floor(y + h / 2) });
            return button;
          }));
        }
        ack = f.seq;
      }
      if (done) delay = 900;
    } catch (e) {
      el('status').textContent = 'Reconnecting · ' + e.message;
      el('status').dataset.tone = 'warning';
      delay = 1500;
      next = 0;
    } finally {
      if (alive) timer = setTimeout(poll, delay);
    }
  }
  poll();
}
