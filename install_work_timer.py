#!/usr/bin/env python3
"""Installs the Work Timer feature into your existing Axitex Project Hub files without overwriting them.

Run from the project root (the folder that contains app.py):

    python install_work_timer.py

It edits app.py, py_app/notifications.py, py_app/client_app.py and py_app/styles.py in place, writes a
*.bak-worktimer backup next to each one first, and is safe to run twice. If a file does not look the way
the script expects, it skips that file, tells you exactly what to add by hand, and leaves the file unchanged.
"""

from __future__ import annotations

import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
MARK = "WORK-TIMER"

JS_SNIPPET = r'''  // ---------------------------------------------------------------------------
  // WORK-TIMER: Timers tab. A timer starts when a task moves to In Progress; the admin is alerted when the
  // allowed time (estimated hours) is over and progress is still under 70%.
  // ---------------------------------------------------------------------------
  function getProjectTimersState(pid) {
    if (!state.projectTimers) state.projectTimers = {};
    if (!state.projectTimers[pid]) state.projectTimers[pid] = { loading: false, error: null, data: null };
    return state.projectTimers[pid];
  }

  async function loadProjectTimers(pid, silent) {
    const st = getProjectTimersState(pid);
    if (!silent) { st.loading = true; st.error = null; render(); }
    try {
      st.data = await apiFetch("/api/work-timers?project_id=" + encodeURIComponent(pid));
      st.error = null;
    } catch (err) {
      st.error = err.message || "Could not load timers.";
    }
    st.loading = false;
    render();
  }

  function renderProjectTimersPanel(ws, p) {
    const st = getProjectTimersState(p.id);
    const data = st.data;
    const thr = data ? data.progress_threshold : 70;
    const fmtH = (n) => (Math.round(Number(n || 0) * 10) / 10) + "h";
    const labels = { on_track: "On track", at_risk: "At risk", overdue: "Over time", time_over_ok: "Time over, progress OK", no_estimate: "No estimate" };
    const timers = data ? data.timers : [];
    const running = timers.filter((t) => t.running).length;
    const overdue = timers.filter((t) => t.health === "overdue").length;

    const cards = timers.map((t) => {
      const timePct = Math.max(0, Math.min(100, t.percent_time_used));
      return `
        <div class="wt-card">
          <div class="wt-head">
            <div style="min-width:0;">
              <div class="truncate" style="font-weight:600;font-size:13.5px;">${esc(t.title)}</div>
              <div style="font-size:11.5px;color:var(--ax-subtle);">${esc(t.assignee_name)} &middot; ${t.running ? "Timer running" : "Paused (" + esc(String(t.task_status).replace("_", " ")) + ")"}</div>
            </div>
            <span class="wt-badge ${esc(t.health)}">${esc(labels[t.health] || t.health)}</span>
          </div>
          <div>
            <div style="display:flex;justify-content:space-between;font-size:11.5px;margin-bottom:4px;"><span>Time used</span><span class="mono">${fmtH(t.used_hours)} of ${t.allowed_hours > 0 ? fmtH(t.allowed_hours) : "n/a"}</span></div>
            <div class="wt-bar"><div class="wt-fill ${esc(t.health)}" style="width:${timePct}%;"></div></div>
          </div>
          <div>
            <div style="display:flex;justify-content:space-between;font-size:11.5px;margin-bottom:4px;"><span>Progress (alert below ${thr}%)</span><span class="mono">${t.progress}%</span></div>
            <div class="wt-bar"><div class="wt-fill ${t.progress >= thr ? "on_track" : "at_risk"}" style="width:${Math.max(0, Math.min(100, t.progress))}%;"></div><div class="wt-mark" style="left:${thr}%;"></div></div>
          </div>
          ${t.alerted_at ? `<div style="font-size:11.5px;color:#B91C1C;">Admin alerted ${esc(String(t.alerted_at).replace("T", " ").replace("Z", " UTC"))}</div>` : ""}
        </div>`;
    }).join("");

    return `
      <div class="pf-panel">
        <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px;">
          <div style="font-size:12px;color:var(--ax-subtle);line-height:1.5;">
            A timer starts when a task is moved to <strong>In Progress</strong> and counts working time (Mon-Fri, ${data ? data.work_hours_per_day : 8}h per day) against the task's estimated hours.
            If the time runs out while progress is below ${thr}%, the admin is notified automatically.
            ${data && data.scope === "mine" ? "<br>You can see the timers of your own tasks." : ""}
          </div>
          <button type="button" class="btn btn-ghost" id="wt-refresh" style="padding:6px 12px;font-size:12px;" ${st.loading ? "disabled" : ""}>Refresh</button>
        </div>
        ${data ? `<div style="font-size:12px;"><strong>${running}</strong> running &middot; <strong style="color:${overdue ? "#B91C1C" : "inherit"};">${overdue}</strong> over time</div>` : ""}
        ${st.loading && !data ? `<div style="font-size:12.5px;color:var(--ax-subtle);padding:14px;text-align:center;">Loading timers...</div>`
          : st.error ? `<div style="font-size:12.5px;color:var(--ax-red);padding:10px 12px;border:1px solid #FECACA;background:#FEF2F2;border-radius:8px;">${esc(st.error)}</div>`
          : !timers.length ? `<div style="font-size:12.5px;color:var(--ax-subtle);padding:22px 14px;text-align:center;">No timers yet. Assign a task and move it to In Progress to start its timer.</div>`
          : cards}
      </div>`;
  }

  function bindProjectTimers(ws) {
    if (window.__wtInterval) { clearInterval(window.__wtInterval); window.__wtInterval = null; }
    const pid = state.projectDrawerId;
    if (!pid) return;
    document.querySelectorAll('[data-proj-tab="timers"]').forEach((b) => {
      b.addEventListener("click", () => {
        const st = getProjectTimersState(pid);
        if (!st.loading) loadProjectTimers(pid, false);
      });
    });
    if (state.projectDrawerTab !== "timers") return;
    const refresh = document.getElementById("wt-refresh");
    if (refresh) refresh.onclick = () => loadProjectTimers(pid, false);
    window.__wtInterval = setInterval(() => {
      if (state.projectDrawerId === pid && state.projectDrawerTab === "timers") {
        loadProjectTimers(pid, true);
      } else {
        clearInterval(window.__wtInterval);
        window.__wtInterval = null;
      }
    }, 60000);
  }

'''

