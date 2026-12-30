# AEROTEST OPS — Design System

> See the [local backend guide](LIVE_BACKEND.md) for startup, implemented endpoints, and storage. The [acceptance tracker](ACCEPTANCE_TRACKER.md) records current verification (`80/89` requirements verified, `9` external acceptance checks pending, `backend_implemented: false`).

## 1. Visual Identity: *Kinetic Telemetry Atelier*
AEROTEST OPS blends Swiss industrial precision with spatial AI telemetry across both the Interactive Demo Studio (`/`) and the Live Backend Workspace (`/live`)—creating a cohesive, unmistakable enterprise engineering identity independent of its logo.
- **Brand Mark (`static/assets/branding/logo-mark.svg`):** Isometric six-vertex hexagonal prism representing six synchronized agents converging on a verified central diamond.
- **Strict Visual Discipline:** Zero cartoon mascots, superheroes, robots, human-like AI avatars, gaming skins, forced aviation/cockpit clichés, emoji primary icons, or generic Bootstrap templates.
- **Honest Telemetry Principle:** Every metric, status badge, chart, and orchestration node in `/live` reflects real SQLite/backend state (`Verified`, `Configured`, `Connected`, `Unconfigured`, `Failed`, `Blocked`, `Unavailable`, `Passed`, `Failed`, `Outdated`, `Pending`). Simulated values are strictly confined to Demo Mode (`/`).

## 2. Dual-Polarity Color System (`static/css/themes.css`)
| Token Role | Obsidian Lab (Dark Default) | Alabaster Studio (Light) | Semantic Purpose |
|---|---|---|---|
| `--bg-canvas` | `#090B10` | `#F4F3EF` | Application viewport base |
| `--bg-subtle` | `#0E1118` | `#ECEAE3` | Grouped sidebar & chrome rails |
| `--bg-surface` | `#131722` | `#FFFFFF` | Primary workspace panels, cards & tables |
| `--bg-elevated` | `#191F2D` | `#FAF9F6` | Nested inspectors, KPI tiles & form inputs |
| `--terminal-bg` | `#080B11` | `#101520` | High-contrast diagnostic terminal console |
| `--text-primary` | `#F1F5F9` | `#111827` | High-contrast body & heading ink |
| `--accent-teal` | `#14B8A6` (ink `#041311`) | `#0D9488` (ink `#FFFFFF`) | Verified progress, active route & primary CTA |
| `--accent-amber` | `#F59E0B` (ink `#1C1002`) | `#D97706` (ink `#FFFFFF`) | Human approval gates, stale/unconfigured states & DEMO badges |
| `--accent-indigo` | `#6366F1` | `#4F46E5` | AI Copilot drawer, intelligence accents & negative-test PASS badges |
| `--accent-rose` | `#F43F5E` | `#E11D48` | Defects, failed/blocked states & destructive actions |
| `--accent-emerald` | `#10B981` | `#059669` | Verified capabilities, passed tests & signed-off checkpoints |

## 3. Typography, Layout & Surface Craft (`tokens.css`, `live.css`)
- **UI & Display:** `"Segoe UI Variable Display" / "Segoe UI Variable Text" / "Inter" / system-ui` (zero external font CDN calls).
- **Code & Telemetry:** `"Cascadia Code" / "Cascadia Mono" / "JetBrains Mono" / Consolas` with `font-variant-numeric: tabular-nums`.
- **Route-Aware CSS Delivery (`templates/index.html`):** `/live` directly links `live.css` and omits Demo-only `features.css` and `studio.css`, eliminating dynamic CSS injection FOUC and cutting `/live` `DOMContentLoaded` by `32.6%` (`135 ms` → `91 ms`).
- **Grouped Collapsible Navigation (`live.js`, `live.css`):** 19 workspace destinations organized into four semantic domains (`Pipeline`, `Governance & Analytics`, `Enterprise Operations`, `Platform & Security`) with inline geometric SVG icons (`core/icons.js`), live stage pills, and sidebar collapse toggle.
- **Toast & Status Placement:** Top-right toasts below the `54px` topbar in Demo Mode; single non-obstructive amber status pill in `/live` context strip.

## 4. Animation, Visualization & Interaction Inventory
| Surface / Control | Implementation | Purpose & Motion Discipline |
|---|---|---|
| **3D Launch Gate** | `launchGate.js`, `launchCanvas.js` | Interactive 3-stage hexagonal lattice + particles, DPR-capped (`1.75x`/`1.25x`), paused on `document.hidden`, instant `Reduce Motion`, `Live Backend Studio ->`, and `Skip Intro ->` controls. |
| **Six-Agent Orchestration Graph** | `orchestrationGraph.js`, `live.js`, `overview.js` | Etched dot-grid canvas with clickable SVG agent/gate nodes, Zoom In/Out/Fit controls, animated flowing dashed edges ONLY when `status === 'running'`. |
| **Clickable KPI Telemetry Strip** | `live.js`, `overview.js` | Hover-elevated (`translateY(-2px)` + teal glow) tiles wired to actual run metrics (`Designed Cases`, `Latest Pass Rate`, `Defect Findings`, `Measured Tokens`, `Human Gates`) that drill directly into corresponding workspaces. |
| **Live Execution Studio** | `studio.js`, `live.css` | Segmented browser control toolbar (`Observe`/`Interactive` active state, Desktop/Tablet/Mobile viewport presets, exact pointer coordinate mapping), high-contrast ANSI console (`#38b989`/`#ea6979`/`#d99e26`), DevTools DOM tree + JSON inspector, Fullscreen Studio toggle, and synchronized replay timeline. |
| **Dockable AI Copilot & Repair** | `live.js` (`#assistant`), `copilot.js` | Floating/dockable glass-bordered assistant drawer with context chips, Markdown chat bubbles, live streaming preview, and AI Repair accept/reject controls (preserving Gate 2 re-approval invalidation). |
| **Integration Center Grid** | `live.js`, `live.css` | Responsive multi-column card grid with status filter pills (`All`, `Verified`, `Configured`, `Unconfigured`, `Failed`, `Unavailable`), live summary counts, read-only test actions, and expandable configuration diagnostics. |
| **Interactive SVG Charts** | `visualizations/charts.js` | Theme-aware Donut (Agent 05 attempt outcomes) and Bar (Token Analyzer per-agent measured usage) charts rendered from real run records with zero external chart libraries. |
| **Command Palette & Executive Briefing** | `livePresentation.js` | `Ctrl+K` fuzzy command palette across all 19 `/live` routes + quick actions; 5-chapter keyboard-navigable (`←`/`→`/`Space`/`Esc`) Live Executive Briefing with Fullscreen toggle. |

## 5. Accessibility & Performance Safeguards
- **Reduced Motion & Hidden Tab Pausing:** Global `@media (prefers-reduced-motion: reduce)` and `:root[data-motion="reduced"]` overrides; elapsed timer, Log4j2 auto-refresh, and Studio polling throttle/pause when `document.hidden` is true.
- **Large Table Virtualization:** `content-visibility: auto; contain-intrinsic-size: 42px` on spreadsheet rows (`caseGrid.js`) with sticky table headers.
- **Verified Viewports (Zero Horizontal Overflow):** `1920×1080`, `1440×900`, `1366×768`, `1024×768`, and `768×900` in both `Obsidian Lab` (Dark) and `Alabaster Studio` (Light) themes.
