/**
 * AEROTEST OPS — General Utilities, Syntax Highlighting, Diffing & Downloads
 */

import { escapeHtml } from './sanitize.js';

export function uid(prefix = 'id') {
  return `${prefix}-${Math.random().toString(36).slice(2, 8)}-${Date.now().toString(36).slice(-4)}`;
}

export function debounce(fn, wait = 180) {
  let t;
  return (...args) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...args), wait);
  };
}

export function formatDuration(ms) {
  const totalSec = Math.max(0, Math.floor((ms || 0) / 1000));
  const hrs = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  if (hrs > 0) {
    return `${String(hrs).padStart(2, '0')}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
  }
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function formatNumber(n) {
  return new Intl.NumberFormat('en-US').format(Math.round(n || 0));
}

export function formatCurrency(usd) {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 3, maximumFractionDigits: 4 }).format(usd || 0);
}

export function formatTimestamp(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function downloadTextFile(filename, content, mime = 'text/plain;charset=utf-8') {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function toCsv(rows, columns) {
  const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
  const header = columns.map((c) => esc(c.label)).join(',');
  const body = rows.map((r) => columns.map((c) => esc(r[c.key])).join(',')).join('\n');
  return `${header}\n${body}`;
}

/**
 * Single-pass deterministic syntax highlighter for Python, Java, XML, and Gherkin.
 * Escapes every token individually so regex passes never corrupt inserted HTML spans.
 */
export function highlightCode(source, language = 'python', searchQuery = '') {
  const lines = String(source || '').split('\n');
  const q = (searchQuery || '').trim().toLowerCase();

  const pyKeywords = new Set(['def', 'class', 'import', 'from', 'as', 'return', 'assert', 'with', 'if', 'elif', 'else', 'for', 'in', 'try', 'except', 'finally', 'raise', 'async', 'await', 'True', 'False', 'None', 'pass', 'yield', 'lambda']);
  const javaKeywords = new Set(['public', 'private', 'protected', 'class', 'interface', 'extends', 'implements', 'import', 'package', 'void', 'return', 'new', 'static', 'final', 'try', 'catch', 'throw', 'throws', 'if', 'else', 'for', 'while', 'boolean', 'int', 'String', 'true', 'false', 'null']);
  const gherkinKeywords = new Set(['Feature', 'Background', 'Scenario', 'Given', 'When', 'Then', 'And', 'But', 'Examples']);

  const highlightSearch = (escapedChunk) => {
    if (!q) return escapedChunk;
    const escQ = escapeHtml(q).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return escapedChunk.replace(new RegExp(`(${escQ})`, 'gi'), '<mark style="background:var(--accent-amber);color:#000;padding:0 2px;border-radius:2px;">$1</mark>');
  };

  // Single-pass token scanner on raw (unescaped) line text
  const tokenRegex = /(#.*$|\/\/.*$|"""[\s\S]*?"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|@[A-Za-z_][A-Za-z0-9_.]*|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b)/g;

  return lines.map((rawLine) => {
    if (language === 'xml') {
      const xmlRegex = /(<!--[\s\S]*?-->|<\/?[A-Za-z0-9_:-]+|\/?>|"[^"]*")/g;
      let out = '';
      let last = 0;
      for (const m of rawLine.matchAll(xmlRegex)) {
        out += highlightSearch(escapeHtml(rawLine.slice(last, m.index)));
        const tok = m[0];
        const cls = tok.startsWith('<!--') ? 'syn-cmt' : tok.startsWith('"') ? 'syn-str' : 'syn-kw';
        out += `<span class="${cls}">${highlightSearch(escapeHtml(tok))}</span>`;
        last = m.index + tok.length;
      }
      out += highlightSearch(escapeHtml(rawLine.slice(last)));
      return out;
    }

    let out = '';
    let last = 0;
    for (const m of rawLine.matchAll(tokenRegex)) {
      out += highlightSearch(escapeHtml(rawLine.slice(last, m.index)));
      const tok = m[0];
      let cls = '';

      if ((language === 'python' || language === 'gherkin') && tok.startsWith('#')) {
        cls = 'syn-cmt';
      } else if (language === 'java' && tok.startsWith('//')) {
        cls = 'syn-cmt';
      } else if (tok.startsWith('"') || tok.startsWith("'")) {
        cls = 'syn-str';
      } else if (tok.startsWith('@')) {
        cls = 'syn-cls';
      } else if (/^\d/.test(tok)) {
        cls = 'syn-num';
      } else if (
        (language === 'python' && pyKeywords.has(tok)) ||
        (language === 'java' && javaKeywords.has(tok)) ||
        (language === 'gherkin' && gherkinKeywords.has(tok))
      ) {
        cls = 'syn-kw';
      }

      const safeTok = highlightSearch(escapeHtml(tok));
      out += cls ? `<span class="${cls}">${safeTok}</span>` : safeTok;
      last = m.index + tok.length;
    }
    out += highlightSearch(escapeHtml(rawLine.slice(last)));
    return out;
  }).join('\n');
}

/**
 * Simple readable line diff between original and revised text.
 */
export function computeLineDiff(beforeText, afterText) {
  const a = String(beforeText || '').split('\n');
  const b = String(afterText || '').split('\n');
  const max = Math.max(a.length, b.length);
  const diff = [];
  for (let i = 0; i < max; i++) {
    const left = a[i];
    const right = b[i];
    if (left === right) {
      if (left !== undefined) diff.push({ type: 'ctx', line: i + 1, text: left });
    } else {
      if (left !== undefined) diff.push({ type: 'del', line: i + 1, text: left });
      if (right !== undefined) diff.push({ type: 'add', line: i + 1, text: right });
    }
  }
  return diff;
}

export async function copyToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    return ok;
  }
}