CSS_SNIPPET = r'''/* WORK-TIMER */
.wt-card { border: 1px solid var(--ax-border); border-radius: 12px; padding: 14px; background: #FFFFFF; display: flex; flex-direction: column; gap: 10px; }
.wt-head { display: flex; justify-content: space-between; gap: 10px; align-items: flex-start; }
.wt-badge { font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 999px; white-space: nowrap; }
.wt-badge.on_track { background: #ECFDF3; color: #166534; }
.wt-badge.at_risk { background: #FFF7ED; color: #C2410C; }
.wt-badge.overdue { background: #FEF2F2; color: #B91C1C; }
.wt-badge.time_over_ok { background: #EFF6FF; color: #1D4ED8; }
.wt-badge.no_estimate { background: #F3F4F6; color: #57534E; }
.wt-bar { position: relative; height: 8px; border-radius: 99px; background: #EEE9E4; overflow: hidden; }
.wt-fill { height: 100%; border-radius: 99px; }
.wt-fill.on_track { background: #16A34A; }
.wt-fill.at_risk { background: #EA580C; }
.wt-fill.overdue { background: #DC2626; }
.wt-fill.time_over_ok { background: #2563EB; }
.wt-fill.no_estimate { background: #A8A29E; }
.wt-mark { position: absolute; top: 0; bottom: 0; width: 2px; background: #1F1D1B; opacity: 0.55; }
'''

ROUTE_SNIPPET = '''            if path in ("/api/work-timers", "/api/v1/work-timers"):  # WORK-TIMER
                _wt_project = (parse_qs(urlparse(self.path).query).get("project_id") or [None])[0]
                self._send_json(200, get_work_timers(conn, ws_id, user, can_view_all, accessible_pids, _wt_project))
                return

'''

report: list[str] = []
manual: list[str] = []


