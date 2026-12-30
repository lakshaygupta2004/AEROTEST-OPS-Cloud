/**
 * AEROTEST OPS — Sanitization, Safe Markdown Renderer & Secret Masking
 * Treats all AI outputs and user text as untrusted data.
 */

export function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/**
 * Mask secret patterns so raw credentials never appear in logs, previews, or AI requests.
 */
export const SECRET_PATTERNS = [
  { id: 'openai_key', label: 'OpenAI / API Key', regex: /\b(sk-[A-Za-z0-9_-]{12,}|AIza[0-9A-Za-z_-]{20,}|ghp_[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16})\b/g },
  { id: 'jwt_token', label: 'Bearer / Access Token', regex: /\b(eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.?[A-Za-z0-9_-]*|Bearer\s+(?!\[REDACTED_)[A-Za-z0-9._-]{12,})\b/gi },
  { id: 'password_kv', label: 'Inline Password', regex: /\b(password|passwd|pwd|passphrase)\s*[:=]\s*(?!\[REDACTED_)([^\s,;'"`]{3,})/gi },
  { id: 'secret_kv', label: 'API Secret / Token', regex: /\b(api[_-]?key|access[_-]?token|client[_-]?secret|jira[_-]?token)\s*[:=]\s*(?!\[REDACTED_)([^\s,;'"`]{4,})/gi },
  { id: 'private_key', label: 'Private Key Block', regex: /-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----/g },
];

export function redactSecrets(input) {
  let out = String(input || '');
  out = out.replace(/\b(sk-[A-Za-z0-9_-]{12,}|AIza[0-9A-Za-z_-]{20,}|ghp_[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16})\b/g, '[REDACTED_API_KEY]');
  out = out.replace(/\b(eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.?[A-Za-z0-9_-]*|Bearer\s+(?!\[REDACTED_)[A-Za-z0-9._-]{12,})\b/gi, '[REDACTED_TOKEN]');
  out = out.replace(/\b(password|passwd|pwd|passphrase)(\s*[:=]\s*)(?!\[REDACTED_)([^\s,;'"`]{3,})/gi, '$1$2[REDACTED_PASSWORD]');
  out = out.replace(/\b(api[_-]?key|access[_-]?token|client[_-]?secret|jira[_-]?token)(\s*[:=]\s*)(?!\[REDACTED_)([^\s,;'"`]{4,})/gi, '$1$2[REDACTED_SECRET]');
  out = out.replace(/-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----/g, '[REDACTED_PRIVATE_KEY]');
  return out;
}

export const CREDENTIAL_MASK = '••••••••';

/**
 * Strictly safe Markdown renderer for AEROTEST AI Copilot outputs.
 * Escapes HTML first, then converts whitelisted safe constructs:
 * fenced code blocks, Markdown tables, inline code, bold, lists, and paragraphs.
 */
export function renderSafeMarkdown(rawText) {
  const escaped = escapeHtml(rawText || '');
  const codeBlocks = [];

  // 1. Extract fenced code blocks safely
  let processed = escaped.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_, lang, code) => {
    const idx = codeBlocks.length;
    const safeLang = escapeHtml(lang || 'text');
    codeBlocks.push(
      `<div class="md-code-wrap" style="position:relative;margin:8px 0;">
         <div style="display:flex;justify-content:space-between;align-items:center;padding:4px 8px;background:var(--bg-subtle);border:1px solid var(--border-hairline);border-bottom:none;border-radius:6px 6px 0 0;font-size:10px;color:var(--text-muted);">
           <span class="mono">${safeLang}</span>
           <button type="button" class="btn btn-ghost btn-sm" data-copy-code="${idx}" style="height:20px;padding:0 6px;font-size:10px;">Copy</button>
         </div>
         <pre style="margin:0;border-radius:0 0 6px 6px;"><code data-code-block="${idx}">${code.trimEnd()}</code></pre>
       </div>`
    );
    return `@@CODEBLOCK_${idx}@@`;
  });

  // 2. Convert safe GFM-style Markdown tables (formatting inline code & bold inside cells)
  const formatCell = (cell) =>
    cell
      .replace(/`([^`]+)`/g, '<code style="padding:1px 4px;border-radius:4px;background:var(--bg-code);border:1px solid var(--border-hairline);font-size:10.5px;">$1</code>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');

  const tableBlocks = [];
  processed = processed.replace(
    /(^\|.+\|\n\|[\s:|-]+\|\n(?:\|.+\|(?:\n|$))+)/gm,
    (tbl) => {
      const rows = tbl.trim().split('\n').map((r) => r.replace(/^\||\|$/g, '').split('|').map((c) => c.trim()));
      if (rows.length < 3) return tbl;
      const head = rows[0].map((h) => `<th>${formatCell(h)}</th>`).join('');
      const body = rows.slice(2).map((r) => `<tr>${r.map((c) => `<td>${formatCell(c)}</td>`).join('')}</tr>`).join('');
      const idx = tableBlocks.length;
      tableBlocks.push(`<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`);
      return `@@TABLEBLOCK_${idx}@@`;
    }
  );

  // 3. Inline formatting
  processed = processed
    .replace(/`([^`]+)`/g, '<code style="padding:1px 5px;border-radius:4px;background:var(--bg-code);border:1px solid var(--border-hairline);font-size:11px;">$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/^\s*[-*]\s+(.+)$/gm, '<li>$1</li>');

  processed = processed.replace(/(<li>[\s\S]*?<\/li>(\n|$))+/g, (match) => `<ul style="margin:6px 0 6px 18px;padding:0;">${match}</ul>`);

  processed = processed
    .split(/\n{2,}/)
    .map((para) => {
      if (para.startsWith('<ul') || para.includes('@@CODEBLOCK_') || para.includes('@@TABLEBLOCK_')) return para;
      return `<p style="margin:4px 0;">${para.replace(/\n/g, '<br/>')}</p>`;
    })
    .join('');

  codeBlocks.forEach((html, idx) => { processed = processed.replace(`@@CODEBLOCK_${idx}@@`, html); });
  tableBlocks.forEach((html, idx) => { processed = processed.replace(`@@TABLEBLOCK_${idx}@@`, html); });

  return processed;
}
