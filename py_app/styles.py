"""Axitex Software Brand Design System CSS generated from Python."""

AXITEX_CSS = """
:root {
  --ax-maroon: #8B1E20;
  --ax-maroon-dark: #6D1517;
  --ax-maroon-soft: #F9F0F0;
  --ax-orange: #E66A1F;
  --ax-orange-dark: #C85612;
  --ax-orange-soft: #FDF3EC;
  --ax-charcoal: #1F1D1B;
  --ax-muted: #57534E;
  --ax-subtle: #78716C;
  --ax-faint: #8C857F;
  --ax-canvas: #FAF9F8;
  --ax-surface: #FFFFFF;
  --ax-border: #E6E2DE;
  --ax-divider: #EFECE9;
  --ax-green: #15803D;
  --ax-red: #B91C1C;
  --font-display: "Plus Jakarta Sans", system-ui, -apple-system, sans-serif;
  --font-sans: "DM Sans", system-ui, -apple-system, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, monospace;
}

*, *::before, *::after { box-sizing: border-box; }
html, body { margin: 0; padding: 0; background: var(--ax-canvas); color: var(--ax-charcoal); font-family: var(--font-sans); -webkit-font-smoothing: antialiased; }
h1, h2, h3, h4, h5 { font-family: var(--font-display); margin: 0; text-wrap: balance; }
p { margin: 0; }
button, input, select, textarea { font-family: inherit; }
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
.tabular { font-variant-numeric: tabular-nums; }
.truncate { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.nowrap { white-space: nowrap; flex-shrink: 0; }

::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: #D6D1CC; border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: #A8A29E; }

/* Fluid Opening Screen */
.fluid-screen {
  position: fixed; inset: 0; z-index: 100; background: #0D0A0A; overflow: hidden; user-select: none;
  transition: opacity 0.34s cubic-bezier(0.16, 1, 0.3, 1);
}
.fluid-screen.exiting { opacity: 0; pointer-events: none; }
.fluid-canvas { position: absolute; inset: 0; width: 100%; height: 100%; display: block; cursor: crosshair; }
.fluid-overlay {
  position: relative; z-index: 10; height: 100%; width: 100%;
  display: flex; flex-direction: column; align-items: center; justify-content: space-between;
  padding: 36px 24px; pointer-events: none;
}
.fluid-top {
  width: 100%; max-width: 1040px; display: flex; align-items: center; justify-content: space-between;
  font-size: 12px; color: rgba(255,255,255,0.75);
}
.fluid-brand-mark { font-family: var(--font-display); font-weight: 700; letter-spacing: 0.08em; color: rgba(255,255,255,0.92); }
.fluid-skip {
  pointer-events: auto; background: none; border: none; color: rgba(255,255,255,0.78);
  font-size: 12px; font-weight: 500; cursor: pointer; padding: 6px 10px;
}
.fluid-skip:hover { color: #FFFFFF; }
.fluid-center { display: flex; flex-direction: column; align-items: center; text-align: center; max-width: 520px; }
.fluid-logo-box {
  width: 156px; height: 156px; border-radius: 30px; background: rgba(255,255,255,0.98);
  padding: 12px; display: flex; align-items: center; justify-content: center; overflow: hidden;
  box-shadow: 0 24px 80px rgba(139,30,32,0.52), 0 0 0 1px rgba(255,255,255,0.5);
}
.fluid-logo-box img { width: 100%; height: 100%; object-fit: contain; display: block; }
.fluid-title { margin-top: 26px; font-size: clamp(2rem, 4.5vw, 3.1rem); font-weight: 800; color: #FFFFFF; letter-spacing: -0.02em; }
.fluid-sub { margin-top: 10px; font-size: 15px; color: rgba(255,255,255,0.76); letter-spacing: 0.02em; }
.fluid-cta {
  pointer-events: auto; margin-top: 30px; display: inline-flex; align-items: center; gap: 10px;
  padding: 14px 28px; border-radius: 12px; border: none; background: var(--ax-maroon); color: #FFFFFF;
  font-size: 14px; font-weight: 600; cursor: pointer;
  box-shadow: 0 12px 36px rgba(139,30,32,0.52); transition: background 0.16s, transform 0.16s;
}
.fluid-cta:hover { background: #A32427; transform: translateY(-1px); }
.fluid-hint { font-size: 12px; color: rgba(255,255,255,0.62); letter-spacing: 0.02em; }

/* Auth / Login Screen */
.auth-wrap { position: relative; isolation: isolate; min-height: 100vh; display: flex; flex-direction: column; align-items: center; padding: 24px; overflow: hidden; background: #0D0A0A; }
.auth-fluid-canvas { position: absolute; inset: 0; z-index: 0; width: 100%; height: 100%; display: block; pointer-events: none; }
.auth-card {
  position: relative; z-index: 1; width: 100%; max-width: 460px; margin: auto 0; background: var(--ax-surface); border: 1px solid var(--ax-border);
  border-radius: 16px; overflow: hidden; display: grid; grid-template-columns: 1fr;
}
.auth-right { padding: 40px; display: flex; flex-direction: column; justify-content: center; }
.auth-footer { position: relative; z-index: 1; width: 100%; max-width: 1040px; display: flex; align-items: center; justify-content: space-between; gap: 16px; padding-top: 20px; color: rgba(255,255,255,0.68); font-size: 12px; }
.auth-footer-brand { color: rgba(255,255,255,0.92); font-weight: 600; }
.auth-footer-links { display: flex; align-items: center; gap: 22px; }
.auth-footer-links span, .auth-footer-links a { color: rgba(255,255,255,0.68); text-decoration: none; }
.auth-footer-links a:hover, .auth-footer-links a:focus-visible { color: #fff; text-decoration: underline; text-underline-offset: 4px; }

/* App Workspace Shell */
.app-shell { display: flex; min-height: 100vh; }
.sidebar {
  width: 256px; flex-shrink: 0; background: var(--ax-surface); border-right: 1px solid var(--ax-border);
  position: sticky; top: 0; height: 100vh; display: flex; flex-direction: column; z-index: 40;
}
.sidebar-head { padding: 16px 20px; border-bottom: 1px solid var(--ax-border); display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.brand-btn { display: flex; align-items: center; gap: 12px; background: none; border: none; padding: 0; text-align: left; cursor: pointer; }
.brand-logo { width: 40px; height: 40px; object-fit: contain; flex-shrink: 0; }
.brand-name { font-family: var(--font-display); font-size: 14px; font-weight: 800; color: var(--ax-maroon); letter-spacing: -0.01em; }
.brand-sub { font-size: 10px; font-weight: 600; color: var(--ax-orange); letter-spacing: 0.08em; }
.nav-section {
  padding: 14px 12px; display: flex; flex: 0 1 auto; flex-direction: column; gap: 3px;
  min-height: 0; max-height: 50vh; overflow-y: auto; overscroll-behavior: contain;
  scrollbar-gutter: stable;
}
.nav-section::-webkit-scrollbar, .proj-section::-webkit-scrollbar { width: 7px; }
.nav-section::-webkit-scrollbar-track, .proj-section::-webkit-scrollbar-track { background: transparent; }
.nav-section::-webkit-scrollbar-thumb, .proj-section::-webkit-scrollbar-thumb { background: #C9C2BC; border: 2px solid var(--ax-surface); border-radius: 999px; }
.nav-section::-webkit-scrollbar-thumb:hover, .proj-section::-webkit-scrollbar-thumb:hover { background: #9B9189; }
.nav-btn {
  width: 100%; display: flex; align-items: center; gap: 10px; padding: 9px 12px; border-radius: 8px;
  border: none; background: transparent; color: var(--ax-muted); font-size: 13.5px; font-weight: 500;
  cursor: pointer; text-align: left; transition: background 0.14s, color 0.14s; white-space: nowrap;
}
.nav-btn:hover { background: var(--ax-canvas); color: var(--ax-charcoal); }
.nav-btn.active { background: var(--ax-maroon-soft); color: var(--ax-maroon); font-weight: 600; }
.proj-section { padding: 14px 12px; border-top: 1px solid var(--ax-divider); flex: 1 1 0; min-height: 0; overflow-y: auto; overscroll-behavior: contain; scrollbar-gutter: stable; }
.proj-header { padding: 0 10px 8px; display: flex; align-items: center; justify-content: space-between; font-size: 12px; font-weight: 600; color: var(--ax-subtle); }
.proj-btn {
  width: 100%; display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 7px 10px; border-radius: 8px; border: none; background: transparent; color: var(--ax-muted);
  font-size: 12.5px; cursor: pointer; text-align: left; transition: background 0.14s;
}
.proj-btn:hover { background: var(--ax-canvas); }
.proj-btn.active { background: #F3F0ED; color: var(--ax-charcoal); font-weight: 600; }
.sidebar-foot { padding: 14px 16px; border-top: 1px solid var(--ax-border); display: flex; flex-direction: column; gap: 10px; }
.sidebar-recovery-btn { width: 100%; padding: 5px 8px; font-size: 11px; color: var(--ax-subtle); }

.main-col { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.topbar {
  position: sticky; top: 0; z-index: 30; height: 64px; background: rgba(255,255,255,0.96);
  backdrop-filter: blur(6px); border-bottom: 1px solid var(--ax-border);
  padding: 0 28px; display: flex; align-items: center; justify-content: space-between; gap: 16px;
}
.breadcrumb { display: flex; align-items: center; gap: 8px; font-size: 14px; min-width: 0; }
.topbar-actions { display: flex; align-items: center; gap: 10px; flex-shrink: 0; }
.viewport { flex: 1; padding: 28px; max-width: 1440px; width: 100%; margin: 0 auto; }

/* Buttons & Inputs */
.btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  padding: 8px 16px; border-radius: 8px; font-size: 12.5px; font-weight: 600;
  border: 1px solid transparent; cursor: pointer; transition: background 0.15s, border-color 0.15s, opacity 0.15s;
  white-space: nowrap; flex-shrink: 0;
}
.btn:disabled { opacity: 0.45; cursor: not-allowed; }
.btn-primary { background: var(--ax-maroon); color: #FFFFFF; }
.btn-primary:hover:not(:disabled) { background: var(--ax-maroon-dark); }
.btn-orange { background: var(--ax-orange); color: #FFFFFF; }
.btn-orange:hover:not(:disabled) { background: var(--ax-orange-dark); }
.btn-soft { background: var(--ax-maroon-soft); color: var(--ax-maroon); }
.btn-soft:hover:not(:disabled) { background: #F2E2E2; }
.btn-ghost { background: var(--ax-canvas); color: var(--ax-charcoal); border-color: var(--ax-border); }
.btn-ghost:hover:not(:disabled) { background: #F3F0ED; }
.btn-dark { background: #2B2826; color: #FFFFFF; }
.btn-dark:hover:not(:disabled) { background: #1F1D1B; }
.btn-danger { background: transparent; color: var(--ax-red); }
.btn-danger:hover:not(:disabled) { background: #FEF2F2; }
.btn-icon { padding: 6px; border-radius: 6px; background: transparent; border: none; color: var(--ax-subtle); cursor: pointer; display: inline-flex; align-items: center; justify-content: center; }
.btn-icon:hover { background: var(--ax-canvas); color: var(--ax-charcoal); }

.input, .select, .textarea {
  width: 100%; padding: 9px 12px; font-size: 13.5px; background: var(--ax-canvas);
  border: 1px solid var(--ax-border); border-radius: 8px; color: var(--ax-charcoal);
  outline: none; transition: border-color 0.15s;
}
.input:focus, .select:focus, .textarea:focus { border-color: var(--ax-maroon); background: #FFFFFF; }
.label { display: block; font-size: 12px; font-weight: 500; color: var(--ax-muted); margin-bottom: 5px; }
.eod-composer { display: flex; flex-direction: column; gap: 8px; padding: 12px; border: 1px solid #d9d5d0; border-radius: 8px; background: #FFFFFF; }
.eod-composer textarea { width: 100%; min-height: 76px; padding: 9px 11px; border: 1px solid #d9d5d0; border-radius: 8px; color: var(--ax-charcoal); background: var(--ax-canvas); font: inherit; resize: vertical; outline: none; }
.eod-composer textarea:focus { border-color: #8B1E20; background: #FFFFFF; }
.eod-composer-foot { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.eod-composer-error { color: var(--ax-red); font-size: 12px; }
.eod-badge { display: inline-block; margin-top: 6px; padding: 3px 8px; border-radius: 999px; background: #F9F0F0; color: #8B1E20; font-size: 10.5px; font-weight: 700; }

/* Cards & Grids */
.panel { background: var(--ax-surface); border: 1px solid var(--ax-border); border-radius: 12px; }
.panel-pad { padding: 22px 24px; }
.panel-head { padding: 16px 24px; border-bottom: 1px solid var(--ax-border); display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.stack-24 { display: flex; flex-direction: column; gap: 24px; }
.stack-16 { display: flex; flex-direction: column; gap: 16px; }
.grid-4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); }
.grid-12 { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 24px; }
.col-12 { grid-column: span 12; }
.col-8 { grid-column: span 8; }
.col-7 { grid-column: span 7; }
.col-6 { grid-column: span 6; }
.col-5 { grid-column: span 5; }
.col-4 { grid-column: span 4; }
.kpi-bar { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); background: var(--ax-surface); border: 1px solid var(--ax-border); border-radius: 12px; overflow: hidden; }
.kpi-cell { padding: 20px 22px; border-right: 1px solid var(--ax-border); display: flex; flex-direction: column; gap: 8px; }
.kpi-cell:last-child { border-right: none; }
.kpi-val { font-family: var(--font-display); font-size: 30px; font-weight: 700; letter-spacing: -0.02em; }

/* Segmented controls */
.seg-group { display: inline-flex; align-items: center; gap: 3px; padding: 3px; background: #F3F0ED; border-radius: 8px; }
.seg-btn {
  padding: 5px 11px; border: none; border-radius: 6px; font-size: 12px; font-weight: 500;
  color: var(--ax-muted); background: transparent; cursor: pointer; white-space: nowrap; transition: background 0.14s, color 0.14s;
}
.seg-btn.active { background: #FFFFFF; color: var(--ax-charcoal); box-shadow: 0 1px 2px rgba(0,0,0,0.06); }

/* Tables */
.table-wrap { width: 100%; overflow-x: auto; }
table.ax-table { width: 100%; border-collapse: collapse; text-align: left; }
table.ax-table th {
  padding: 11px 20px; font-size: 12px; font-weight: 600; color: var(--ax-subtle);
  background: rgba(250,249,248,0.75); border-bottom: 1px solid var(--ax-divider); white-space: nowrap;
}
table.ax-table td { padding: 13px 20px; font-size: 13px; border-bottom: 1px solid var(--ax-divider); vertical-align: middle; }
table.ax-table tr:last-child td { border-bottom: none; }
table.ax-table tbody tr:hover { background: var(--ax-canvas); }
.num-right { text-align: right; }

/* Progress hairline */
.prog-track { height: 6px; background: #EFECE9; border-radius: 999px; overflow: hidden; flex: 1; }
.prog-fill { height: 100%; border-radius: 999px; transition: width 0.25s ease; }

/* Avatar circle */
.avatar {
  border-radius: 999px; color: #FFFFFF; font-weight: 600; display: inline-flex;
  align-items: center; justify-content: center; flex-shrink: 0;
}

/* Kanban Board */
.kanban-grid { display: grid; grid-template-columns: repeat(5, minmax(230px, 1fr)); gap: 14px; align-items: start; overflow-x: auto; padding-bottom: 8px; }
.kanban-col {
  background: rgba(245,243,240,0.85); border: 1px solid var(--ax-border); border-radius: 12px;
  padding: 12px; min-height: 460px; display: flex; flex-direction: column; gap: 10px; transition: background 0.15s, border-color 0.15s;
}
.kanban-col.drag-over { background: var(--ax-orange-soft); border-color: var(--ax-orange); }
.kanban-col-head { display: flex; align-items: center; justify-content: space-between; padding: 2px 4px 10px; border-bottom: 1px solid var(--ax-border); }
.kanban-col-heading { min-width: 0; }
.kanban-col-title-row { display: flex; align-items: center; gap: 7px; }
.kanban-stage-name {
  display: inline-flex; align-items: center; max-width: 190px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  padding: 3px 7px; border-radius: 5px; background: #E8EEF7; color: #355278; font-size: 12.5px; font-weight: 700;
}
.kanban-col[data-drop-col="completed"] .kanban-stage-name { background: #E4F4E9; color: #22623A; }
.kanban-stage-count { color: var(--ax-subtle); font-size: 11.5px; }
.kanban-add-btn {
  display: inline-flex; align-items: center; gap: 4px; padding: 5px 7px; border: 0; border-radius: 6px;
  background: transparent; color: var(--ax-muted); font-size: 11.5px; font-weight: 600; cursor: pointer; white-space: nowrap;
}
.kanban-add-btn:hover:not(:disabled) { background: #FFFFFF; color: var(--ax-maroon); }
.kanban-add-btn:focus-visible { outline: 2px solid var(--ax-maroon); outline-offset: 2px; }
.kanban-add-btn > span:first-child { font-size: 17px; line-height: 1; }
.kanban-add-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.kanban-empty-drop {
  padding: 28px 10px; border: 1px dashed #D6D1CC; border-radius: 8px; color: var(--ax-faint);
  font-size: 12px; text-align: center;
}
.kanban-card {
  background: #FFFFFF; border: 1px solid var(--ax-border); border-radius: 9px; padding: 13px;
  cursor: grab; transition: border-color 0.15s, transform 0.15s, opacity 0.15s;
}
.kanban-card:hover { border-color: #C7C0B9; }
.kanban-card.dragging { opacity: 0.45; transform: scale(0.98); }
.kanban-quick-create { display: flex; flex-direction: column; gap: 9px; border-color: var(--ax-maroon); box-shadow: 0 0 0 2px rgba(155,10,26,0.08); cursor: default; }
.kanban-quick-create .input { min-width: 0; padding: 7px 8px; font-size: 12px; }
.kanban-quick-create-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; }
.kanban-quick-create-fields .quick-add-project { grid-column: 1 / -1; }
.kanban-quick-create-actions { display: flex; justify-content: flex-end; gap: 7px; }
.kanban-quick-create-actions .btn { padding: 5px 9px; font-size: 11.5px; }

/* Kanban Multi-Select Assignee Checkbox Dropdown */
.ms-wrap { position: relative; display: inline-block; }
.ms-trigger {
  display: inline-flex; align-items: center; justify-content: space-between; gap: 10px;
  min-width: 196px; padding: 8px 12px; background: #FFFFFF;
  border: 1px solid var(--ax-border); border-radius: 8px;
  color: var(--ax-charcoal); font-size: 12.5px; font-weight: 600;
  cursor: pointer; white-space: nowrap;
  box-shadow: 0 1px 2px rgba(31, 29, 27, 0.04);
  transition: border-color 0.15s ease, background 0.15s ease, box-shadow 0.15s ease;
}
.ms-trigger:hover { border-color: #9B0A1A; background: #FFFDFB; }
.ms-trigger:focus-visible { outline: 2px solid #9B0A1A; outline-offset: 2px; }
.ms-trigger.open {
  border-color: #9B0A1A;
  box-shadow: 0 0 0 3px rgba(155, 10, 26, 0.10);
}
.ms-trigger.has-selection {
  border-color: #9B0A1A;
  background: #FFF9F8;
  color: #9B0A1A;
}
.ms-trigger-left { display: inline-flex; align-items: center; gap: 7px; min-width: 0; }
.ms-accent-count { color: #FF6F00; font-weight: 700; }
.ms-chevron {
  width: 14px; height: 14px; flex-shrink: 0; color: var(--ax-subtle);
  transition: transform 0.16s cubic-bezier(0.16, 1, 0.3, 1);
}
.ms-trigger.open .ms-chevron { transform: rotate(180deg); color: #9B0A1A; }
.ms-menu {
  position: absolute; top: calc(100% + 6px); left: 0; z-index: 55;
  width: 292px; max-width: calc(100vw - 32px);
  background: #FFFFFF; border: 1px solid var(--ax-border); border-radius: 10px;
  box-shadow: 0 14px 36px rgba(31, 29, 27, 0.13), 0 2px 6px rgba(31, 29, 27, 0.06);
  overflow: hidden;
}
.ms-head {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 10px 13px; background: #FAF9F8; border-bottom: 1px solid var(--ax-divider);
}
.ms-select-all {
  display: inline-flex; align-items: center; gap: 9px;
  font-size: 12.5px; font-weight: 700; color: var(--ax-charcoal); cursor: pointer; user-select: none;
}
.ms-head-meta { font-size: 11px; color: var(--ax-subtle); }
.ms-list { padding: 6px; max-height: 256px; overflow-y: auto; display: flex; flex-direction: column; gap: 2px; }
.ms-option {
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  padding: 8px 9px; border-radius: 7px; cursor: pointer; user-select: none;
  transition: background 0.13s ease;
}
.ms-option:hover { background: #FFF5EE; }
.ms-option.selected { background: #FDF2F3; }
.ms-option-left { display: flex; align-items: center; gap: 9px; min-width: 0; flex: 1; }
.ms-chk-input {
  position: absolute; opacity: 0; width: 1px; height: 1px; pointer-events: none;
}
.ms-chk-box {
  width: 17px; height: 17px; border-radius: 5px; flex-shrink: 0;
  border: 1.5px solid #C9C3BC; background: #FFFFFF;
  display: inline-flex; align-items: center; justify-content: center;
  transition: background 0.13s ease, border-color 0.13s ease, box-shadow 0.13s ease;
}
.ms-option:hover .ms-chk-box, .ms-select-all:hover .ms-chk-box { border-color: #FF6F00; }
.ms-chk-input:focus-visible + .ms-chk-box { box-shadow: 0 0 0 3px rgba(155, 10, 26, 0.18); border-color: #9B0A1A; }
.ms-chk-input:checked + .ms-chk-box,
.ms-chk-box.indeterminate {
  background: #9B0A1A; border-color: #9B0A1A; color: #FFFFFF;
}
.ms-option-name { font-size: 13px; font-weight: 500; color: var(--ax-charcoal); }
.ms-option.selected .ms-option-name { font-weight: 600; color: #9B0A1A; }
.ms-option-count { font-size: 11px; color: var(--ax-subtle); flex-shrink: 0; }
.ms-foot {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 10px 12px; background: #FAF9F8; border-top: 1px solid var(--ax-divider);
}
.ms-clear-btn {
  padding: 7px 11px; border-radius: 7px; border: 1px solid var(--ax-border);
  background: #FFFFFF; color: var(--ax-muted); font-size: 12px; font-weight: 600;
  cursor: pointer; white-space: nowrap; transition: border-color 0.14s, color 0.14s, background 0.14s;
}
.ms-clear-btn:hover:not(:disabled) { border-color: #FF6F00; color: #FF6F00; background: #FFF8F2; }
.ms-clear-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.ms-apply-btn {
  padding: 7px 14px; border-radius: 7px; border: 1px solid #9B0A1A;
  background: #9B0A1A; color: #FFFFFF; font-size: 12px; font-weight: 600;
  cursor: pointer; white-space: nowrap;
  box-shadow: 0 2px 6px rgba(155, 10, 26, 0.22);
  transition: background 0.14s, border-color 0.14s, transform 0.14s;
}
.ms-apply-btn:hover { background: #7D0815; border-color: #7D0815; }
.ms-apply-btn:focus-visible, .ms-clear-btn:focus-visible { outline: 2px solid #FF6F00; outline-offset: 2px; }
.kanban-filter-summary {
  display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px;
  padding: 9px 16px; border-top: 1px solid var(--ax-divider);
  background: #FFFDFB; font-size: 12px; color: var(--ax-muted);
}
.kanban-inline-clear {
  background: none; border: none; padding: 0; font-size: 12px; font-weight: 600;
  color: #FF6F00; cursor: pointer; white-space: nowrap;
}
.kanban-inline-clear:hover { color: #9B0A1A; text-decoration: underline; }

/* Gantt */
.gantt-split { display: flex; overflow: hidden; }
.gantt-left { width: 310px; flex-shrink: 0; border-right: 1px solid var(--ax-border); }
.gantt-right { flex: 1; overflow-x: auto; position: relative; }
.gantt-head { height: 50px; border-bottom: 1px solid var(--ax-border); background: var(--ax-canvas); display: flex; align-items: center; }
.gantt-proj-row { height: 38px; border-bottom: 1px solid var(--ax-divider); background: rgba(250,249,248,0.65); display: flex; align-items: center; position: relative; }
.gantt-task-row { height: 42px; border-bottom: 1px solid var(--ax-divider); display: flex; align-items: center; position: relative; }
.gantt-bar {
  position: absolute; z-index: 10; height: 24px; border-radius: 6px; overflow: hidden;
  border: 1px solid transparent; cursor: pointer; display: flex; align-items: center; justify-content: space-between;
  padding: 0 8px; font-size: 11px; font-weight: 500;
}
.gantt-bar.selected { box-shadow: 0 0 0 2px var(--ax-orange); border-color: #FFFFFF; }

/* AI Drawer & Chat */
.drawer-backdrop { position: fixed; inset: 0; z-index: 60; background: rgba(0,0,0,0.34); display: flex; justify-content: flex-end; }
.drawer-panel { width: 100%; max-width: 460px; height: 100%; background: #FFFFFF; border-left: 1px solid var(--ax-border); display: flex; flex-direction: column; box-shadow: -8px 0 32px rgba(0,0,0,0.12); }
.ai-full { height: calc(100vh - 148px); min-height: 540px; display: flex; flex-direction: column; }
.ai-chat-layout, .ai-chat-main { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; }
.ai-chat-layout { position: relative; flex-direction: row; overflow: hidden; background: #FFFFFF; }
.ai-chat-main { overflow: hidden; }
.ai-chat-head { flex-shrink: 0; }
.ai-chat-head-actions { display: flex; align-items: center; gap: 8px; }
.ai-history { width: 250px; flex: 0 0 250px; display: flex; flex-direction: column; border-right: 1px solid var(--ax-border); background: #FAF8F7; }
.ai-history-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 12px; border-bottom: 1px solid var(--ax-border); font-size: 13px; }
.ai-history-head .btn { padding: 6px 9px; font-size: 11.5px; }
.ai-history-list { flex: 1; overflow-y: auto; padding: 8px; }
.ai-history-item { width: 100%; display: flex; align-items: center; gap: 8px; padding: 9px 10px; border: 0; border-radius: 8px; background: transparent; color: var(--ax-charcoal); text-align: left; cursor: pointer; }
.ai-history-item:hover { background: #EFECEB; }
.ai-history-item.active { background: #F6E3E3; color: var(--ax-maroon); }
.ai-history-item span { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; }
.ai-history-item small { color: var(--ax-subtle); font-size: 10px; white-space: nowrap; }
.ai-history-item:disabled { opacity: .55; cursor: wait; }
.ai-history-empty { padding: 12px 8px; color: var(--ax-subtle); font-size: 12px; }
.ai-stream { flex: 1; min-height: 0; overflow-y: auto; padding: 22px; display: flex; flex-direction: column; gap: 18px; }
.ai-welcome { width: min(680px, 100%); align-self: flex-start; padding: 18px; border: 1px solid var(--ax-border); border-radius: 16px; background: #FAF8F7; }
.ai-welcome-intro { margin-bottom: 12px; }
.ai-welcome-intro h3 { display: flex; align-items: center; gap: 9px; margin: 0 0 5px; font-size: 18px; }
.ai-welcome-intro h3 span { color: #E8822C; }
.ai-welcome-intro p { margin: 0; font-size: 15px; }
.ai-welcome-tiles { display: grid; grid-template-columns: 1fr; gap: 9px; }
.ai-welcome-tile { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; padding: 12px 14px; border: 1px solid var(--ax-border); border-radius: 12px; background: #FFFFFF; color: var(--ax-charcoal); text-align: left; cursor: pointer; transition: border-color .15s, box-shadow .15s, transform .15s; }
.ai-welcome-tile:hover { border-color: var(--ax-maroon); box-shadow: 0 2px 10px rgba(139,26,31,.12); transform: translateY(-1px); }
.ai-tile-icon { margin-bottom: 4px; color: var(--ax-maroon); line-height: 1; }
.ai-tile-icon svg { display: block; }
.ai-welcome-tile strong { font-size: 14px; }
.ai-welcome-tile > span:last-child { color: var(--ax-subtle); font-size: 12px; }
.ai-answer-options { display: flex; flex-wrap: wrap; gap: 7px; max-width: 88%; }
.ai-answer-option { padding: 6px 11px; border: 1px solid var(--ax-border); border-radius: 999px; background: #FFFFFF; color: var(--ax-charcoal); font-size: 11.5px; cursor: pointer; }
.ai-answer-option:hover { border-color: var(--ax-maroon); color: var(--ax-maroon); }
.ai-loading-label { color: var(--ax-subtle); font-size: 12.5px; }
.ai-chat-form { flex-shrink: 0; display: flex; align-items: flex-end; gap: 8px; padding: 12px 14px; border-top: 1px solid var(--ax-border); background: rgba(250,249,248,.65); }
.ai-chat-form .ai-chat-input { min-width: 0; }
.ai-bubble { max-width: 88%; padding: 12px 15px; border-radius: 12px; font-size: 13.5px; line-height: 1.55; white-space: pre-wrap; }
.ai-bubble.user { align-self: flex-end; background: var(--ax-maroon); color: #FFFFFF; }
.ai-bubble.assistant { align-self: flex-start; background: var(--ax-canvas); border: 1px solid var(--ax-border); color: var(--ax-charcoal); }
@media (max-width: 640px) {
  .ai-history { position: absolute; z-index: 3; inset: 0 auto 0 0; width: min(280px, 82%); box-shadow: 4px 0 18px rgba(0,0,0,.12); }
  .ai-chat-head { gap: 8px; padding: 10px 12px; }
  .ai-chat-head-actions { gap: 4px; }
  .ai-chat-head-actions .btn { padding: 6px 8px; font-size: 11px; }
  .ai-chat-head > div:first-child img { display: none; }
  .ai-stream { padding: 14px; }
  .ai-welcome { padding: 14px; }
  .ai-chat-form { padding: 10px; }
}

/* Modals & Toast */
.modal-backdrop { position: fixed; inset: 0; z-index: 70; background: rgba(0,0,0,0.42); display: flex; align-items: center; justify-content: center; padding: 16px; }
.modal-box { background: #FFFFFF; border: 1px solid var(--ax-border); border-radius: 14px; width: 100%; max-width: 560px; max-height: 92vh; overflow-y: auto; box-shadow: 0 20px 60px rgba(0,0,0,0.2); }
.recovery-phone-modal { max-width: 440px; }
.recovery-phone-form { display: flex; flex-direction: column; gap: 14px; padding: 20px; }
.recovery-phone-sent { margin-bottom: 12px; padding: 9px 11px; border-radius: 7px; background: var(--ax-canvas); color: var(--ax-muted); font-size: 12px; }
.recovery-phone-actions { display: flex; justify-content: flex-end; gap: 8px; padding-top: 12px; border-top: 1px solid var(--ax-divider); }
.toast { position: fixed; bottom: 20px; right: 20px; z-index: 90; background: #2B2826; color: #FFFFFF; padding: 10px 16px; border-radius: 8px; font-size: 12.5px; font-weight: 500; box-shadow: 0 8px 24px rgba(0,0,0,0.18); }

/* Overlap bar */
.overlap-grid { display: grid; grid-template-columns: repeat(24, minmax(0, 1fr)); gap: 2px; height: 10px; }
.alert-err { padding: 11px 14px; border-radius: 8px; background: #FEF2F2; border: 1px solid #FECACA; color: var(--ax-red); font-size: 12.5px; }
.alert-ok { padding: 11px 14px; border-radius: 8px; background: #F0FDF4; border: 1px solid #BBF7D0; color: var(--ax-green); font-size: 12.5px; }
.auth-forgot-link { align-self: flex-end; padding: 0; border: 0; background: none; color: var(--ax-maroon); font-size: 12px; font-weight: 600; cursor: pointer; }
.auth-forgot-link:hover { text-decoration: underline; }

/* Capacity Planning */
.cap-cell {
  min-width: 78px;
  padding: 7px 8px !important;
  text-align: right;
  vertical-align: middle;
  border-left: 1px solid var(--ax-divider);
}
.cap-cell.wknd { background: #FAF8F6; }
.cap-cell.over { background: #FEF2F2; }
.cap-p { display: block; font-size: 11.5px; font-weight: 700; color: var(--ax-maroon); line-height: 1.3; }
.cap-p.zero { color: #C7C0B9; font-weight: 500; }
.cap-p.over { color: var(--ax-red); }
.cap-a { display: block; font-size: 11px; font-weight: 600; color: var(--ax-orange); line-height: 1.3; margin-top: 2px; }
.cap-a.zero { color: #D4CEC8; font-weight: 400; }
.cap-legend { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; font-size: 12px; color: var(--ax-muted); }
.cap-swatch { display: inline-block; width: 10px; height: 10px; border-radius: 2px; vertical-align: -1px; margin-right: 6px; }
.cap-proj-head {
  padding: 13px 20px;
  background: var(--ax-canvas);
  border-top: 1px solid var(--ax-border);
  border-bottom: 1px solid var(--ax-divider);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.cap-proj-head:first-child { border-top: none; }
.cap-split-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  border-top: 1px solid var(--ax-divider);
}
.cap-split-item {
  padding: 13px 18px;
  border-right: 1px solid var(--ax-divider);
  border-bottom: 1px solid var(--ax-divider);
}
.workday-group { display: flex; flex-wrap: wrap; gap: 6px; }
.workday-chk {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 6px 9px; border: 1px solid var(--ax-border); border-radius: 7px;
  font-size: 12px; font-weight: 600; color: var(--ax-charcoal); cursor: pointer; background: #FFFFFF;
}
.workday-chk input { accent-color: var(--ax-maroon); }
.cap-heat-cell { padding: 9px 10px !important; text-align: right; border-left: 1px solid var(--ax-divider); }
.cap-heat-over { background: #FEF2F2; color: var(--ax-red); font-weight: 700; }
.cap-heat-ok { background: #FAF9F8; color: var(--ax-charcoal); font-weight: 600; }
.cap-heat-low { background: #FFFFFF; color: var(--ax-muted); }

/* Dashboard Filter Bar, Interactive KPIs, Drawers & Guided Project Stepper */
.dash-filter-bar {
  padding: 13px 18px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.dash-filter-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.kpi-cell.clickable {
  width: 100%;
  text-align: left;
  background: transparent;
  border: none;
  border-right: 1px solid var(--ax-border);
  cursor: pointer;
  transition: background 0.14s ease;
}
.kpi-cell.clickable:last-child { border-right: none; }
.kpi-cell.clickable:hover { background: var(--ax-canvas); }
.kpi-cell.clickable:focus-visible { outline: 2px solid var(--ax-maroon); outline-offset: -2px; }
.kpi-drill-hint { font-size: 11px; color: var(--ax-faint); font-weight: 500; transition: color 0.14s; }
.kpi-cell.clickable:hover .kpi-drill-hint { color: var(--ax-maroon); }
.kpi-sub-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  padding-top: 6px;
  border-top: 1px solid var(--ax-divider);
  font-size: 11.5px;
  color: var(--ax-muted);
}

.drawer-panel.wide { max-width: 650px; }
.drawer-body {
  flex: 1;
  overflow-y: auto;
  padding: 20px 24px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.drawer-foot {
  padding: 14px 24px;
  border-top: 1px solid var(--ax-border);
  background: var(--ax-canvas);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.reconcile-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.reconcile-card {
  border: 1px solid var(--ax-border);
  border-radius: 9px;
  padding: 11px 13px;
  background: var(--ax-canvas);
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.formula-box {
  padding: 12px 14px;
  border: 1px solid var(--ax-border);
  border-radius: 9px;
  background: var(--ax-canvas);
  font-size: 12px;
  line-height: 1.55;
  color: var(--ax-muted);
}

.modal-box.wide { max-width: 720px; }
.stepper {
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 11px 24px;
  border-bottom: 1px solid var(--ax-divider);
  background: var(--ax-canvas);
  font-size: 12px;
  flex-wrap: wrap;
}
.step-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--ax-faint);
  font-weight: 500;
}
.step-item.active { color: var(--ax-maroon); font-weight: 700; }
.step-item.done { color: var(--ax-green); font-weight: 600; }
.setup-item-card {
  border: 1px solid var(--ax-border);
  border-radius: 9px;
  padding: 12px 14px;
  background: var(--ax-canvas);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

/* Mobile & Tablet Responsive */
.mobile-menu-btn { display: none; }
@media (max-width: 1100px) {
  .grid-12 { grid-template-columns: 1fr; }
  .col-12, .col-8, .col-7, .col-6, .col-5, .col-4 { grid-column: span 1; }
  .kpi-bar { grid-template-columns: repeat(2, 1fr); }
  .kpi-cell, .kpi-cell.clickable { border-bottom: 1px solid var(--ax-border); }
  .gantt-split { flex-direction: column; }
  .gantt-left { width: 100%; border-right: none; border-bottom: 1px solid var(--ax-border); }
}
@media (max-width: 960px) {
  .sidebar { position: fixed; left: 0; top: 0; transform: translateX(-100%); transition: transform 0.2s ease; }
  .sidebar.open { transform: translateX(0); box-shadow: 8px 0 32px rgba(0,0,0,0.2); }
  .mobile-menu-btn { display: inline-flex; }
  .topbar { padding: 0 16px; }
  .viewport { padding: 16px; }
  .admin-console-head { align-items: flex-start; }
  .admin-console-tabs { justify-content: flex-start; width: 100%; }
}
@media (max-width: 640px) {
  .reconcile-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .enterprise-action-form,
  .mail-report-form {
    align-items: stretch;
    flex-direction: column;
  }
  .enterprise-webhook-form {
    display: grid;
    grid-template-columns: 1fr;
  }
}
@media (max-width: 560px) {
  .kpi-bar { grid-template-columns: 1fr; }
  .auth-wrap { padding: 16px; }
  .auth-right { padding: 28px 22px; }
  .auth-footer { flex-direction: column; gap: 10px; }
  .auth-footer-links { flex-wrap: wrap; justify-content: center; gap: 12px 18px; }
}

/* Enterprise Features (F1-F10) */
.admin-console-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.admin-console-head > div:first-child {
  min-width: 260px;
  flex: 1 1 420px;
}
.admin-console-tabs {
  max-width: 100%;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.enterprise-action-form,
.mail-report-form {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
}
.enterprise-action-form > .input,
.mail-report-form > .input {
  min-width: 0;
  flex: 1 1 auto;
}
.enterprise-webhook-form {
  display: grid;
  grid-template-columns: 130px minmax(0, 1fr) auto;
}

.ws-switcher {
  padding: 10px 12px;
  border-bottom: 1px solid var(--ax-divider);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.ws-select-row { display: flex; align-items: center; gap: 6px; }
.notif-bell-btn {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 7px 11px;
  border-radius: 8px;
  border: 1px solid var(--ax-border);
  background: var(--ax-surface);
  color: var(--ax-charcoal);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}
.notif-bell-btn:hover { background: var(--ax-canvas); border-color: var(--ax-maroon); }
.notif-badge {
  background: var(--ax-orange);
  color: #FFFFFF;
  font-size: 10px;
  font-weight: 700;
  padding: 1px 5px;
  border-radius: 999px;
  min-width: 17px;
  text-align: center;
}
.notif-item {
  padding: 12px 14px;
  border: 1px solid var(--ax-border);
  border-radius: 10px;
  background: #FFFFFF;
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.notif-item.unread { border-left: 3px solid var(--ax-maroon); background: #FFFDFB; }

.modal-tabs {
  display: flex;
  gap: 4px;
  padding: 0 24px;
  border-bottom: 1px solid var(--ax-border);
  background: var(--ax-canvas);
  overflow-x: auto;
}
.modal-tab {
  padding: 10px 13px;
  border: none;
  border-bottom: 2px solid transparent;
  background: transparent;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ax-muted);
  cursor: pointer;
  white-space: nowrap;
}
.modal-tab:hover { color: var(--ax-charcoal); }
.modal-tab.active { color: var(--ax-maroon); border-bottom-color: var(--ax-maroon); }

.chk-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--ax-border);
  border-radius: 8px;
  background: var(--ax-canvas);
}
.chk-row.done { opacity: 0.72; }
.chk-row.done .chk-title { text-decoration: line-through; color: var(--ax-subtle); }

.cmt-item {
  padding: 11px 13px;
  border: 1px solid var(--ax-border);
  border-radius: 10px;
  background: #FFFFFF;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.mention-pill {
  display: inline-block;
  padding: 0 5px;
  border-radius: 4px;
  background: var(--ax-maroon-soft);
  color: var(--ax-maroon);
  font-weight: 600;
}
.att-chip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 12px;
  border: 1px solid var(--ax-border);
  border-radius: 8px;
  background: var(--ax-canvas);
}
.scan-badge {
  font-size: 10.5px;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  background: #F0FDF4;
  color: var(--ax-green);
  border: 1px solid #BBF7D0;
}
.card-meta-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 8px;
}
.meta-pill {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 10.5px;
  font-weight: 600;
  padding: 2px 6px;
  border-radius: 5px;
  background: #F3F0ED;
  color: var(--ax-muted);
}
.perm-matrix-table th, .perm-matrix-table td {
  padding: 9px 12px;
  font-size: 12px;
  border-bottom: 1px solid var(--ax-divider);
}
.perm-matrix-table th { background: var(--ax-canvas); font-weight: 700; }
.badge-role {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  background: var(--ax-maroon-soft);
  color: var(--ax-maroon);
}
"""

