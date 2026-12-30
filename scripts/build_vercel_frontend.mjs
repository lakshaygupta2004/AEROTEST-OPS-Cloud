import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

// Vercel serves the existing public demo as static HTML/ES modules. The
// protected live workspace stays on the Flask origin (see vercel.json).
const root = resolve(process.cwd());
const output = resolve(root, 'dist-vercel');
let html = readFileSync(resolve(root, 'templates/index.html'), 'utf8');

// Resolve the deliberately small set of template expressions used in the
// existing public demo. Unknown server-rendered constructs fail the build.
html = html.replace(/\{%\s*if live\s*%\}([\s\S]*?)(?:\{%\s*else\s*%\}([\s\S]*?))?\{%\s*endif\s*%\}/g, (_, live, demo) => demo ?? '');
html = html.replace(/\{\{\s*'true' if cloud_mode else 'false'\s*\}\}/g, 'true');
html = html.replace(/\{\{\s*url_for\('static', filename=\('js\/live\.js' if live else 'js\/app\.js'\)\)\s*\}\}/g, '/static/js/app.js');
html = html.replace(/\{\{\s*url_for\('static', filename='([^']+)'\)\s*\}\}/g, '/static/$1');
if (/\{\{|\{%|\{#/.test(html)) throw new Error('Unresolved template expression; update the public demo renderer.');
if (!html.includes('/static/js/app.js') || html.includes('/static/js/live.js') || html.includes('id="new-run-dialog"')) {
  throw new Error('Public build must contain the demo shell only.');
}
for (const match of html.matchAll(/(?:src|href)="(\/static\/[^"?#]+)"/g)) {
  if (!existsSync(resolve(root, match[1].slice(1)))) throw new Error(`Missing frontend asset: ${match[1]}`);
}
rmSync(output, { recursive: true, force: true });
mkdirSync(output, { recursive: true });
cpSync(resolve(root, 'static'), resolve(output, 'static'), { recursive: true });
writeFileSync(resolve(output, 'index.html'), html);
console.log('Built the original static AEROTEST OPS demo; private execution remains on Render.');