def read(rel: str) -> str | None:
    path = os.path.join(ROOT, rel)
    if not os.path.exists(path):
        manual.append(f"{rel}: file not found. Run this script from the project root.")
        return None
    with open(path, "r", encoding="utf-8", newline="") as fh:
        return fh.read()


def write(rel: str, text: str) -> None:
    path = os.path.join(ROOT, rel)
    shutil.copyfile(path, path + ".bak-worktimer")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def nl(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def to_nl(snippet: str, newline: str) -> str:
    return snippet.replace("\r\n", "\n").replace("\n", newline)


def patch_notifications() -> None:
    rel = "py_app/notifications.py"
    s = read(rel)
    if s is None:
        return
    if "timer_overdue" in s:
        report.append(f"{rel}: already patched")
        return
    m = re.search(r'^([ \t]*)\{"key": "automation", "label": "[^"]*"\},[ \t]*\r?$', s, re.M)
    if not m:
        manual.append(
            f'{rel}: add this line inside NOTIFICATION_EVENTS:\n'
            '    {"key": "timer_overdue", "label": "Work Timer Over Time (Progress under 70%)"},'
        )
        return
    line = m.group(0).rstrip("\r")
    add = f'{m.group(1)}{{"key": "timer_overdue", "label": "Work Timer Over Time (Progress under 70%)"}},'
    s = s.replace(m.group(0), m.group(0) + nl(s) + add, 1)
    write(rel, s)
    report.append(f"{rel}: added the timer_overdue notification event")


def patch_app() -> None:
    rel = "app.py"
    s = read(rel)
    if s is None:
        return
    if MARK in s:
        report.append(f"{rel}: already patched")
        return
    n = nl(s)
    missing = []

    imp = "from py_app.work_timer import get_work_timers, start_timer_scheduler  # WORK-TIMER"
    m = re.search(r"^from py_app\.views import render_app_document[^\r\n]*", s, re.M)
    if m:
        s = s[: m.end()] + n + imp + s[m.end():]
    else:
        missing.append(f"add near the other imports:\n    {imp}")

    anchor = re.search(r'^( {12})if len\(parts\) == 4 and parts\[0\] == "api" and parts\[1\] == "tasks" and parts\[3\] == "details":', s, re.M)
    if anchor and len(re.findall(r'parts\[1\] == "tasks" and parts\[3\] == "details":', s)) == 1:
        s = s[: anchor.start()] + to_nl(ROUTE_SNIPPET, n) + s[anchor.start():]
    else:
        missing.append(
            "inside do_GET, just before the '/api/tasks/<id>/details' route, add:\n" + ROUTE_SNIPPET.rstrip()
        )

    m = re.search(r"^( {4})server = ThreadingHTTPServer\(\(HOST, PORT\), AxitexPythonServer\)", s, re.M)
    if m:
        s = s[: m.start()] + "    start_timer_scheduler(get_conn)  # WORK-TIMER" + n + s[m.start():]
    else:
        missing.append("in main(), right after init_db(), add:\n    start_timer_scheduler(get_conn)  # WORK-TIMER")

    if missing:
        manual.append(f"{rel}: could not patch automatically (file left unchanged). Add these by hand:\n- " + "\n- ".join(missing))
        return
    write(rel, s)
    report.append(f"{rel}: added /api/work-timers route and the background timer sweep")


def patch_client() -> None:
    rel = "py_app/client_app.py"
    s = read(rel)
    if s is None:
        return
    if MARK in s:
        report.append(f"{rel}: already patched")
        return
    n = nl(s)
    missing = []

    # 1) JS functions before renderProjectDrawer
    m = re.search(r"^  function renderProjectDrawer\(ws\) \{", s, re.M)
    if m:
        s = s[: m.start()] + to_nl(JS_SNIPPET, n) + s[m.start():]
    else:
        missing.append("paste the JS block (JS_SNIPPET inside install_work_timer.py) above 'function renderProjectDrawer(ws) {'")

    # 2) Tab button, placed before the Files tab button
    m = re.search(r'^([ \t]*)<button[^\n]*data-proj-tab="files"[^\n]*$', s, re.M)
    if m:
        btn = f'{m.group(1)}<button type="button" role="tab" class="drawer-tab ${{state.projectDrawerTab === "timers" ? "active" : ""}}" data-proj-tab="timers">Timers</button>'
        s = s[: m.start()] + btn + n + s[m.start():]
    else:
        missing.append('add a tab button next to the others: <button type="button" role="tab" class="drawer-tab ${state.projectDrawerTab === "timers" ? "active" : ""}" data-proj-tab="timers">Timers</button>')

    # 3) Panel, placed before the Files panel inside drawer-body
    m = re.search(r'^([ \t]*)\$\{[^\n]*renderProjectFilesPanel\(ws, p\)[^\n]*\}[ \t]*\r?$', s, re.M)
    if m:
        line = f'{m.group(1)}${{state.projectDrawerTab === "timers" ? renderProjectTimersPanel(ws, p) : ""}}'
        s = s[: m.start()] + line + n + s[m.start():]
    else:
        missing.append('inside <div class="drawer-body"> add: ${state.projectDrawerTab === "timers" ? renderProjectTimersPanel(ws, p) : ""}')

    # 4) Hide the Overview content while the Timers tab is open (wraps whatever condition already exists)
    s, count = re.subn(
        r'display:\$\{([^{}]*"none"\s*:\s*"contents")\}',
        lambda mm: 'display:${state.projectDrawerTab === "timers" ? "none" : (' + mm.group(1) + ')}',
        s, count=1,
    )
    if not count:
        missing.append('on the wrapper <div style="display:${... ? "none" : "contents"};"> around the Overview content, make the condition also hide it when state.projectDrawerTab === "timers"')

    # 4b) Keep the Overview tab from looking active while Timers is open (wraps whatever condition exists)
    s = re.sub(
        r'^(?=[^\n]*data-proj-tab="overview")([^\n]*?)\$\{([^{}]*?)\s*\?\s*"active"\s*:\s*""\}',
        lambda mm: mm.group(1) + '${(' + mm.group(2) + ') && state.projectDrawerTab !== "timers" ? "active" : ""}',
        s, count=1, flags=re.M,
    )

    # 5) Bind call
    m = re.search(r"^([ \t]*)bindProjectFiles\(ws\);[^\n]*$", s, re.M)
    if m:
        s = s[: m.end()] + n + f"{m.group(1)}bindProjectTimers(ws);" + s[m.end():]
    else:
        m = re.search(r'^([ \t]*)const doneProjDr = document\.getElementById\("btn-done-proj-drawer"\);', s, re.M)
        if m:
            s = s[: m.start()] + f"{m.group(1)}bindProjectTimers(ws);" + n + s[m.start():]
        else:
            missing.append("after bindProjectFiles(ws); (or before the project drawer 'Done' button wiring) add: bindProjectTimers(ws);")

    if missing:
        manual.append(f"{rel}: could not patch automatically (file left unchanged). Missing steps:\n- " + "\n- ".join(missing))
        return
    write(rel, s)
    report.append(f"{rel}: added the Timers tab to the project drawer")


def patch_styles() -> None:
    rel = "py_app/styles.py"
    s = read(rel)
    if s is None:
        return
    if MARK in s:
        report.append(f"{rel}: already patched")
        return
    n = nl(s)
    m = re.search(r"^\.drawer-tabs \{", s, re.M) or re.search(r"^\.att-chip \{", s, re.M)
    if not m:
        manual.append(f"{rel}: add the .wt-* CSS block from install_work_timer.py (CSS_SNIPPET) inside AXITEX_CSS.")
        return
    s = s[: m.start()] + to_nl(CSS_SNIPPET, n) + s[m.start():]
    write(rel, s)
    report.append(f"{rel}: added Timers tab styles")


def main() -> int:
    if not os.path.exists(os.path.join(ROOT, "py_app", "work_timer.py")):
        print("py_app/work_timer.py is missing. Copy it into the py_app folder first, then run this script again.")
        return 1
    patch_notifications()
    patch_app()
    patch_client()
    patch_styles()
    print("Work Timer installer\n")
    for line in report:
        print("  OK  " + line)
    if manual:
        print("\nNeeds a manual step:")
        for line in manual:
            print("\n  * " + line.replace("\n", "\n    "))
        return 2
    print("\nDone. Restart the server: python app.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
