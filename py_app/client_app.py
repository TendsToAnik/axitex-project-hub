"""Pure Python generator for the Axitex Project Hub interactive workspace runtime."""

CLIENT_APP_JS = r"""
(function() {
  "use strict";

  const LOGO_URL = "/assets/aistudio/Screenshot_2026-02-02_121550_aed7e217.png";
  const INTRO_LOGO_URL = "/assets/aistudio/file_00000000438c720787a7898a1d9744e8_2b947974.png";
  function getTodayStr() {
    if (state.workspace && state.workspace.metrics && state.workspace.metrics.today_date) {
      return state.workspace.metrics.today_date;
    }
    if (state.workspace && state.workspace.capacity && state.workspace.capacity.today_date) {
      return state.workspace.capacity.today_date;
    }
    return new Date().toISOString().slice(0, 10);
  }

  function getWeekDates(ws) {
    if (ws && ws.capacity && Array.isArray(ws.capacity.window_dates) && ws.capacity.window_dates.length) {
      return ws.capacity.window_dates;
    }
    const today = getTodayStr();
    const dt = new Date(today + "T00:00:00Z");
    const wd = dt.getUTCDay() === 0 ? 7 : dt.getUTCDay();
    const mon = new Date(dt.getTime() - (wd - 1) * 86400000);
    const dayNames = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    const out = [];
    for (let i = 0; i < 7; i++) {
      const cur = new Date(mon.getTime() + i * 86400000);
      out.push({
        date: cur.toISOString().slice(0, 10),
        label: dayNames[i] + " " + cur.getUTCDate()
      });
    }
    return out;
  }

  const COLUMNS = [
    { id: "backlog", label: "Backlog", hint: "Queued scope" },
    { id: "planned", label: "Planned", hint: "Ready for sprint" },
    { id: "in_progress", label: "In Progress", hint: "Active delivery" },
    { id: "in_review", label: "In Review", hint: "QA & sign-off" },
    { id: "completed", label: "Completed", hint: "Shipped" }
  ];

  const CURRENCIES = ["USD", "INR", "EUR", "GBP", "AUD", "CAD", "SGD"];
  const AVAILABILITY_OPTIONS = ["Available", "In Deep Focus", "In Review", "In Meeting", "Offline"];
  const STARTER_PROMPTS = [
    { icon: "team", title: "Team capacity", subtitle: "Check availability", prompt: "Check available team capacity." },
    { icon: "clock", title: "Project estimation", subtitle: "Calculate working hours", prompt: "Estimate all projects." },
    { icon: "folder", title: "Project overview", subtitle: "Analyse all projects", prompt: "Summarise all projects." },
    { icon: "calendar", title: "Timeline planning", subtitle: "Predict completion", prompt: "Show timeline and ETA for all projects." }
  ];
  const AI_STARTER_ICONS = {
    team: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><circle cx="17" cy="9" r="2.5"/><path d="M17 14c2.5 0 4 1.8 4 4.5"/></svg>',
    clock: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    folder: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
    calendar: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4M16 3v4M3 10h18"/></svg>'
  };

  // In-memory session token (never persisted in localStorage or sessionStorage)
  let authToken = null;
  let stopFluidFn = null;
  let stopwatchInterval = null;

  const state = {
    showIntro: true,
    authStatus: null,
    authChecking: true,
    currentUser: null,
    workspace: null,
    loadingWorkspace: false,
    loadError: null,
    activeView: (window.location.pathname === "/estimate-ai" || window.location.pathname === "/axitex-ai" || window.location.pathname === "/axitex_ai") ? "ai" : (window.location.pathname === "/capacity" ? "capacity" : "dashboard"),
    selectedProjectId: "all",
    mobileMenuOpen: false,
    aiDrawerOpen: false,
    aiMessages: [],
    aiChats: [],
    aiActiveChatId: null,
    aiHistoryOpen: false,
    aiLoading: false,
    aiError: null,
    addedAiKeys: new Set(),
    toast: null,
    toastTimer: null,
    // Login form state
    authMode: "login",
    loginId: "",
    authError: null,
    authNotice: null,
    authBusy: false,
    showPassword: false,
    passwordRecoveryStep: "request",
    passwordRecoveryPhone: "",
    recoveryPhoneModal: false,
    recoveryPhoneStep: "phone",
    recoveryPhoneDraft: "",
    recoveryPhoneError: null,
    // Dashboard filter, chart & drill-down state (DASH-06, DASH-08, DASH-09)
    dashManagerId: "all",
    dashRange: "all", // "all" | "7d" | "30d" | "90d"
    flowRange: "7d",  // "7d" | "30d" | "90d"
    kpiDrawer: null,  // "projects" | "completion" | "inflight" | "hours" | null
    projectDrawerId: null,
    projectDrawerTab: "overview",
    projectFiles: null,
    projectEod: null,
    projectEodSearch: "",
    projectEodMemberFilter: "all",
    // Kanban filters
    boardSearch: "",
    boardPriority: "all",
    boardAssignees: [],
    boardAssigneeDraft: [],
    boardAssigneeOpen: false,
    boardServerTasks: null,
    boardTasksLoading: false,
    boardFilterSeq: 0,
    boardSearchTimer: null,
    draggedTaskId: null,
    quickAddCol: null,
    // Gantt state
    ganttZoom: "day",
    ganttSelectedTaskId: null,
    // Capacity Planning state
    capSection: "all",
    capWeekOffset: 0,
    capMemberFilter: "all",
    allocationModal: null, // { allocation: object | null, presetMemberId?: string, presetProjectId?: string }
    // Timesheet state
    timerRunning: false,
    timerSeconds: 0,
    timerProjectId: "",
    timerTaskId: "",
    timerMemberId: "",
    timerNote: "",
    tsFilter: "all",
    // Team channel state
    channelProjectId: "",
    // Modals
    taskModal: null, // { task: object | null, tab?: string, details?: object | null }
    projectWizard: null, // { step: 1|2|3, draft, createdProject, setupItems, submitting, error }
    // Enterprise state (F1-F10)
    notifDrawerOpen: false,
    notifTab: "feed",
    adminTab: "members",
    configProjectId: "",
    newWorkspaceModal: false,
    lastCreatedApiToken: null,
    // Admin feedback
    adminMsg: null,
    adminErr: null
  };

  function clearAiChats() {
    state.aiMessages = [];
    state.aiChats = [];
    state.aiActiveChatId = null;
    state.aiHistoryOpen = false;
    state.aiError = null;
  }

  function startNewAiChat() {
    state.aiMessages = [];
    state.aiActiveChatId = null;
    state.aiHistoryOpen = false;
    state.aiError = null;
  }

  function saveAiChat() {
    if (!state.aiMessages.length) return;
    if (!state.aiActiveChatId) state.aiActiveChatId = "ai-" + Date.now() + "-" + Math.random().toString(36).slice(2, 7);
    const firstPrompt = state.aiMessages.find((message) => message.role === "user");
    const chat = {
      id: state.aiActiveChatId,
      title: firstPrompt ? firstPrompt.content.slice(0, 44) : "New chat",
      updatedAt: Date.now(),
      messages: state.aiMessages.map((message) => Object.assign({}, message))
    };
    state.aiChats = [chat].concat(state.aiChats.filter((item) => item.id !== chat.id)).slice(0, 30);
  }

  function applyWriteResponse(res, opts) {
    if (!res) return state.workspace;
    if (res.workspace) {
      state.workspace = res.workspace;
      return state.workspace;
    }
    const ws = state.workspace;
    if (!ws) return null;
    const o = opts || {};

    if (res.task && Array.isArray(ws.tasks)) {
      const idx = ws.tasks.findIndex((x) => x.id === res.task.id);
      if (idx >= 0) ws.tasks[idx] = res.task;
      else ws.tasks.unshift(res.task);
    }
    if (res.details && res.details.task && Array.isArray(ws.tasks)) {
      const t = res.details.task;
      const idx = ws.tasks.findIndex((x) => x.id === t.id);
      if (idx >= 0) ws.tasks[idx] = t;
    }
    if (res.deleted && Array.isArray(ws.tasks) && o.entity === "task") {
      ws.tasks = ws.tasks.filter((x) => x.id !== res.deleted && x.parent_task_id !== res.deleted);
    }
    if (res.timesheet && Array.isArray(ws.timesheets)) {
      const idx = ws.timesheets.findIndex((x) => x.id === res.timesheet.id);
      if (idx >= 0) ws.timesheets[idx] = res.timesheet;
      else ws.timesheets.unshift(res.timesheet);
    }
    if (res.deleted && Array.isArray(ws.timesheets) && o.entity === "timesheet") {
      ws.timesheets = ws.timesheets.filter((x) => x.id !== res.deleted);
    }
    if (res.discussion && Array.isArray(ws.discussions)) {
      ws.discussions.unshift(res.discussion);
    }
    if (res.allocation && Array.isArray(ws.allocations)) {
      const idx = ws.allocations.findIndex((x) => x.id === res.allocation.id);
      if (idx >= 0) ws.allocations[idx] = res.allocation;
      else ws.allocations.unshift(res.allocation);
    }
    if (res.deleted && Array.isArray(ws.allocations) && o.entity === "allocation") {
      ws.allocations = ws.allocations.filter((x) => x.id !== res.deleted);
    }
    if (Array.isArray(res.notifications)) {
      ws.notifications = res.notifications.concat(ws.notifications || []);
      ws.unreadNotificationCount = (ws.notifications || []).filter((n) => !n.is_read).length;
    }
    if (typeof res.unread === "number") {
      ws.unreadNotificationCount = res.unread;
      if (res.unread === 0 && Array.isArray(ws.notifications)) {
        ws.notifications.forEach((n) => { n.is_read = 1; });
      }
    }
    if (res.delta) {
      if (res.delta.metrics) ws.metrics = res.delta.metrics;
      if (Array.isArray(res.delta.updated_projects) && Array.isArray(ws.projects)) {
        res.delta.updated_projects.forEach((up) => {
          const idx = ws.projects.findIndex((p) => p.id === up.id);
          if (idx >= 0) ws.projects[idx] = up;
        });
      }
    }
    return ws;
  }

  function entCtx() {
    return {
      state,
      apiFetch,
      applyWriteResponse,
      showToast,
      render,
      loadWorkspace,
      esc,
      get TODAY_STR() { return getTodayStr(); },
      getAuthToken: () => authToken
    };
  }

  function esc(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(msg) {
    state.toast = msg;
    if (state.toastTimer) clearTimeout(state.toastTimer);
    renderToast();
    state.toastTimer = setTimeout(() => {
      state.toast = null;
      renderToast();
    }, 3200);
  }

  function renderToast() {
    let el = document.getElementById("ax-toast");
    if (!state.toast) {
      if (el) el.remove();
      return;
    }
    if (!el) {
      el = document.createElement("div");
      el.id = "ax-toast";
      el.className = "toast";
      document.body.appendChild(el);
    }
    el.textContent = state.toast;
  }

  async function apiFetch(url, options) {
    const opts = Object.assign({ method: "GET", headers: {} }, options || {});
    opts.headers = Object.assign({ "Content-Type": "application/json" }, opts.headers);
    if (authToken) opts.headers["Authorization"] = "Bearer " + authToken;
    if (state.workspace && state.workspace.currentWorkspace && state.workspace.currentWorkspace.id) {
      opts.headers["X-Workspace-Id"] = state.workspace.currentWorkspace.id;
    }
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      if (res.status === 401 && authToken) {
        authToken = null;
        state.currentUser = null;
        state.workspace = null;
        clearAiChats();
        state.aiDrawerOpen = false;
        await fetchAuthStatus();
      }
      const err = new Error(data.error || ("Request failed (" + res.status + ")"));
      err.status = res.status;
      throw err;
    }
    return data;
  }

  async function fetchAuthStatus() {
    state.authChecking = true;
    try {
      state.authStatus = await apiFetch("/api/auth/status");
      if (state.authStatus && state.authStatus.adminLoginId && !state.loginId) {
        state.loginId = state.authStatus.adminLoginId;
      }
    } catch (e) {
      state.loadError = e.message;
    } finally {
      state.authChecking = false;
      render();
    }
  }

  async function loadWorkspace() {
    state.loadingWorkspace = true;
    state.loadError = null;
    render();
    try {
      const ws = await apiFetch("/api/workspace");
      state.workspace = ws;
      state.boardServerTasks = null;
      state.currentUser = ws.currentUser;
      if (!state.timerProjectId && ws.projects[0]) state.timerProjectId = ws.projects[0].id;
      if (!state.timerMemberId) state.timerMemberId = ws.currentUser.id;
      if (!state.channelProjectId && ws.projects[0]) state.channelProjectId = ws.projects[0].id;
    } catch (e) {
      state.loadError = e.message;
    } finally {
      state.loadingWorkspace = false;
      render();
    }
  }

  function formatTimer(sec) {
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    return [h, m, s].map((n) => String(n).padStart(2, "0")).join(":");
  }

  function daysBetween(startDate, dateStr) {
    const d = new Date(dateStr + "T00:00:00Z");
    return Math.round((d.getTime() - startDate.getTime()) / 86400000);
  }

  function addDays(dateStr, delta) {
    const d = new Date(dateStr + "T00:00:00Z");
    d.setUTCDate(d.getUTCDate() + delta);
    return d.toISOString().slice(0, 10);
  }

  function getLocalTime(tz) {
    try {
      const now = new Date();
      const time = new Intl.DateTimeFormat("en-US", {
        hour: "2-digit", minute: "2-digit", hour12: true, timeZone: tz
      }).format(now);
      const hr = Number(new Intl.DateTimeFormat("en-US", {
        hour: "numeric", hour12: false, timeZone: tz
      }).format(now)) % 24;
      return { time, hr };
    } catch (_) {
      return { time: "--:--", hr: 12 };
    }
  }

  function teardownFluid() {
    if (stopFluidFn) {
      stopFluidFn();
      stopFluidFn = null;
    }
  }

  function startFluid(canvas) {
    teardownFluid();
    if (canvas && window.startAxitexFluid) {
      stopFluidFn = window.startAxitexFluid(canvas);
    }
  }

  function enterFromFluid() {
    const scr = document.getElementById("ax-fluid-screen");
    if (scr) scr.classList.add("exiting");
    setTimeout(() => {
      teardownFluid();
      state.showIntro = false;
      render();
    }, 320);
  }

  // ==================== RENDERERS ====================

  function renderFluidScreen(root) {
    root.innerHTML = `
      <div id="ax-fluid-screen" class="fluid-screen">
        <canvas id="ax-fluid-canvas" class="fluid-canvas" aria-label="Interactive Axitex fluid simulation"></canvas>
        <div class="fluid-overlay">
          <div class="fluid-top">
            <span class="fluid-brand-mark">AXITEX SOFTWARE</span>
            <button id="btn-skip-intro" class="fluid-skip" type="button">Skip Intro</button>
          </div>
          <div class="fluid-center">
            <div class="fluid-logo-box">
              <img src="${INTRO_LOGO_URL}" alt="Axitex Software Logo" referrerpolicy="no-referrer" />
            </div>
            <h1 class="fluid-title">Axitex Project Hub</h1>
            <p class="fluid-sub">Connecting ideas with smart technology</p>
            <button id="btn-enter-hub" class="fluid-cta" type="button">
              <span>Enter Project Hub</span>
              <span>&rarr;</span>
            </button>
          </div>
          <div class="fluid-hint">Move cursor, click, or drag anywhere to stir the fluid</div>
        </div>
      </div>
    `;

    startFluid(document.getElementById("ax-fluid-canvas"));
    document.getElementById("btn-enter-hub").onclick = enterFromFluid;
    document.getElementById("btn-skip-intro").onclick = enterFromFluid;
    window.onkeydown = function(e) {
      if (state.showIntro && e.key === "Enter") {
        enterFromFluid();
      }
    };
  }

  function renderAuthScreen(root) {
    const st = state.authStatus;
    if (!st) {
      root.innerHTML = `<div class="auth-wrap"><div style="color:var(--ax-subtle);font-size:14px;">Connecting to Axitex Python server...</div></div>`;
      return;
    }

    const hasSeededAccounts = (st.accounts || []).length > 0;

    let rightForm = "";
    if (!st.initialized) {
      rightForm = hasSeededAccounts && st.adminLoginId ? `
        <form id="setup-form" data-demo-claim="1" class="stack-16">
          <div>
            <div style="font-size:12px;font-weight:700;color:var(--ax-maroon);margin-bottom:4px;">Demo Workspace Initialization</div>
            <h2 style="font-size:20px;font-weight:700;">Set Initial Admin Password</h2>
            <p style="font-size:12.5px;color:var(--ax-subtle);margin-top:6px;line-height:1.5;">
              Claim admin access for <span class="mono" style="color:var(--ax-charcoal);font-weight:600;">${esc(st.adminLoginId)}</span>. Passwords are stored using salted scrypt hashing.
            </p>
          </div>
          ${state.authError ? `<div class="alert-err">${esc(state.authError)}</div>` : ""}
          <div>
            <label class="label">Admin Login ID</label>
            <input id="setup-admin-login" class="input mono" type="text" readonly value="${esc(st.adminLoginId)}" style="background:#F3F0ED;color:var(--ax-muted);" />
          </div>
          <div>
            <label class="label">Create Admin Password (min 8 chars)</label>
            <input id="setup-admin-pw" class="input" type="${state.showPassword ? "text" : "password"}" required placeholder="Enter a strong admin password" />
          </div>
          <div>
            <label class="label">Confirm Admin Password</label>
            <input id="setup-confirm-pw" class="input" type="${state.showPassword ? "text" : "password"}" required placeholder="Re-enter admin password" />
          </div>
          <div>
            <label class="label">Initial Team Password (optional, min 8 chars)</label>
            <input id="setup-team-pw" class="input" type="${state.showPassword ? "text" : "password"}" placeholder="Initial password for demo team members" />
          </div>
          <label style="display:inline-flex;align-items:center;gap:8px;font-size:12px;color:var(--ax-muted);cursor:pointer;">
            <input id="chk-show-pw" type="checkbox" ${state.showPassword ? "checked" : ""} /> Show passwords
          </label>
          <button class="btn btn-primary" type="submit" ${state.authBusy ? "disabled" : ""} style="width:100%;padding:11px 16px;font-size:13.5px;">
            ${state.authBusy ? "Securing Workspace..." : "Complete Setup & Sign In"}
          </button>
        </form>
      ` : `
        <form id="setup-form" data-demo-claim="0" class="stack-16">
          <div>
            <div style="font-size:12px;font-weight:700;color:var(--ax-maroon);margin-bottom:4px;">First-Run Installation Wizard</div>
            <h2 style="font-size:20px;font-weight:700;">Create Primary Administrator &amp; Workspace</h2>
            <p style="font-size:12.5px;color:var(--ax-subtle);margin-top:6px;line-height:1.5;">
              Provision your organization's real administrator account. Passwords are stored exclusively via salted scrypt on the Python server.
            </p>
          </div>
          ${state.authError ? `<div class="alert-err">${esc(state.authError)}</div>` : ""}
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
            <div>
              <label class="label">Administrator Name</label>
              <input id="setup-admin-name" class="input" type="text" required placeholder="e.g., Alex Rivera" />
            </div>
            <div>
              <label class="label">Admin Login ID</label>
              <input id="setup-admin-login" class="input mono" type="text" required placeholder="e.g., alex.rivera" />
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
            <div>
              <label class="label">Admin Email</label>
              <input id="setup-admin-email" class="input" type="email" placeholder="alex@company.com" />
            </div>
            <div>
              <label class="label">Initial Workspace Name</label>
              <input id="setup-ws-name" class="input" type="text" required value="Primary Delivery Hub" />
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
            <div>
              <label class="label">Password (min 8 chars)</label>
              <input id="setup-admin-pw" class="input" type="${state.showPassword ? "text" : "password"}" required placeholder="Strong password" />
            </div>
            <div>
              <label class="label">Confirm Password</label>
              <input id="setup-confirm-pw" class="input" type="${state.showPassword ? "text" : "password"}" required placeholder="Confirm password" />
            </div>
          </div>
          <label style="display:inline-flex;align-items:center;gap:8px;font-size:12px;color:var(--ax-muted);cursor:pointer;">
            <input id="chk-show-pw" type="checkbox" ${state.showPassword ? "checked" : ""} /> Show passwords
          </label>
          <button class="btn btn-primary" type="submit" ${state.authBusy ? "disabled" : ""} style="width:100%;padding:11px 16px;font-size:13.5px;">
            ${state.authBusy ? "Creating Admin & Workspace..." : "Create Admin & Enter Hub"}
          </button>
        </form>
      `;
    } else if (state.authMode === "invite") {
      rightForm = `
        <form id="invite-accept-form" class="stack-16">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
            <h2 style="font-size:20px;font-weight:700;">Account Sign Up</h2>
            <button type="button" id="btn-auth-back-login" class="btn btn-ghost" style="padding:5px 10px;font-size:12px;">Sign In</button>
          </div>
          <div class="auth-mode-switch" style="display:grid;grid-template-columns:1fr 1fr;padding:3px;border:1px solid var(--ax-border);border-radius:9px;background:var(--ax-canvas);">
            <button type="button" id="btn-auth-tab-login" class="seg-btn">Sign In</button>
            <button type="button" class="seg-btn active" aria-current="page">Sign Up</button>
          </div>
          <p style="font-size:12.5px;color:var(--ax-subtle);line-height:1.5;margin:0;">
            Team members and additional admins can activate an account using the secure invite token sent by a workspace administrator.
          </p>
          ${state.authError ? `<div class="alert-err">${esc(state.authError)}</div>` : ""}
          <div>
            <label class="label">Invite Token</label>
            <input id="inv-token" class="input mono" type="text" required placeholder="Paste invite token from your Admin" />
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
            <div>
              <label class="label">Full Name</label>
              <input id="inv-name" class="input" type="text" placeholder="Your name" />
            </div>
            <div>
              <label class="label">Choose Login ID</label>
              <input id="inv-login" class="input mono" type="text" required placeholder="e.g., priya.nair" />
            </div>
          </div>
          <div>
            <label class="label">Set Password (min 8 chars)</label>
            <input id="inv-pw" class="input" type="${state.showPassword ? "text" : "password"}" required placeholder="Create password" />
          </div>
          <button class="btn btn-primary" type="submit" ${state.authBusy ? "disabled" : ""} style="width:100%;padding:11px 16px;">
            ${state.authBusy ? "Activating..." : "Activate Account & Sign In"}
          </button>
        </form>
      `;
    } else if (state.authMode === "forgot-password") {
      rightForm = state.passwordRecoveryStep === "request" ? `
        <form id="password-recovery-request-form" class="stack-16">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
            <h2 style="font-size:20px;font-weight:700;">Reset your password</h2>
            <button type="button" id="btn-recovery-back-login" class="btn btn-ghost" style="padding:5px 10px;font-size:12px;">Sign In</button>
          </div>
          <p style="font-size:12.5px;color:var(--ax-subtle);line-height:1.5;margin:0;">
            Enter the mobile number you verified in your account. We’ll send a one-time recovery code if it matches an active account.
          </p>
          ${state.authError ? `<div class="alert-err">${esc(state.authError)}</div>` : ""}
          ${state.authNotice ? `<div class="alert-ok">${esc(state.authNotice)}</div>` : ""}
          <div>
            <label class="label" for="recovery-request-phone">Mobile number</label>
            <input id="recovery-request-phone" class="input mono" type="tel" required autocomplete="tel" value="${esc(state.passwordRecoveryPhone)}" placeholder="+14155552671" />
            <span style="display:block;margin-top:5px;font-size:11px;color:var(--ax-subtle);">Include your country code.</span>
          </div>
          <button class="btn btn-primary" type="submit" ${state.authBusy ? "disabled" : ""} style="width:100%;padding:11px 16px;">
            ${state.authBusy ? "Sending code..." : "Send recovery code"}
          </button>
        </form>
      ` : `
        <form id="password-recovery-verify-form" class="stack-16">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
            <h2 style="font-size:20px;font-weight:700;">Enter recovery code</h2>
            <button type="button" id="btn-recovery-back-login" class="btn btn-ghost" style="padding:5px 10px;font-size:12px;">Sign In</button>
          </div>
          <p style="font-size:12.5px;color:var(--ax-subtle);line-height:1.5;margin:0;">
            If the number is verified on an active account, enter the recovery code sent to ${esc(state.passwordRecoveryPhone)} and choose a new password.
          </p>
          ${state.authError ? `<div class="alert-err">${esc(state.authError)}</div>` : ""}
          ${state.authNotice ? `<div class="alert-ok">${esc(state.authNotice)}</div>` : ""}
          <div>
            <label class="label" for="recovery-code">One-time code</label>
            <input id="recovery-code" class="input mono" type="text" required inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{4,10}" maxlength="10" placeholder="Enter verification code" />
          </div>
          <div>
            <label class="label" for="recovery-new-password">New password</label>
            <input id="recovery-new-password" class="input" type="password" required minlength="8" autocomplete="new-password" placeholder="At least 8 characters" />
          </div>
          <button class="btn btn-primary" type="submit" ${state.authBusy ? "disabled" : ""} style="width:100%;padding:11px 16px;">
            ${state.authBusy ? "Verifying code..." : "Reset password"}
          </button>
        </form>
      `;
    } else {
      rightForm = `
        <form id="login-form" class="stack-16">
          <div class="auth-mode-switch" style="display:grid;grid-template-columns:1fr 1fr;padding:3px;border:1px solid var(--ax-border);border-radius:9px;background:var(--ax-canvas);">
            <button type="button" class="seg-btn active" aria-current="page">Sign In</button>
            <button type="button" id="btn-auth-open-signup" class="seg-btn">Sign Up</button>
          </div>
          <div>
            <h2 style="font-size:21px;font-weight:700;">Sign In</h2>
          </div>
          ${state.authError ? `<div class="alert-err">${esc(state.authError)}</div>` : ""}
          ${state.authNotice ? `<div class="alert-ok">${esc(state.authNotice)}</div>` : ""}
          <div>
            <label class="label">Login ID</label>
            <input id="login-id-input" class="input mono" type="text" required autocomplete="username" value="${esc(state.loginId)}" placeholder="Enter your Login ID" />
          </div>
          <div>
            <label class="label">Password</label>
            <input id="login-pw-input" class="input" type="${state.showPassword ? "text" : "password"}" required autocomplete="current-password" placeholder="Enter your password" />
          </div>
          <label style="display:inline-flex;align-items:center;gap:8px;font-size:12px;color:var(--ax-muted);cursor:pointer;">
            <input id="chk-show-pw" type="checkbox" ${state.showPassword ? "checked" : ""} /> Show password
          </label>
          <button type="button" id="btn-forgot-password" class="auth-forgot-link">Forgot password?</button>
          <button class="btn btn-primary" type="submit" ${state.authBusy ? "disabled" : ""} style="width:100%;padding:11px 16px;font-size:13.5px;">
            ${state.authBusy ? "Verifying Credentials..." : "Sign In"}
          </button>
        </form>
      `;
    }

    root.innerHTML = `
      <div class="auth-wrap">
        <canvas id="ax-auth-fluid-canvas" class="auth-fluid-canvas" aria-hidden="true"></canvas>
        <div class="auth-card">
          <div class="auth-right">${rightForm}</div>
        </div>
        <footer class="auth-footer">
          <span class="auth-footer-brand">Powered by Axitex</span>
          <nav class="auth-footer-links" aria-label="Footer">
            <a href="/help">Help</a>
            <a href="/privacy">Privacy</a>
            <a href="/support">Support</a>
            <a href="/legal">Legal</a>
          </nav>
        </footer>
      </div>
    `;

    startFluid(document.getElementById("ax-auth-fluid-canvas"));

    const chk = document.getElementById("chk-show-pw");
    if (chk) {
      chk.onchange = () => {
        state.showPassword = chk.checked;
        render();
      };
    }

    const openSignup = document.getElementById("btn-auth-open-signup");
    if (openSignup) openSignup.onclick = () => { state.authMode = "invite"; state.authError = null; render(); };
    const backLogin = document.getElementById("btn-auth-back-login");
    if (backLogin) backLogin.onclick = () => { state.authMode = "login"; state.authError = null; render(); };
    const signupTabLogin = document.getElementById("btn-auth-tab-login");
    if (signupTabLogin) signupTabLogin.onclick = () => { state.authMode = "login"; state.authError = null; render(); };
    const forgotPassword = document.getElementById("btn-forgot-password");
    if (forgotPassword) forgotPassword.onclick = () => {
      state.authMode = "forgot-password";
      state.passwordRecoveryStep = "request";
      state.authError = null;
      state.authNotice = null;
      render();
    };
    const recoveryBackLogin = document.getElementById("btn-recovery-back-login");
    if (recoveryBackLogin) recoveryBackLogin.onclick = () => {
      state.authMode = "login";
      state.passwordRecoveryStep = "request";
      state.authError = null;
      state.authNotice = null;
      render();
    };

    const recoveryRequestForm = document.getElementById("password-recovery-request-form");
    if (recoveryRequestForm) {
      recoveryRequestForm.onsubmit = async (e) => {
        e.preventDefault();
        state.passwordRecoveryPhone = document.getElementById("recovery-request-phone").value.trim();
        state.authBusy = true;
        state.authError = null;
        state.authNotice = null;
        render();
        try {
          const res = await apiFetch("/api/auth/password-reset/request", {
            method: "POST",
            body: JSON.stringify({ phone: state.passwordRecoveryPhone })
          });
          state.passwordRecoveryStep = "verify";
          state.authNotice = res.message;
        } catch (err) {
          state.authError = err.message;
        } finally {
          state.authBusy = false;
          render();
        }
      };
    }

    const recoveryVerifyForm = document.getElementById("password-recovery-verify-form");
    if (recoveryVerifyForm) {
      recoveryVerifyForm.onsubmit = async (e) => {
        e.preventDefault();
        const code = document.getElementById("recovery-code").value.trim();
        const newPassword = document.getElementById("recovery-new-password").value;
        state.authBusy = true;
        state.authError = null;
        state.authNotice = null;
        render();
        try {
          const res = await apiFetch("/api/auth/password-reset/verify", {
            method: "POST",
            body: JSON.stringify({ phone: state.passwordRecoveryPhone, code, new_password: newPassword })
          });
          state.authMode = "login";
          state.passwordRecoveryStep = "request";
          state.passwordRecoveryPhone = "";
          state.authNotice = res.message;
        } catch (err) {
          state.authError = err.message;
        } finally {
          state.authBusy = false;
          render();
        }
      };
    }

    const invForm = document.getElementById("invite-accept-form");
    if (invForm) {
      invForm.onsubmit = async (e) => {
        e.preventDefault();
        state.authBusy = true; state.authError = null; render();
        try {
          const res = await apiFetch("/api/invites/accept", {
            method: "POST",
            body: JSON.stringify({
              token: document.getElementById("inv-token").value.trim(),
              name: document.getElementById("inv-name").value.trim(),
              login_id: document.getElementById("inv-login").value.trim(),
              password: document.getElementById("inv-pw").value
            })
          });
          authToken = res.token;
          state.currentUser = res.user;
          state.activeView = "dashboard";
          state.selectedProjectId = "all";
          state.authMode = "login";
          await loadWorkspace();
          showToast("Account activated — signed in as " + res.user.name);
        } catch (err) {
          state.authError = err.message;
        } finally {
          state.authBusy = false;
          render();
        }
      };
    }

    const setupForm = document.getElementById("setup-form");
    if (setupForm) {
      setupForm.onsubmit = async (e) => {
        e.preventDefault();
        const isDemoClaim = setupForm.getAttribute("data-demo-claim") === "1";
        const a1 = document.getElementById("setup-admin-pw").value;
        const a2 = document.getElementById("setup-confirm-pw").value;
        const teamEl = document.getElementById("setup-team-pw");
        const t1 = teamEl ? teamEl.value : "";
        if (a1.length < 8) { state.authError = "Administrator password must be at least 8 characters."; render(); return; }
        if (a1 !== a2) { state.authError = "Passwords do not match."; render(); return; }
        if (t1 && t1.length < 8) { state.authError = "Initial team password must be at least 8 characters."; render(); return; }
        const payload = { admin_password: a1, team_password: t1 };
        if (!isDemoClaim) {
          payload.admin_name = (document.getElementById("setup-admin-name").value || "").trim();
          payload.admin_login_id = (document.getElementById("setup-admin-login").value || "").trim();
          payload.admin_email = (document.getElementById("setup-admin-email").value || "").trim();
          payload.workspace_name = (document.getElementById("setup-ws-name").value || "").trim();
        }
        state.authBusy = true; state.authError = null; render();
        try {
          const res = await apiFetch("/api/auth/setup", {
            method: "POST",
            body: JSON.stringify(payload)
          });
          authToken = res.token;
          state.currentUser = res.user;
          state.activeView = "dashboard";
          state.selectedProjectId = "all";
          await loadWorkspace();
          showToast("Workspace secured — signed in as " + res.user.name);
        } catch (err) {
          state.authError = err.message;
        } finally {
          state.authBusy = false;
          render();
        }
      };
    }

    const loginForm = document.getElementById("login-form");
    if (loginForm) {
      loginForm.onsubmit = async (e) => {
        e.preventDefault();
        const lid = document.getElementById("login-id-input").value.trim();
        const pw = document.getElementById("login-pw-input").value;
        state.loginId = lid;
        state.authBusy = true; state.authError = null; state.authNotice = null; render();
        try {
          const res = await apiFetch("/api/auth/login", {
            method: "POST",
            body: JSON.stringify({ login_id: lid, password: pw })
          });
          authToken = res.token;
          state.currentUser = res.user;
          state.activeView = "dashboard";
          state.selectedProjectId = "all";
          clearAiChats();
          await loadWorkspace();
          showToast("Signed in as " + res.user.name);
        } catch (err) {
          state.authError = err.message;
        } finally {
          state.authBusy = false;
          render();
        }
      };
    }
  }

  function buildSmoothPath(pts) {
    if (!pts.length) return "";
    let d = `M ${pts[0].x} ${pts[0].y}`;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[i], p1 = pts[i + 1];
      const cx = (p0.x + p1.x) / 2;
      d += ` C ${cx} ${p0.y}, ${cx} ${p1.y}, ${p1.x} ${p1.y}`;
    }
    return d;
  }

  function formatMoney(amount, currencyCode) {
    if (amount === null || amount === undefined || amount === "") return "Not set";
    const num = Number(amount);
    if (!Number.isFinite(num)) return "Not set";
    const code = CURRENCIES.includes(String(currencyCode || "").toUpperCase())
      ? String(currencyCode).toUpperCase()
      : "USD";
    const formatted = num.toLocaleString("en-US", {
      minimumFractionDigits: Number.isInteger(num) ? 0 : 2,
      maximumFractionDigits: 2
    });
    return code + " " + formatted;
  }

  function formatShortDate(iso) {
    if (!iso || iso.length < 10) return String(iso || "");
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const m = parseInt(iso.slice(5, 7), 10) - 1;
    const d = parseInt(iso.slice(8, 10), 10);
    return (months[m] || "") + " " + d;
  }

  function getRangeWindow(rangeKey) {
    const today = getTodayStr();
    const yr = today.slice(0, 4);
    if (rangeKey === "7d") {
      return { key: "7d", days: 7, start: addDays(today, -6), end: today, label: "Last 7 Days (" + formatShortDate(addDays(today, -6)) + " – " + formatShortDate(today) + ", " + yr + ")" };
    }
    if (rangeKey === "30d") {
      return { key: "30d", days: 30, start: addDays(today, -29), end: today, label: "Last 30 Days (" + formatShortDate(addDays(today, -29)) + " – " + formatShortDate(today) + ", " + yr + ")" };
    }
    if (rangeKey === "90d") {
      return { key: "90d", days: 90, start: addDays(today, -89), end: today, label: "Last 90 Days (" + formatShortDate(addDays(today, -89)) + " – " + formatShortDate(today) + ", " + yr + ")" };
    }
    return { key: "all", days: null, start: null, end: null, label: "All Time" };
  }

  function createProjectWizard(ws) {
    const today = getTodayStr();
    return {
      step: 1,
      submitting: false,
      error: null,
      draft: {
        name: "",
        client: "",
        lead_id: ws.currentUser.id,
        approver_id: "",
        color: "#8B1E20",
        start_date: today,
        end_date: addDays(today, 27),
        description: "",
        estimated_effort_hours: 180,
        financial_budget: "",
        currency_code: "USD",
        member_ids: ws.team.filter((m) => m.role_type === "admin").map((m) => m.id)
      },
      createdProject: null,
      setupItems: []
    };
  }

  function buildStarterSetupItems(proj, ws) {
    const today = getTodayStr();
    const start = proj.start_date || today;
    const end = proj.end_date || addDays(start, 27);
    const spanDays = Math.max(4, daysBetween(new Date(start + "T00:00:00Z"), end));
    const midStart = addDays(start, Math.min(2, Math.floor(spanDays * 0.15)));
    const midEnd = addDays(start, Math.max(3, Math.floor(spanDays * 0.72)));
    const defaultAssignee = proj.lead_id || ws.currentUser.id;
    return [
      {
        kind: "milestone",
        title: "Phase 1: Kickoff & Architecture Sign-off",
        phase: "Discovery",
        target_date: start,
        start_date: start,
        due_date: start,
        estimated_hours: 0,
        assignee_id: defaultAssignee,
        priority: "high"
      },
      {
        kind: "deliverable",
        title: "Phase 2: Core Engineering Deliverable",
        phase: "Execution",
        target_date: midEnd,
        start_date: midStart,
        due_date: midEnd,
        estimated_hours: 40,
        assignee_id: defaultAssignee,
        priority: "high"
      },
      {
        kind: "milestone",
        title: "Phase 3: UAT Sign-off & Release Readiness",
        phase: "Launch",
        target_date: end,
        start_date: end,
        due_date: end,
        estimated_hours: 0,
        assignee_id: defaultAssignee,
        priority: "critical"
      }
    ];
  }

  function openMilestoneSetupForProject(proj, ws) {
    state.projectWizard = {
      step: 3,
      submitting: false,
      error: null,
      draft: null,
      createdProject: proj,
      setupItems: buildStarterSetupItems(proj, ws)
    };
  }

  function getDashboardContext(ws) {
    const memberMap = new Map(ws.team.map((m) => [m.id, m]));
    const projectMap = new Map(ws.projects.map((p) => [p.id, p]));
    const rangeWin = getRangeWindow(state.dashRange);
    const flowWin = getRangeWindow(state.flowRange);

    const filteredProjects = ws.projects.filter((p) => {
      if (state.selectedProjectId !== "all" && p.id !== state.selectedProjectId) return false;
      if (state.dashManagerId !== "all" && p.lead_id !== state.dashManagerId) return false;
      return true;
    });
    const projectIdSet = new Set(filteredProjects.map((p) => p.id));

    const projectScopedTasks = ws.tasks.filter((t) => projectIdSet.has(t.project_id));
    const filteredTasksAll = rangeWin.start
      ? projectScopedTasks.filter((t) => t.start_date <= rangeWin.end && t.due_date >= rangeWin.start)
      : projectScopedTasks;

    // DASH-07: Exclude cancelled tasks from both completion measures
    const eligibleTasks = filteredTasksAll.filter((t) => t.status !== "cancelled");
    const cancelledTasks = filteredTasksAll.filter((t) => t.status === "cancelled");
    const completedTasks = eligibleTasks.filter((t) => t.status === "completed");
    const inProgressTasks = eligibleTasks.filter((t) => t.status === "in_progress");
    const inReviewTasks = eligibleTasks.filter((t) => t.status === "in_review");
    const inFlightTasks = eligibleTasks.filter((t) => t.status === "in_progress" || t.status === "in_review");

    const completedCount = completedTasks.length;
    const eligibleCount = eligibleTasks.length;
    const taskCompletionRate = eligibleCount > 0 ? Math.round((completedCount / eligibleCount) * 100) : 0;

    // Effort-weighted progress = sum(progress/100 * estimated_hours) / sum(estimated_hours) where estimated_hours > 0
    const weightedTasks = eligibleTasks.filter((t) => Number(t.estimated_hours || 0) > 0);
    const effortWeightedNumerator = Math.round(
      weightedTasks.reduce((s, t) => s + ((Number(t.progress || 0) / 100) * Number(t.estimated_hours || 0)), 0) * 10
    ) / 10;
    const effortWeightedDenominator = Math.round(
      weightedTasks.reduce((s, t) => s + Number(t.estimated_hours || 0), 0) * 10
    ) / 10;
    const effortWeightedProgress = effortWeightedDenominator > 0
      ? Math.round((effortWeightedNumerator / effortWeightedDenominator) * 100)
      : 0;

    // Timesheets scoped to active projects and active date range
    const projectScopedTimesheets = ws.timesheets.filter((ts) => projectIdSet.has(ts.project_id));
    const filteredTimesheets = rangeWin.start
      ? projectScopedTimesheets.filter((ts) => ts.work_date >= rangeWin.start && ts.work_date <= rangeWin.end)
      : projectScopedTimesheets;

    const totalLoggedHours = Math.round(filteredTimesheets.reduce((s, ts) => s + Number(ts.hours || 0), 0) * 10) / 10;
    const approvedHours = Math.round(filteredTimesheets.filter((ts) => ts.status === "approved").reduce((s, ts) => s + Number(ts.hours || 0), 0) * 10) / 10;
    const pendingHours = Math.round(filteredTimesheets.filter((ts) => ts.status !== "approved").reduce((s, ts) => s + Number(ts.hours || 0), 0) * 10) / 10;
    const billableHours = Math.round(filteredTimesheets.filter((ts) => ts.billable).reduce((s, ts) => s + Number(ts.hours || 0), 0) * 10) / 10;
    const billableRatio = totalLoggedHours > 0 ? Math.round((billableHours / totalLoggedHours) * 100) : 0;

    // DASH-08: Consistent daily buckets for Delivery Flow chart (7D / 30D / 90D)
    const hoursByDate = new Map();
    const entriesByDate = new Map();
    projectScopedTimesheets.forEach((ts) => {
      const h = Number(ts.hours || 0);
      hoursByDate.set(ts.work_date, (hoursByDate.get(ts.work_date) || 0) + h);
      entriesByDate.set(ts.work_date, (entriesByDate.get(ts.work_date) || 0) + 1);
    });
    const completedAllNonCancelled = projectScopedTasks.filter((t) => t.status === "completed");
    const flowBuckets = [];
    for (let i = 0; i < flowWin.days; i++) {
      const ds = addDays(flowWin.start, i);
      const hrs = Math.round((hoursByDate.get(ds) || 0) * 10) / 10;
      const entries = entriesByDate.get(ds) || 0;
      const dailyComp = completedAllNonCancelled.filter((t) => t.due_date === ds).length;
      const cumComp = completedAllNonCancelled.filter((t) => t.due_date <= ds).length;
      flowBuckets.push({
        date: ds,
        label: formatShortDate(ds),
        hours: hrs,
        timesheetEntries: entries,
        dailyCompleted: dailyComp,
        completedDeliverables: cumComp
      });
    }
    const flowTotalLoggedHours = Math.round(flowBuckets.reduce((s, b) => s + b.hours, 0) * 10) / 10;
    const flowTotalEntries = flowBuckets.reduce((s, b) => s + b.timesheetEntries, 0);
    const flowLatestCompleted = flowBuckets.length ? flowBuckets[flowBuckets.length - 1].completedDeliverables : 0;
    const flowIsEmpty = flowTotalLoggedHours === 0 && flowLatestCompleted === 0;

    const hasActiveFilters = state.selectedProjectId !== "all" || state.dashManagerId !== "all" || state.dashRange !== "all";
    const selProjObj = state.selectedProjectId !== "all" ? projectMap.get(state.selectedProjectId) : null;
    const selMgrObj = state.dashManagerId !== "all" ? memberMap.get(state.dashManagerId) : null;
    const scopeParts = [
      selProjObj ? selProjObj.code + " · " + selProjObj.name : "All Projects",
      selMgrObj ? "Lead: " + selMgrObj.name : "All Managers",
      rangeWin.label
    ];

    return {
      memberMap,
      projectMap,
      rangeWin,
      flowWin,
      filteredProjects,
      projectIdSet,
      filteredTasksAll,
      eligibleTasks,
      cancelledTasks,
      completedTasks,
      inProgressTasks,
      inReviewTasks,
      inFlightTasks,
      completedCount,
      eligibleCount,
      taskCompletionRate,
      weightedTasks,
      effortWeightedNumerator,
      effortWeightedDenominator,
      effortWeightedProgress,
      filteredTimesheets,
      totalLoggedHours,
      approvedHours,
      pendingHours,
      billableHours,
      billableRatio,
      flowBuckets,
      flowTotalLoggedHours,
      flowTotalEntries,
      flowLatestCompleted,
      flowIsEmpty,
      hasActiveFilters,
      scopeSummary: scopeParts.join(" · ")
    };
  }

  function renderDashboardView(ws) {
    const isAdmin = ws.currentUser.role_type === "admin";
    const ctx = getDashboardContext(ws);
    const { memberMap, projectMap, filteredProjects } = ctx;

    // Managers available in filter dropdown (leads of visible projects + all team)
    const leadIds = Array.from(new Set(ws.projects.map((p) => p.lead_id)));
    const managerOptions = ws.team.filter((m) => leadIds.includes(m.id) || m.role_type === "admin");

    const upcoming = ctx.eligibleTasks
      .filter((t) => t.status !== "completed")
      .sort((a, b) => a.due_date.localeCompare(b.due_date))
      .slice(0, 5);

    const totalEstEffort = filteredProjects.reduce((s, p) => s + Number(p.estimated_effort_hours || p.budget_hours || 0), 0);
    const atRiskCount = filteredProjects.filter((p) => p.status === "At Risk").length;

    // DASH-07 explicit formula hover tooltip
    const completionFormulaTip = [
      "Tasks completed: " + ctx.completedCount + " / " + ctx.eligibleCount + " eligible tasks x 100 = " + ctx.taskCompletionRate + "%",
      "Effort-weighted progress: " + ctx.effortWeightedNumerator.toFixed(1) + "h earned / " + ctx.effortWeightedDenominator.toFixed(1) + "h valid est. effort x 100 = " + ctx.effortWeightedProgress + "%",
      "Cancelled tasks excluded: " + ctx.cancelledTasks.length
    ].join("\n");

    // DASH-08 Delivery Flow Dual-Axis SVG geometry
    const buckets = ctx.flowBuckets;
    const W = 720, H = 235, padL = 44, padR = 44, padT = 22, padB = 34;
    const pw = W - padL - padR, ph = H - padT - padB;
    const maxHours = Math.max(8, Math.ceil(Math.max(...buckets.map((b) => b.hours), 0) / 4) * 4);
    const maxTasks = Math.max(4, Math.ceil(Math.max(...buckets.map((b) => b.completedDeliverables), 0) * 1.25));
    const slotW = buckets.length > 0 ? pw / buckets.length : pw;
    const barW = Math.max(3, Math.min(24, slotW * 0.56));
    const xCenter = (i) => padL + i * slotW + slotW / 2;
    const yHours = (v) => padT + ph - (v / maxHours) * ph;
    const yTasks = (v) => padT + ph - (v / maxTasks) * ph;
    const delivPts = buckets.map((b, i) => ({ x: xCenter(i), y: yTasks(b.completedDeliverables), b }));
    const delivPath = delivPts.length > 1
      ? delivPts.map((pt, idx) => (idx === 0 ? "M " : "L ") + pt.x.toFixed(1) + " " + pt.y.toFixed(1)).join(" ")
      : "";
    const tickEvery = buckets.length <= 7 ? 1 : (buckets.length <= 30 ? 5 : 15);
    const lastB = buckets[buckets.length - 1] || { date: getTodayStr(), hours: 0, timesheetEntries: 0, completedDeliverables: 0 };

    return `
      <div class="stack-24">
        <!-- DASH-06: Consistent Global Dashboard Filter Bar -->
        <div class="panel dash-filter-bar">
          <div class="dash-filter-controls">
            <span style="font-size:12px;font-weight:700;color:var(--ax-subtle);">Filters</span>
            <select id="dash-filter-proj" class="select" style="width:auto;min-width:190px;font-size:12.5px;padding:7px 10px;" aria-label="Filter by Project">
              <option value="all" ${state.selectedProjectId === "all" ? "selected" : ""}>All Projects (${ws.projects.length})</option>
              ${ws.projects.map((p) => `<option value="${esc(p.id)}" ${state.selectedProjectId === p.id ? "selected" : ""}>${esc(p.code)} &middot; ${esc(p.name)}</option>`).join("")}
            </select>
            <select id="dash-filter-mgr" class="select" style="width:auto;min-width:170px;font-size:12.5px;padding:7px 10px;" aria-label="Filter by Project Manager">
              <option value="all" ${state.dashManagerId === "all" ? "selected" : ""}>All Project Managers</option>
              ${managerOptions.map((m) => `<option value="${esc(m.id)}" ${state.dashManagerId === m.id ? "selected" : ""}>Lead: ${esc(m.name)}</option>`).join("")}
            </select>
            <div class="seg-group" role="group" aria-label="Global Date Range">
              ${[
                ["all", "All Time"],
                ["7d", "7D"],
                ["30d", "30D"],
                ["90d", "90D"]
              ].map(([k, lbl]) => `
                <button type="button" class="seg-btn ${state.dashRange === k ? "active" : ""}" data-dash-range="${k}">${lbl}</button>
              `).join("")}
            </div>
          </div>
          <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
            <span class="mono" style="font-size:11.5px;color:var(--ax-subtle);">${filteredProjects.length} proj &middot; ${ctx.eligibleCount} eligible tasks</span>
            <button id="btn-dash-clear-filters" type="button" class="btn btn-ghost" style="padding:6px 12px;font-size:12px;" ${ctx.hasActiveFilters ? "" : "disabled"}>Clear Filters</button>
          </div>
        </div>

        <!-- DASH-06 & DASH-07: Interactive Clickable KPI Bar -->
        <div class="kpi-bar">
          <button type="button" class="kpi-cell clickable" data-kpi-drill="projects" title="Click to inspect filtered projects and reconcile effort & financial budgets">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
              <span style="font-size:12px;color:var(--ax-subtle);font-weight:500;">${isAdmin ? "Active Projects" : "Assigned Projects"}</span>
              <span class="kpi-drill-hint">Inspect &rarr;</span>
            </div>
            <div style="display:flex;align-items:baseline;justify-content:space-between;gap:8px;">
              <span class="kpi-val tabular">${filteredProjects.length}</span>
              <span class="tabular" style="font-size:12px;color:${atRiskCount > 0 ? "var(--ax-orange-dark)" : "var(--ax-green)"};font-weight:600;">${atRiskCount} at risk</span>
            </div>
            <div class="kpi-sub-row">
              <span>Est. Effort Baseline</span>
              <span class="mono" style="color:var(--ax-charcoal);font-weight:600;">${totalEstEffort}h</span>
            </div>
          </button>

          <button type="button" class="kpi-cell clickable" data-kpi-drill="completion" title="${esc(completionFormulaTip)}">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
              <span style="font-size:12px;color:var(--ax-subtle);font-weight:500;">Tasks completed</span>
              <span class="kpi-drill-hint">Formulas &rarr;</span>
            </div>
            <div style="display:flex;align-items:baseline;justify-content:space-between;gap:8px;">
              <span class="kpi-val tabular" style="color:var(--ax-maroon);">${ctx.taskCompletionRate}%</span>
              <span class="mono" style="font-size:12px;color:var(--ax-subtle);">${ctx.completedCount} / ${ctx.eligibleCount} tasks</span>
            </div>
            <div class="kpi-sub-row">
              <span>Effort-weighted progress</span>
              <span class="mono" style="color:var(--ax-charcoal);font-weight:700;">${ctx.effortWeightedProgress}% (${ctx.effortWeightedNumerator.toFixed(0)}/${ctx.effortWeightedDenominator.toFixed(0)}h)</span>
            </div>
          </button>

          <button type="button" class="kpi-cell clickable" data-kpi-drill="inflight" title="Click to inspect all tasks currently In Progress or In Review">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
              <span style="font-size:12px;color:var(--ax-subtle);font-weight:500;">Active In Flight</span>
              <span class="kpi-drill-hint">Inspect &rarr;</span>
            </div>
            <div style="display:flex;align-items:baseline;justify-content:space-between;gap:8px;">
              <span class="kpi-val tabular" style="color:var(--ax-orange);">${ctx.inFlightTasks.length}</span>
              <span class="tabular" style="font-size:12px;color:var(--ax-subtle);">${ctx.inProgressTasks.length} progressing &middot; ${ctx.inReviewTasks.length} review</span>
            </div>
            <div class="kpi-sub-row">
              <span>Excluded Cancelled</span>
              <span class="mono">${ctx.cancelledTasks.length} task${ctx.cancelledTasks.length === 1 ? "" : "s"}</span>
            </div>
          </button>

          <button type="button" class="kpi-cell clickable" data-kpi-drill="hours" title="Click to reconcile every logged timesheet entry matching active filters">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
              <span style="font-size:12px;color:var(--ax-subtle);font-weight:500;">Logged Timesheet Hours</span>
              <span class="kpi-drill-hint">Reconcile &rarr;</span>
            </div>
            <div style="display:flex;align-items:baseline;justify-content:space-between;gap:8px;">
              <span class="kpi-val tabular">${ctx.totalLoggedHours.toFixed(1)}h</span>
              <span class="tabular" style="font-size:12px;color:var(--ax-green);font-weight:600;">${ctx.billableRatio}% billable</span>
            </div>
            <div class="kpi-sub-row">
              <span>Approved / Pending</span>
              <span class="mono" style="color:var(--ax-charcoal);font-weight:600;">${ctx.approvedHours.toFixed(1)}h / ${ctx.pendingHours.toFixed(1)}h</span>
            </div>
          </button>
        </div>

        <div class="grid-12">
          <!-- DASH-08: Clarified Delivery Flow & Logged Effort Chart -->
          <div class="panel panel-pad col-8" style="display:flex;flex-direction:column;justify-content:space-between;">
            <div style="display:flex;flex-wrap:wrap;align-items:flex-start;justify-content:space-between;gap:12px;margin-bottom:10px;">
              <div>
                <h2 style="font-size:15.5px;font-weight:700;">Delivery Flow &amp; Logged Effort</h2>
                <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">
                  ${esc(ctx.flowWin.label)} &middot; Daily buckets &middot; Reconciled directly to Timesheets &amp; Tasks
                </p>
              </div>
              <div class="seg-group" role="group" aria-label="Chart Range">
                ${["7d", "30d", "90d"].map((r) => `
                  <button type="button" class="seg-btn ${state.flowRange === r ? "active" : ""}" data-flow-range="${r}">${r.toUpperCase()}</button>
                `).join("")}
              </div>
            </div>

            <!-- Legend + Live Readout -->
            <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;padding:8px 12px;border-radius:8px;background:var(--ax-canvas);border:1px solid var(--ax-divider);margin-bottom:10px;font-size:11.5px;">
              <div style="display:flex;align-items:center;gap:16px;flex-wrap:wrap;color:var(--ax-muted);">
                <span><span class="cap-swatch" style="background:var(--ax-orange);"></span>Daily Logged Effort <span class="mono">(h &middot; Timesheets: ${ctx.flowTotalLoggedHours.toFixed(1)}h)</span></span>
                <span><span class="cap-swatch" style="background:var(--ax-maroon);"></span>Completed Deliverables <span class="mono">(cumul. tasks: ${ctx.flowLatestCompleted})</span></span>
              </div>
              <div id="chart-readout" class="mono" style="display:flex;gap:12px;font-size:11.5px;flex-wrap:wrap;">
                <span style="color:var(--ax-subtle);">${esc(lastB.date)}</span>
                <span style="color:var(--ax-orange-dark);font-weight:600;">Logged ${lastB.hours.toFixed(1)}h (${lastB.timesheetEntries})</span>
                <span style="color:var(--ax-maroon);font-weight:600;">Completed ${lastB.completedDeliverables} tasks</span>
              </div>
            </div>

            ${ctx.flowIsEmpty ? `
              <div style="height:220px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;border:1px dashed var(--ax-border);border-radius:10px;padding:20px;color:var(--ax-subtle);">
                <div style="font-size:13.5px;font-weight:600;color:var(--ax-charcoal);">No logged timesheet effort or completed deliverables in this window</div>
                <div style="font-size:12px;margin-top:4px;max-width:400px;">Adjust the project/manager filters, switch to a wider 30D or 90D window, or log hours in Timesheets.</div>
                <div style="display:flex;gap:8px;margin-top:12px;">
                  ${ctx.hasActiveFilters ? `<button type="button" class="btn btn-ghost" data-dash-reset-empty="1">Clear Filters</button>` : ""}
                  <button type="button" class="btn btn-soft" data-nav="timesheets">Open Timesheets</button>
                </div>
              </div>
            ` : `
              <div style="width:100%;overflow-x:auto;">
                <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:235px;display:block;" role="img" aria-label="Daily Logged Effort in hours and Cumulative Completed Deliverables count">
                  <!-- Axis Titles -->
                  <text x="${padL}" y="12" fill="#C85612" font-size="10" font-weight="600" font-family="DM Sans, sans-serif">Logged Effort (Hours)</text>
                  <text x="${W - padR}" y="12" text-anchor="end" fill="#8B1E20" font-size="10" font-weight="600" font-family="DM Sans, sans-serif">Completed Deliverables (Tasks)</text>

                  <!-- Gridlines & Left/Right Axis Ticks -->
                  ${[0, 0.25, 0.5, 0.75, 1].map((frac) => {
                    const y = padT + ph - frac * ph;
                    const hTick = Math.round(maxHours * frac);
                    const tTick = Math.round(maxTasks * frac);
                    return `
                      <line x1="${padL}" x2="${W - padR}" y1="${y}" y2="${y}" stroke="#EFECE9" stroke-width="1"/>
                      <text x="${padL - 8}" y="${y + 3}" text-anchor="end" fill="#A09B96" font-size="10" font-family="JetBrains Mono, monospace">${hTick}h</text>
                      <text x="${W - padR + 8}" y="${y + 3}" text-anchor="start" fill="#A09B96" font-size="10" font-family="JetBrains Mono, monospace">${tTick}</text>
                    `;
                  }).join("")}

                  <!-- Series 1: Daily Logged Effort (Orange Bars, sourced from Timesheets) -->
                  ${buckets.map((b, i) => {
                    const cx = xCenter(i);
                    const bh = (b.hours / maxHours) * ph;
                    const by = padT + ph - bh;
                    return b.hours > 0
                      ? `<rect x="${(cx - barW / 2).toFixed(1)}" y="${by.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(2, bh).toFixed(1)}" rx="2.5" fill="#E66A1F" fill-opacity="0.82"/>`
                      : "";
                  }).join("")}

                  <!-- Series 2: Cumulative Completed Deliverables (Maroon Line) -->
                  ${delivPath ? `<path d="${delivPath}" fill="none" stroke="#8B1E20" stroke-width="2.25" stroke-linecap="round" stroke-linejoin="round"/>` : ""}

                  <!-- Markers, X-axis Labels & Hover Hit Strips -->
                  ${buckets.map((b, i) => {
                    const cx = xCenter(i);
                    const ty = yTasks(b.completedDeliverables);
                    const showTick = i === 0 || i === buckets.length - 1 || i % tickEvery === 0;
                    const showDot = buckets.length <= 30 || i % 5 === 0 || i === buckets.length - 1;
                    return `
                      <g class="chart-pt" data-date="${esc(b.date)}" data-hrs="${b.hours.toFixed(1)}" data-entries="${b.timesheetEntries}" data-deliv="${b.completedDeliverables}" data-daily-deliv="${b.dailyCompleted}" style="cursor:pointer;">
                        <title>${esc(b.date)} | Daily Logged Effort: ${b.hours.toFixed(1)}h (${b.timesheetEntries} timesheet entries) | Cumulative Completed Deliverables: ${b.completedDeliverables} tasks</title>
                        <rect x="${(padL + i * slotW).toFixed(1)}" y="${padT}" width="${slotW.toFixed(1)}" height="${ph}" fill="transparent"/>
                        ${showDot ? `<circle cx="${cx.toFixed(1)}" cy="${ty.toFixed(1)}" r="${buckets.length <= 10 ? 3.5 : 2.3}" fill="#FFFFFF" stroke="#8B1E20" stroke-width="1.8"/>` : ""}
                        ${showTick ? `<text x="${cx.toFixed(1)}" y="${H - 10}" text-anchor="middle" fill="#78716C" font-size="10" font-family="JetBrains Mono, monospace">${esc(b.label)}</text>` : ""}
                      </g>
                    `;
                  }).join("")}
                </svg>
              </div>
            `}

            <form id="dash-ai-form" style="margin-top:16px;padding-top:16px;border-top:1px solid var(--ax-divider);display:flex;gap:10px;flex-wrap:wrap;">
              <input id="dash-ai-input" class="input" style="flex:1;min-width:220px;" type="text" placeholder="Ask Estimate Ai to diagnose blockers, rebalance tasks, or forecast delivery..." />
              <button class="btn btn-primary" type="submit">Ask Estimate Ai</button>
            </form>
          </div>

          <div class="panel panel-pad col-4" style="display:flex;flex-direction:column;">
            <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:14px;">
              <h2 style="font-size:15.5px;font-weight:700;">Upcoming Schedule</h2>
              <button type="button" data-nav="gantt" style="background:none;border:none;color:var(--ax-maroon);font-size:12px;font-weight:600;cursor:pointer;">Open Gantt &rarr;</button>
            </div>
            <div style="flex:1;">
              ${upcoming.length === 0 ? `<div style="padding:36px 0;text-align:center;color:var(--ax-subtle);font-size:13px;">No open tasks match the active dashboard filters.</div>` : upcoming.map((t) => {
                const p = projectMap.get(t.project_id);
                const m = memberMap.get(t.assignee_id);
                return `
                  <button type="button" data-open-task="${esc(t.id)}" style="width:100%;text-align:left;background:none;border:none;border-bottom:1px solid var(--ax-divider);padding:11px 4px;cursor:pointer;">
                    <div style="display:flex;justify-content:space-between;font-size:11.5px;color:var(--ax-subtle);">
                      <span>${esc(p ? p.code : "")} &middot; ${t.is_milestone ? "Milestone (0h)" : esc(t.priority)}</span>
                      <span class="mono">${esc(t.due_date.slice(5))}</span>
                    </div>
                    <div class="truncate" style="font-size:13.5px;font-weight:600;color:var(--ax-charcoal);margin-top:3px;">${esc(t.title)}</div>
                    <div style="display:flex;align-items:center;gap:10px;margin-top:7px;">
                      <div class="prog-track"><div class="prog-fill" style="width:${t.progress}%;background:${esc(p ? p.color : "#8B1E20")};"></div></div>
                      <span class="mono" style="font-size:11px;color:var(--ax-subtle);">${t.progress}% &middot; ${esc(m ? m.initials : "--")}</span>
                    </div>
                  </button>
                `;
              }).join("")}
            </div>
          </div>
        </div>

        <div class="grid-12">
          <!-- DASH-09 & DASH-04: Clickable Project Portfolio with Effort/Budget Separation & Reconciled Hours -->
          <div class="panel col-8" style="overflow:hidden;">
            <div class="panel-head">
              <div>
                <h2 style="font-size:15.5px;font-weight:700;">Project Portfolio</h2>
                <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">Click any project row to open planned vs. approved/pending actuals, remaining &amp; forecast effort</p>
              </div>
              ${isAdmin ? `<button id="btn-dash-new-proj" class="btn btn-primary" type="button">+ New Project</button>` : ""}
            </div>
            <div class="table-wrap">
              <table class="ax-table">
                <thead>
                  <tr>
                    <th>Project</th>
                    <th>Lead &amp; Status</th>
                    <th class="num-right">Est. Effort &amp; Budget</th>
                    <th class="num-right">Planned / Actual (TS)</th>
                    <th class="num-right">Rem / Forecast</th>
                    <th class="num-right">Progress</th>
                  </tr>
                </thead>
                <tbody>
                  ${filteredProjects.length === 0 ? `
                    <tr><td colspan="6" style="text-align:center;padding:34px;color:var(--ax-subtle);">No projects match the active filters.</td></tr>
                  ` : filteredProjects.map((p) => {
                    const lead = memberMap.get(p.lead_id);
                    const stCol = p.status === "At Risk" ? "color:var(--ax-orange-dark);" : "color:var(--ax-green);";
                    const estEffort = Number(p.estimated_effort_hours || p.budget_hours || 0);
                    const planned = Number(p.planned_hours || 0);
                    const apprAct = Number(p.approved_actual_hours || 0);
                    const pendAct = Number(p.pending_actual_hours || 0);
                    const remEffort = Number(p.remaining_effort_hours || 0);
                    const forecastEffort = Number(p.forecast_effort_hours || 0);
                    const effProg = p.effort_weighted_progress !== undefined ? p.effort_weighted_progress : p.progress;
                    const taskRate = p.task_completion_rate !== undefined ? p.task_completion_rate : 0;
                    const miles = Number(p.milestone_count || 0);
                    return `
                      <tr data-open-proj-drawer="${esc(p.id)}" style="cursor:pointer;">
                        <td>
                          <div style="font-weight:600;color:var(--ax-charcoal);">${esc(p.name)}</div>
                          <div style="font-size:11.5px;color:var(--ax-subtle);margin-top:2px;">
                            <span class="mono">${esc(p.code)}</span> &middot; ${esc(p.client)} &middot; ${miles} milestone${miles === 1 ? "" : "s"}
                          </div>
                        </td>
                        <td style="white-space:nowrap;">
                          <div style="font-size:12px;color:var(--ax-charcoal);font-weight:500;">${esc(lead ? lead.name : "Lead")}</div>
                          <div style="font-size:11.5px;font-weight:600;margin-top:2px;${stCol}">${esc(p.status)}</div>
                        </td>
                        <td class="num-right mono" style="font-size:12px;white-space:nowrap;">
                          <div style="color:var(--ax-charcoal);font-weight:600;">${estEffort}h effort</div>
                          <div style="font-size:11px;color:var(--ax-subtle);margin-top:2px;">${esc(formatMoney(p.financial_budget, p.currency_code))}</div>
                        </td>
                        <td class="num-right mono" style="font-size:11.5px;white-space:nowrap;">
                          <div style="color:var(--ax-maroon);font-weight:600;">Plan ${planned.toFixed(1)}h</div>
                          <div style="color:var(--ax-orange-dark);margin-top:2px;">${apprAct.toFixed(1)}h appr${pendAct > 0 ? " + " + pendAct.toFixed(1) + "h pend" : ""}</div>
                        </td>
                        <td class="num-right mono" style="font-size:11.5px;white-space:nowrap;">
                          <div style="color:var(--ax-charcoal);font-weight:600;">Rem ${remEffort.toFixed(1)}h</div>
                          <div style="color:var(--ax-subtle);margin-top:2px;">EAC ${forecastEffort.toFixed(1)}h</div>
                        </td>
                        <td class="num-right" style="white-space:nowrap;">
                          <div style="display:inline-flex;align-items:center;gap:8px;width:112px;">
                            <div class="prog-track"><div class="prog-fill" style="width:${effProg}%;background:${esc(p.color)};"></div></div>
                            <span class="mono" style="font-size:12px;width:34px;text-align:right;font-weight:600;">${effProg}%</span>
                          </div>
                          <div class="mono" style="font-size:10.5px;color:var(--ax-subtle);margin-top:3px;">${p.completed_count}/${p.task_count} tasks (${taskRate}%)</div>
                        </td>
                      </tr>
                    `;
                  }).join("")}
                </tbody>
              </table>
            </div>
          </div>

          <div class="panel panel-pad col-4" style="display:flex;flex-direction:column;">
            <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:14px;">
              <h2 style="font-size:15.5px;font-weight:700;">Team Activity</h2>
              <button type="button" data-nav="team" style="background:none;border:none;color:var(--ax-maroon);font-size:12px;font-weight:600;cursor:pointer;">Team Hub</button>
            </div>
            <div style="flex:1;">
              ${ws.activity.filter((a) => !a.project_id || ctx.projectIdSet.has(a.project_id)).slice(0, 6).map((a) => {
                const actor = memberMap.get(a.actor_id);
                const proj = a.project_id ? projectMap.get(a.project_id) : null;
                return `
                  <div style="padding:10px 0;border-bottom:1px solid var(--ax-divider);">
                    <div style="font-size:13px;line-height:1.4;">
                      <strong>${esc(actor ? actor.name : "Member")}</strong>
                      <span style="color:var(--ax-muted);"> ${esc(a.action)} </span>
                      <strong>${esc(a.target_title)}</strong>
                    </div>
                    <div class="mono" style="font-size:11px;color:var(--ax-faint);margin-top:4px;">
                      ${proj ? esc(proj.code) + " &middot; " : ""}${esc(a.created_at.replace("T", " ").slice(5, 16))} UTC
                    </div>
                  </div>
                `;
              }).join("")}
            </div>
          </div>
        </div>
      </div>
    `;
  }

  function renderKpiDrawer(ws) {
    if (!state.kpiDrawer) return "";
    const ctx = getDashboardContext(ws);
    const { memberMap, projectMap } = ctx;
    const type = state.kpiDrawer;

    let title = "";
    let summaryLine = "";
    let bodyHtml = "";

    if (type === "projects") {
      title = "Projects Reconciliation (" + ctx.filteredProjects.length + ")";
      summaryLine = "Exact projects matching active Dashboard filters";
      bodyHtml = `
        <div class="table-wrap" style="border:1px solid var(--ax-border);border-radius:10px;">
          <table class="ax-table">
            <thead>
              <tr><th>Project</th><th>Status</th><th class="num-right">Est. Effort (h)</th><th class="num-right">Financial Budget</th><th class="num-right"></th></tr>
            </thead>
            <tbody>
              ${ctx.filteredProjects.length === 0 ? `<tr><td colspan="5" style="text-align:center;padding:24px;color:var(--ax-subtle);">No matching projects.</td></tr>` : ctx.filteredProjects.map((p) => {
                const lead = memberMap.get(p.lead_id);
                return `
                  <tr>
                    <td>
                      <div style="font-weight:600;">${esc(p.name)}</div>
                      <div style="font-size:11.5px;color:var(--ax-subtle);">${esc(p.code)} &middot; Lead: ${esc(lead ? lead.name : "Lead")}</div>
                    </td>
                    <td style="font-size:12px;font-weight:600;color:${p.status === "At Risk" ? "var(--ax-orange-dark)" : "var(--ax-green)"};">${esc(p.status)}</td>
                    <td class="num-right mono" style="font-weight:600;">${Number(p.estimated_effort_hours || p.budget_hours || 0)}h</td>
                    <td class="num-right mono" style="font-size:12px;color:var(--ax-muted);">${esc(formatMoney(p.financial_budget, p.currency_code))}</td>
                    <td class="num-right"><button type="button" class="btn btn-ghost" style="padding:4px 10px;font-size:11.5px;" data-open-proj-drawer="${esc(p.id)}">Details &rarr;</button></td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>
        </div>
      `;
    } else if (type === "completion") {
      title = "Work Completion Reconciliation";
      summaryLine = "Count-based completion vs. effort-weighted progress (Cancelled tasks excluded)";
      bodyHtml = `
        <div class="formula-box">
          <div style="font-weight:700;color:var(--ax-charcoal);margin-bottom:6px;">Active Calculation Formulas (Reconciled to KPI Card)</div>
          <div>
            <strong style="color:var(--ax-maroon);">1. Tasks completed:</strong>
            <span class="mono">${ctx.completedCount} completed / ${ctx.eligibleCount} eligible tasks &times; 100 = <strong>${ctx.taskCompletionRate}%</strong></span>
          </div>
          <div style="margin-top:4px;">
            <strong style="color:var(--ax-charcoal);">2. Effort-weighted progress:</strong>
            <span class="mono">${ctx.effortWeightedNumerator.toFixed(1)}h earned / ${ctx.effortWeightedDenominator.toFixed(1)}h valid estimated effort &times; 100 = <strong>${ctx.effortWeightedProgress}%</strong></span>
          </div>
          <div style="margin-top:4px;font-size:11.5px;color:var(--ax-subtle);">
            Formula: &Sigma;(task progress &times; estimated hours) &divide; &Sigma;(estimated hours) for non-cancelled tasks with estimated hours &gt; 0. Cancelled tasks excluded: <span class="mono">${ctx.cancelledTasks.length}</span>.
          </div>
        </div>

        <div class="table-wrap" style="border:1px solid var(--ax-border);border-radius:10px;">
          <table class="ax-table">
            <thead>
              <tr><th>Eligible Task</th><th>Stage</th><th class="num-right">Est. (h)</th><th class="num-right">Progress</th><th class="num-right">Earned (h)</th></tr>
            </thead>
            <tbody>
              ${ctx.eligibleTasks.length === 0 ? `<tr><td colspan="5" style="text-align:center;padding:24px;color:var(--ax-subtle);">No eligible tasks in active filter context.</td></tr>` : ctx.eligibleTasks.map((t) => {
                const p = projectMap.get(t.project_id);
                const est = Number(t.estimated_hours || 0);
                const earned = Math.round(((Number(t.progress || 0) / 100) * est) * 10) / 10;
                return `
                  <tr data-open-task="${esc(t.id)}" style="cursor:pointer;">
                    <td>
                      <div style="font-weight:600;">${t.is_milestone ? `<span style="color:var(--ax-orange);margin-right:4px;">&#9670;</span>` : ""}${esc(t.title)}</div>
                      <div style="font-size:11px;color:var(--ax-subtle);">${esc(p ? p.code : "")} &middot; Due ${esc(t.due_date)}</div>
                    </td>
                    <td style="font-size:12px;color:${t.status === "completed" ? "var(--ax-green)" : "var(--ax-muted)"};font-weight:${t.status === "completed" ? "600" : "400"};">${esc(t.status.replace("_", " "))}</td>
                    <td class="num-right mono">${est}h</td>
                    <td class="num-right mono">${t.progress}%</td>
                    <td class="num-right mono" style="font-weight:600;">${earned.toFixed(1)}h</td>
                  </tr>
                `;
              }).join("")}
            </tbody>
            <tfoot>
              <tr style="background:var(--ax-canvas);font-weight:700;">
                <td colspan="2">Total Reconciled (${ctx.completedCount}/${ctx.eligibleCount} completed)</td>
                <td class="num-right mono">${ctx.effortWeightedDenominator.toFixed(1)}h</td>
                <td class="num-right mono">${ctx.effortWeightedProgress}%</td>
                <td class="num-right mono">${ctx.effortWeightedNumerator.toFixed(1)}h</td>
              </tr>
            </tfoot>
          </table>
        </div>

        ${ctx.cancelledTasks.length > 0 ? `
          <div style="font-size:12px;color:var(--ax-subtle);">
            <strong>Excluded Cancelled Tasks (${ctx.cancelledTasks.length}):</strong>
            ${ctx.cancelledTasks.map((t) => esc(t.title)).join(", ")}
          </aside>
        ` : ""}
      `;
    } else if (type === "inflight") {
      title = "Active In Flight (" + ctx.inFlightTasks.length + " tasks)";
      summaryLine = ctx.inProgressTasks.length + " In Progress · " + ctx.inReviewTasks.length + " In Review";
      bodyHtml = `
        <div class="table-wrap" style="border:1px solid var(--ax-border);border-radius:10px;">
          <table class="ax-table">
            <thead>
              <tr><th>Task</th><th>Stage</th><th>Assignee</th><th class="num-right">Due</th><th class="num-right">Progress</th></tr>
            </thead>
            <tbody>
              ${ctx.inFlightTasks.length === 0 ? `<tr><td colspan="5" style="text-align:center;padding:24px;color:var(--ax-subtle);">No tasks currently in flight.</td></tr>` : ctx.inFlightTasks.map((t) => {
                const p = projectMap.get(t.project_id);
                const m = memberMap.get(t.assignee_id);
                return `
                  <tr data-open-task="${esc(t.id)}" style="cursor:pointer;">
                    <td>
                      <div style="font-weight:600;">${esc(t.title)}</div>
                      <div style="font-size:11px;color:var(--ax-subtle);">${esc(p ? p.code : "")} &middot; ${esc(t.priority)}</div>
                    </td>
                    <td style="font-size:12px;font-weight:600;color:${t.status === "in_review" ? "var(--ax-maroon)" : "var(--ax-orange-dark)"};">${esc(t.status.replace("_", " "))}</td>
                    <td style="font-size:12px;">${esc(m ? m.name : "--")}</td>
                    <td class="num-right mono" style="font-size:11.5px;">${esc(t.due_date.slice(5))}</td>
                    <td class="num-right mono" style="font-weight:600;">${t.progress}%</td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>
        </div>
      `;
    } else if (type === "hours") {
      const taskMap = new Map(ws.tasks.map((t) => [t.id, t]));
      title = "Logged Timesheet Hours (" + ctx.totalLoggedHours.toFixed(1) + "h)";
      summaryLine = ctx.approvedHours.toFixed(1) + "h approved · " + ctx.pendingHours.toFixed(1) + "h pending · " + ctx.billableRatio + "% billable";
      bodyHtml = `
        <div class="formula-box">
          <strong>Timesheet Single-Source Reconciliation:</strong> All hours below are summed directly from <span class="mono">timesheets</span> (${ctx.filteredTimesheets.length} entries). Task-linked and general project entries are listed once with zero duplication.
        </div>
        <div class="table-wrap" style="border:1px solid var(--ax-border);border-radius:10px;">
          <table class="ax-table">
            <thead>
              <tr><th>Date</th><th>Member &amp; Scope</th><th>Status</th><th class="num-right">Hours</th></tr>
            </thead>
            <tbody>
              ${ctx.filteredTimesheets.length === 0 ? `<tr><td colspan="4" style="text-align:center;padding:24px;color:var(--ax-subtle);">No timesheet entries match active filters.</td></tr>` : ctx.filteredTimesheets.map((ts) => {
                const m = memberMap.get(ts.member_id);
                const p = projectMap.get(ts.project_id);
                const tk = ts.task_id ? taskMap.get(ts.task_id) : null;
                return `
                  <tr>
                    <td class="mono" style="font-size:11.5px;white-space:nowrap;">${esc(ts.work_date)}</td>
                    <td>
                      <div style="font-size:12.5px;font-weight:600;">${esc(m ? m.name : ts.member_id)} &middot; <span class="mono">${esc(p ? p.code : "")}</span></div>
                      <div style="font-size:11.5px;color:var(--ax-subtle);">${tk ? esc(tk.title) : "General Project"} &middot; ${esc(ts.notes || "")}</div>
                    </td>
                    <td style="font-size:11.5px;font-weight:600;color:${ts.status === "approved" ? "var(--ax-green)" : "var(--ax-orange-dark)"};">${esc(ts.status)}</td>
                    <td class="num-right mono" style="font-weight:700;">${Number(ts.hours).toFixed(1)}h</td>
                  </tr>
                `;
              }).join("")}
            </tbody>
            <tfoot>
              <tr style="background:var(--ax-canvas);font-weight:700;">
                <td colspan="3">Reconciled Total (${ctx.filteredTimesheets.length} entries)</td>
                <td class="num-right mono">${ctx.totalLoggedHours.toFixed(1)}h</td>
              </tr>
            </tfoot>
          </table>
        </div>
      `;
    }

    return `
      <div class="drawer-backdrop" id="kpi-drawer-bg">
        <div class="drawer-panel wide">
          <div class="panel-head">
            <div>
              <h2 style="font-size:16px;font-weight:700;">${esc(title)}</h2>
              <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">${esc(summaryLine)}</p>
            </div>
            <button type="button" class="btn-icon" id="btn-close-kpi-drawer" style="font-size:20px;">&times;</button>
          </div>
          <div style="padding:10px 24px;border-bottom:1px solid var(--ax-divider);background:var(--ax-canvas);font-size:11.5px;color:var(--ax-muted);display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <span><strong>Active Filter Context:</strong> ${esc(ctx.scopeSummary)}</span>
            ${ctx.hasActiveFilters ? `<button type="button" class="btn btn-ghost" style="padding:3px 9px;font-size:11px;" id="btn-drawer-clear-filters">Clear Filters</button>` : ""}
          </div>
          <div class="drawer-body">${bodyHtml}</div>
          <div class="drawer-foot">
            <span style="font-size:11.5px;color:var(--ax-subtle);">Totals reconcile 1:1 with the Dashboard KPI card</span>
            <button type="button" class="btn btn-ghost" id="btn-done-kpi-drawer">Close</button>
          </div>
        </div>
      </div>
    `;
  }

  function renderProjectDrawer(ws) {
    if (!state.projectDrawerId) return "";
    const p = ws.projects.find((x) => x.id === state.projectDrawerId);
    if (!p) return "";
    const isAdmin = ws.currentUser.role_type === "admin";
    const canUploadProjectFiles = window.AxitexEnterprise
      ? window.AxitexEnterprise.can(ws, "attachment.upload", p.id)
      : isAdmin;
    const canManageProjectFiles = window.AxitexEnterprise
      ? window.AxitexEnterprise.can(ws, "task.delete", p.id)
      : isAdmin;
    const projectFiles = state.projectFiles && state.projectFiles.projectId === p.id
      ? state.projectFiles
      : null;
    const projectEod = state.projectEod && state.projectEod.projectId === p.id
      ? state.projectEod
      : null;
    const eodDate = projectEod ? projectEod.date : getTodayStr();
    const eodEntries = projectEod && projectEod.entries ? projectEod.entries : [];
    const eodCurrentEntry = projectEod ? projectEod.current_user_entry : null;
    const eodAuthors = Array.from(new Map(eodEntries.map((entry) => [entry.author_id, entry.author_name])).entries());
    const eodFilterPeople = projectEod && projectEod.can_manage
      ? projectEod.members.map((member) => [member.id, member.name])
      : eodAuthors;
    const eodSearch = state.projectEodSearch.trim().toLowerCase();
    const visibleEodEntries = eodEntries.filter((entry) => {
      if (state.projectEodMemberFilter !== "all" && entry.author_id !== state.projectEodMemberFilter) return false;
      if (!eodSearch) return true;
      const content = [entry.author_name, entry.done_today, entry.blockers, entry.plan_tomorrow]
        .concat((entry.linked_tasks || []).map((task) => task.title)).join(" ").toLowerCase();
      return content.includes(eodSearch);
    });
    const memberMap = new Map(ws.team.map((m) => [m.id, m]));
    const eodChatMessages = (ws.discussions || []).filter((entry) => {
      return entry.project_id === p.id && entry.eod_date === eodDate;
    });
    const taskMap = new Map(ws.tasks.map((t) => [t.id, t]));
    const lead = memberMap.get(p.lead_id);
    const pTasks = ws.tasks.filter((t) => t.project_id === p.id).sort((a, b) => a.start_date.localeCompare(b.start_date));
    const pMilestones = pTasks.filter((t) => t.is_milestone && t.status !== "cancelled");
    const pDeliverables = pTasks.filter((t) => !t.is_milestone);
    const pTimesheets = ws.timesheets.filter((ts) => ts.project_id === p.id);

    const estEffort = Number(p.estimated_effort_hours || p.budget_hours || 0);
    const taskEst = Number(p.task_estimated_hours || 0);
    const planned = Number(p.planned_hours || 0);
    const apprAct = Number(p.approved_actual_hours || 0);
    const pendAct = Number(p.pending_actual_hours || 0);
    const totalAct = Number(p.logged_hours || 0);
    const taskLinkedAct = Number(p.task_linked_actual_hours || 0);
    const generalAct = Number(p.general_actual_hours || 0);
    const remEffort = Number(p.remaining_effort_hours || 0);
    const forecastEffort = Number(p.forecast_effort_hours || 0);
    const effProg = p.effort_weighted_progress !== undefined ? p.effort_weighted_progress : p.progress;
    const taskRate = p.task_completion_rate !== undefined ? p.task_completion_rate : 0;

    return `
      <div class="drawer-backdrop" id="proj-drawer-bg">
        <div class="drawer-panel wide">
          <div class="panel-head">
            <div style="min-width:0;">
              <div style="display:flex;align-items:center;gap:8px;">
                <span style="width:10px;height:10px;border-radius:2px;background:${esc(p.color)};flex-shrink:0;"></span>
                <span class="mono" style="font-size:12px;color:var(--ax-subtle);">${esc(p.code)}</span>
                <span style="font-size:12px;font-weight:600;color:${p.status === "At Risk" ? "var(--ax-orange-dark)" : "var(--ax-green)"};">&middot; ${esc(p.status)}</span>
              </div>
              <h2 style="font-size:17px;font-weight:700;margin-top:3px;">${esc(p.name)}</h2>
              <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">
                ${esc(p.client)} &middot; Lead: ${esc(lead ? lead.name : "Lead")} &middot; <span class="mono">${esc(p.start_date)} &rarr; ${esc(p.end_date)}</span>
              </p>
            </div>
            <button type="button" class="btn-icon" id="btn-close-proj-drawer" style="font-size:20px;">&times;</button>
          </div>

          <div class="modal-tabs">
            <button type="button" class="modal-tab ${state.projectDrawerTab === "overview" ? "active" : ""}" data-proj-tab="overview">Overview</button>
            <button type="button" class="modal-tab ${state.projectDrawerTab === "eod" ? "active" : ""}" data-proj-tab="eod">EOD${projectEod && projectEod.entries ? ` (${projectEod.entries.length})` : ""}</button>
            <button type="button" class="modal-tab ${state.projectDrawerTab === "files" ? "active" : ""}" data-proj-tab="files">Files${projectFiles && projectFiles.files ? ` (${projectFiles.files.length})` : ""}</button>
          </div>

          <div class="drawer-body">
            ${state.projectDrawerTab === "eod" ? `
              <div style="display:flex;flex-direction:column;gap:14px;">
                <div style="display:flex;align-items:flex-end;justify-content:space-between;gap:10px;flex-wrap:wrap;">
                  <div>
                    <div style="font-size:13px;font-weight:700;">Project end-of-day updates</div>
                    <div style="font-size:11.5px;color:var(--ax-subtle);margin-top:3px;">Choose any date up to today to view or edit that day's update.</div>
                  </div>
                  <div style="display:flex;gap:8px;align-items:flex-end;flex-wrap:wrap;">
                    <label style="font-size:11px;color:var(--ax-subtle);">Date
                      <input id="eod-date" class="input mono" type="date" value="${esc(eodDate)}" max="${esc(getTodayStr())}" style="display:block;padding:5px 8px;font-size:11.5px;margin-top:3px;" />
                    </label>
                    <button type="button" class="btn btn-ghost" id="btn-eod-export" style="padding:6px 10px;font-size:11.5px;" ${projectEod && !projectEod.loading ? "" : "disabled"}>Export CSV</button>
                  </div>
                </div>
                ${projectEod && !projectEod.loading && !projectEod.error && projectEod.can_submit ? `
                  <form id="project-eod-chat-form" class="eod-composer" data-project-id="${esc(p.id)}">
                    <textarea id="project-eod-chat-message" rows="3" maxlength="4000" placeholder="Done today / Blockers / Plan for tomorrow" aria-label="EOD chat message"></textarea>
                    <div class="eod-composer-foot">
                      <div id="project-eod-chat-error" class="eod-composer-error" role="alert" hidden></div>
                      <button id="project-eod-chat-submit" type="submit" class="btn btn-primary" disabled>Post EOD</button>
                    </div>
                  </form>
                  <div style="display:flex;flex-direction:column;gap:8px;">
                    ${eodChatMessages.length ? eodChatMessages.map((entry) => {
                      const author = memberMap.get(entry.author_id);
                      return `<article style="padding:9px 11px;background:#fff;border:1px solid var(--ax-border);border-radius:8px;"><div style="font-size:11px;font-weight:700;">${esc(author ? author.name : "Team member")} <span style="font-weight:400;color:var(--ax-subtle);">${esc(entry.created_at.replace("T", " ").slice(0, 16))}</span></div><div style="font-size:12.5px;white-space:pre-wrap;margin-top:4px;">${esc(entry.message)}</div></article>`;
                    }).join("") : `<div style="font-size:11.5px;color:var(--ax-subtle);">No EOD chat messages for this date yet.</div>`}
                  </div>
                ` : ""}
                ${!projectEod || projectEod.loading ? `<div style="font-size:12.5px;color:var(--ax-subtle);padding:16px;text-align:center;">Loading EOD updates...</div>` : projectEod.error ? `
                  <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px;border:1px solid var(--ax-border);border-radius:8px;color:var(--ax-red);font-size:12px;">
                    <span>${esc(projectEod.error)}</span>
                    <button type="button" class="btn btn-ghost" data-reload-project-eod="${esc(p.id)}">Retry</button>
                  </div>
                ` : `
                  ${projectEod.can_submit ? `
                    <form id="eod-update-form" style="padding:14px;border:1px solid var(--ax-border);border-radius:10px;background:var(--ax-canvas);display:flex;flex-direction:column;gap:10px;">
                      <div style="font-size:12.5px;font-weight:700;">${eodCurrentEntry ? "Update your EOD" : "Write your EOD"} &middot; ${esc(eodDate)}</div>
                      <label style="font-size:11.5px;font-weight:600;">Done today<textarea id="eod-done" class="textarea" rows="2" required maxlength="4000" placeholder="What did you complete that day?">${esc(eodCurrentEntry ? eodCurrentEntry.done_today : "")}</textarea></label>
                      <label style="font-size:11.5px;font-weight:600;">Blockers<textarea id="eod-blockers" class="textarea" rows="2" maxlength="4000" placeholder="Any blockers?">${esc(eodCurrentEntry ? eodCurrentEntry.blockers : "")}</textarea></label>
                      <label style="font-size:11.5px;font-weight:600;">Plan for tomorrow<textarea id="eod-plan" class="textarea" rows="2" required maxlength="4000" placeholder="What was planned for the next day?">${esc(eodCurrentEntry ? eodCurrentEntry.plan_tomorrow : "")}</textarea></label>
                      <label style="font-size:11.5px;font-weight:600;">Link tasks
                        <select id="eod-tasks" class="select" multiple size="4" style="display:block;width:100%;margin-top:4px;">
                          ${pTasks.filter((task) => !task.archived_at).map((task) => `<option value="${esc(task.id)}" ${eodCurrentEntry && eodCurrentEntry.linked_task_ids.includes(task.id) ? "selected" : ""}>${esc(task.title)}</option>`).join("")}
                        </select>
                      </label>
                      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                        <span style="font-size:11px;color:var(--ax-subtle);">Timesheet hours for this date are calculated automatically.</span>
                        <button type="submit" class="btn btn-primary" style="padding:7px 14px;font-size:12px;">Save update</button>
                      </div>
                    </form>
                  ` : ""}
                  ${projectEod.can_manage ? `
                    <div style="padding:12px;border:1px solid var(--ax-border);border-radius:9px;background:var(--ax-canvas);">
                      <div style="font-size:12px;font-weight:700;margin-bottom:8px;">Submission status (${projectEod.members.filter((member) => member.submitted).length}/${projectEod.members.length})</div>
                      <div style="display:flex;gap:7px;flex-wrap:wrap;">
                        ${projectEod.members.length ? projectEod.members.map((member) => `
                          <span class="meta-pill" style="color:${member.submitted ? "var(--ax-green)" : "var(--ax-orange-dark)"};">${esc(member.name)} &middot; ${member.submitted ? "Submitted" : "Missing"}</span>
                        `).join("") : `<span style="font-size:11.5px;color:var(--ax-subtle);">No active project members.</span>`}
                      </div>
                    </div>
                  ` : ""}
                  <div style="display:grid;grid-template-columns:minmax(180px,1fr) minmax(180px,1fr) minmax(200px,2fr);gap:8px;">
                    <select id="eod-member-filter" class="select" style="padding:7px 9px;font-size:11.5px;">
                      <option value="all">All people</option>
                      ${eodFilterPeople.map(([memberId, name]) => `<option value="${esc(memberId)}" ${state.projectEodMemberFilter === memberId ? "selected" : ""}>${esc(name)}</option>`).join("")}
                    </select>
                    <input id="eod-search" class="input" type="search" placeholder="Search updates..." value="${esc(state.projectEodSearch)}" style="padding:7px 9px;font-size:11.5px;" />
                    <div style="font-size:11px;color:var(--ax-subtle);align-self:center;">${visibleEodEntries.length} update${visibleEodEntries.length === 1 ? "" : "s"} for ${esc(eodDate)}</div>
                  </div>
                  ${visibleEodEntries.length ? `
                    <div style="display:flex;flex-direction:column;gap:9px;">
                      ${visibleEodEntries.map((entry) => `
                        <article style="border:1px solid var(--ax-border);border-radius:10px;padding:13px;background:#fff;">
                          <div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start;">
                            <div style="font-size:12.5px;font-weight:700;">${esc(entry.author_name)}</div>
                            <div style="font-size:11px;color:var(--ax-subtle);white-space:nowrap;">${Number(entry.timesheet_hours || 0).toFixed(1)}h logged</div>
                          </div>
                          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px;">
                            <div><div style="font-size:10.5px;font-weight:700;color:var(--ax-subtle);text-transform:uppercase;">Done today</div><div style="font-size:12px;white-space:pre-wrap;margin-top:3px;">${esc(entry.done_today)}</div></div>
                            <div><div style="font-size:10.5px;font-weight:700;color:var(--ax-subtle);text-transform:uppercase;">Blockers</div><div style="font-size:12px;white-space:pre-wrap;margin-top:3px;">${esc(entry.blockers || "None")}</div></div>
                            <div><div style="font-size:10.5px;font-weight:700;color:var(--ax-subtle);text-transform:uppercase;">Plan for tomorrow</div><div style="font-size:12px;white-space:pre-wrap;margin-top:3px;">${esc(entry.plan_tomorrow)}</div></div>
                            <div><div style="font-size:10.5px;font-weight:700;color:var(--ax-subtle);text-transform:uppercase;">Linked tasks</div><div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:4px;">${entry.linked_tasks.length ? entry.linked_tasks.map((task) => `<span class="meta-pill">${esc(task.title)}</span>`).join("") : `<span style="font-size:11.5px;color:var(--ax-subtle);">None</span>`}</div></div>
                          </div>
                        </article>
                      `).join("")}
                    </div>
                  ` : `<div style="font-size:12.5px;color:var(--ax-subtle);padding:20px;text-align:center;border:1px dashed var(--ax-border);border-radius:10px;">No updates match this date and filter.</div>`}
                `}
              </div>
            ` : state.projectDrawerTab === "files" ? `
              <div style="display:flex;flex-direction:column;gap:14px;">
                <div style="font-size:12px;color:var(--ax-subtle);">Shared project documents are available to everyone with access to this project. Files are scanned before storage (10 MB maximum).</div>
                ${!projectFiles || projectFiles.loading ? `<div style="font-size:12.5px;color:var(--ax-subtle);padding:16px;text-align:center;">Loading project files...</div>` : projectFiles.error ? `
                  <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px;border:1px solid var(--ax-border);border-radius:8px;color:var(--ax-red);font-size:12px;">
                    <span>${esc(projectFiles.error)}</span>
                    <button type="button" class="btn btn-ghost" data-reload-project-files="${esc(p.id)}">Retry</button>
                  </div>
                ` : projectFiles.files.length === 0 ? `<div style="font-size:12.5px;color:var(--ax-subtle);padding:22px;text-align:center;border:1px dashed var(--ax-border);border-radius:10px;">No shared files yet. Upload a document to start the project library.</div>` : `
                  <div style="display:flex;flex-direction:column;gap:8px;">
                    ${projectFiles.files.map((file) => {
                      const uploader = ws.team.find((member) => member.id === file.uploader_id);
                      const size = Number(file.size_bytes || 0);
                      const sizeLabel = size < 1024 ? `${size} B` : size < 1024 * 1024 ? `${(size / 1024).toFixed(1)} KB` : `${(size / (1024 * 1024)).toFixed(2)} MB`;
                      return `
                        <div style="display:flex;align-items:center;gap:12px;padding:12px;border:1px solid var(--ax-border);border-radius:9px;background:#fff;">
                          <div style="min-width:0;flex:1;">
                            <div class="truncate" style="font-size:13px;font-weight:600;">${esc(file.original_name)}</div>
                            <div style="font-size:11px;color:var(--ax-subtle);">${sizeLabel} &middot; ${esc(file.mime_type)} &middot; Added by ${esc(uploader ? uploader.name : "Team member")} on ${esc((file.created_at || "").slice(0, 10))}</div>
                          </div>
                          <button type="button" class="btn btn-ghost proj-file-download" data-file-id="${esc(file.id)}" data-file-name="${esc(file.original_name)}" style="padding:5px 10px;font-size:11.5px;">Download</button>
                          ${(file.uploader_id === ws.currentUser.id || canManageProjectFiles) ? `<button type="button" class="btn-icon proj-file-delete" data-file-id="${esc(file.id)}" title="Delete file" style="color:var(--ax-red);">&times;</button>` : ""}
                        </div>
                      `;
                    }).join("")}
                  </div>
                `}
                ${canUploadProjectFiles ? `
                  <form id="proj-file-form" style="padding:12px;border:1px dashed var(--ax-border);border-radius:10px;background:var(--ax-canvas);display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
                    <input id="proj-file-input" type="file" required style="font-size:12px;" />
                    <button type="submit" class="btn btn-primary" style="padding:7px 14px;font-size:12px;">Upload &amp; Scan</button>
                  </form>
                ` : ""}
              </div>
            ` : `
            ${p.description ? `<p style="font-size:13px;color:var(--ax-muted);line-height:1.5;">${esc(p.description)}</p>` : ""}

            <!-- DASH-04: Effort Hours vs Monetary Financial Budget (Strictly Separated) -->
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;">
              <div class="reconcile-card" style="background:#FFFFFF;">
                <span style="font-size:11.5px;color:var(--ax-subtle);font-weight:500;">Estimated Project Effort (Hours)</span>
                <span class="mono" style="font-size:22px;font-weight:700;color:var(--ax-charcoal);">${estEffort}h</span>
                <span style="font-size:11px;color:var(--ax-subtle);">Task estimates total <span class="mono">${taskEst.toFixed(1)}h</span> &middot; Unit: Hours</span>
              </div>
              <div class="reconcile-card" style="background:#FFFFFF;">
                <span style="font-size:11.5px;color:var(--ax-subtle);font-weight:500;">Financial Budget (${esc(p.currency_code || "USD")})</span>
                <span class="mono" style="font-size:22px;font-weight:700;color:var(--ax-maroon);">${esc(formatMoney(p.financial_budget, p.currency_code))}</span>
                <span style="font-size:11px;color:var(--ax-subtle);">Monetary ceiling &middot; Separate from effort hours</span>
              </div>
            </div>

            <!-- DASH-09: Reconciled Planned, Approved Actual, Pending, Remaining & Forecast Effort -->
            <div>
              <div style="font-size:12.5px;font-weight:700;margin-bottom:8px;">Effort Reconciliation (Capacity Planning &amp; Timesheets)</div>
              <div class="reconcile-grid">
                <div class="reconcile-card">
                  <span style="font-size:11px;color:var(--ax-subtle);">Planned Hours (Capacity)</span>
                  <span class="mono" style="font-size:17px;font-weight:700;color:var(--ax-maroon);">${planned.toFixed(1)}h</span>
                  <span style="font-size:10.5px;color:var(--ax-subtle);">From Capacity Planning</span>
                </div>
                <div class="reconcile-card">
                  <span style="font-size:11px;color:var(--ax-subtle);">Approved Actual (TS)</span>
                  <span class="mono" style="font-size:17px;font-weight:700;color:var(--ax-green);">${apprAct.toFixed(1)}h</span>
                  <span style="font-size:10.5px;color:var(--ax-subtle);">Approved timesheets</span>
                </div>
                <div class="reconcile-card">
                  <span style="font-size:11px;color:var(--ax-subtle);">Pending Actual (TS)</span>
                  <span class="mono" style="font-size:17px;font-weight:700;color:var(--ax-orange-dark);">${pendAct.toFixed(1)}h</span>
                  <span style="font-size:10.5px;color:var(--ax-subtle);">Submitted / draft</span>
                </div>
                <div class="reconcile-card">
                  <span style="font-size:11px;color:var(--ax-subtle);">Remaining Effort</span>
                  <span class="mono" style="font-size:17px;font-weight:700;color:var(--ax-charcoal);">${remEffort.toFixed(1)}h</span>
                  <span style="font-size:10.5px;color:var(--ax-subtle);">Open work remaining</span>
                </div>
                <div class="reconcile-card">
                  <span style="font-size:11px;color:var(--ax-subtle);">Forecast Effort (EAC)</span>
                  <span class="mono" style="font-size:17px;font-weight:700;color:${forecastEffort > estEffort ? "var(--ax-red)" : "var(--ax-charcoal)"};">${forecastEffort.toFixed(1)}h</span>
                  <span style="font-size:10.5px;color:var(--ax-subtle);">Actual + Remaining</span>
                </div>
                <div class="reconcile-card">
                  <span style="font-size:11px;color:var(--ax-subtle);">Completion</span>
                  <span class="mono" style="font-size:17px;font-weight:700;color:var(--ax-maroon);">${effProg}%</span>
                  <span style="font-size:10.5px;color:var(--ax-subtle);">${p.completed_count}/${p.task_count} tasks (${taskRate}%)</span>
                </div>
              </div>
              <div class="formula-box" style="margin-top:10px;font-size:11.5px;">
                <strong>Timesheet Reconciliation Policy:</strong>
                <span class="mono">${taskLinkedAct.toFixed(1)}h</span> task-linked +
                <span class="mono">${generalAct.toFixed(1)}h</span> general project =
                <strong class="mono">${totalAct.toFixed(1)}h</strong> total logged
                (<span class="mono">${apprAct.toFixed(1)}h</span> approved + <span class="mono">${pendAct.toFixed(1)}h</span> pending).
                Task and general entries are never double-counted.
              </div>
            </div>

            <!-- DASH-05: Milestones & Deliverables Linked to Project & Gantt -->
            <div>
              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;">
                <div style="font-size:12.5px;font-weight:700;">Milestones (${pMilestones.length}) &amp; Deliverables (${pDeliverables.length})</div>
                ${isAdmin ? `<button type="button" class="btn btn-soft" style="padding:5px 11px;font-size:11.5px;" data-proj-setup-miles="${esc(p.id)}">+ Add Milestones / Deliverables</button>` : ""}
              </div>
              <div class="table-wrap" style="border:1px solid var(--ax-border);border-radius:10px;">
                <table class="ax-table">
                  <thead>
                    <tr><th>Item</th><th>Type / Stage</th><th class="num-right">Target / Due</th><th class="num-right">Est. (h)</th><th class="num-right">Progress</th></tr>
                  </thead>
                  <tbody>
                    ${pTasks.length === 0 ? `<tr><td colspan="5" style="text-align:center;padding:20px;color:var(--ax-subtle);">No milestones or deliverables linked yet.</td></tr>` : pTasks.map((t) => `
                      <tr data-open-task="${esc(t.id)}" style="cursor:pointer;">
                        <td style="font-weight:600;${t.status === "cancelled" ? "text-decoration:line-through;color:var(--ax-faint);" : ""}">
                          ${t.is_milestone ? `<span style="color:var(--ax-orange);margin-right:4px;">&#9670;</span>` : ""}${esc(t.title)}
                        </td>
                        <td style="font-size:11.5px;color:var(--ax-subtle);">${t.is_milestone ? "Milestone (0h)" : "Deliverable"} &middot; ${esc(t.status.replace("_", " "))}</td>
                        <td class="num-right mono" style="font-size:11.5px;">${esc(t.due_date)}</td>
                        <td class="num-right mono" style="font-size:11.5px;">${t.is_milestone ? "0h" : t.estimated_hours + "h"}</td>
                        <td class="num-right mono" style="font-size:11.5px;font-weight:600;">${t.progress}%</td>
                      </tr>
                    `).join("")}
                  </tbody>
                </table>
              </div>
            </div>

            <!-- Reconciled Timesheet Entries -->
            <div>
              <div style="font-size:12.5px;font-weight:700;margin-bottom:8px;">Timesheet Entries (${pTimesheets.length} &middot; ${totalAct.toFixed(1)}h)</div>
              <div class="table-wrap" style="border:1px solid var(--ax-border);border-radius:10px;">
                <table class="ax-table">
                  <thead>
                    <tr><th>Date</th><th>Member &amp; Entry</th><th>Status</th><th class="num-right">Hours</th></tr>
                  </thead>
                  <tbody>
                    ${pTimesheets.length === 0 ? `<tr><td colspan="4" style="text-align:center;padding:18px;color:var(--ax-subtle);">No timesheet entries logged for this project yet.</td></tr>` : pTimesheets.map((ts) => {
                      const m = memberMap.get(ts.member_id);
                      const tk = ts.task_id ? taskMap.get(ts.task_id) : null;
                      return `
                        <tr>
                          <td class="mono" style="font-size:11.5px;white-space:nowrap;">${esc(ts.work_date)}</td>
                          <td>
                            <div style="font-size:12px;font-weight:600;">${esc(m ? m.name : ts.member_id)}</div>
                            <div style="font-size:11px;color:var(--ax-subtle);">${tk ? esc(tk.title) : "General Project"} &middot; ${esc(ts.notes || "")}</div>
                          </td>
                          <td style="font-size:11.5px;font-weight:600;color:${ts.status === "approved" ? "var(--ax-green)" : "var(--ax-orange-dark)"};">${esc(ts.status)}</td>
                          <td class="num-right mono" style="font-weight:600;">${Number(ts.hours).toFixed(1)}h</td>
                        </tr>
                      `;
                    }).join("")}
                  </tbody>
                </table>
              </div>
            </div>
            `}
          </div>

          <div class="drawer-foot">
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn btn-primary" data-drawer-jump="gantt" data-proj-id="${esc(p.id)}">Open in Gantt</button>
              <button type="button" class="btn btn-ghost" data-drawer-jump="board" data-proj-id="${esc(p.id)}">Kanban Board</button>
              <button type="button" class="btn btn-ghost" data-drawer-jump="timesheets" data-proj-id="${esc(p.id)}">Timesheets</button>
            </div>
            <button type="button" class="btn btn-ghost" id="btn-done-proj-drawer">Close</button>
          </div>
        </div>
      </div>
    `;
  }

  async function loadProjectFiles(projectId) {
    state.projectFiles = { projectId, files: null, loading: true, error: null };
    render();
    try {
      const data = await apiFetch("/api/projects/" + encodeURIComponent(projectId) + "/files");
      if (state.projectDrawerId !== projectId) return;
      state.projectFiles = { projectId, files: data.files || [], loading: false, error: null };
    } catch (err) {
      if (state.projectDrawerId !== projectId) return;
      state.projectFiles = { projectId, files: [], loading: false, error: err.message };
    }
    render();
  }

  async function loadProjectEod(projectId, updateDate) {
    const dateToLoad = updateDate || getTodayStr();
    state.projectEod = { projectId, date: dateToLoad, entries: null, members: [], loading: true, error: null };
    render();
    try {
      const data = await apiFetch("/api/projects/" + encodeURIComponent(projectId) + "/eod?date=" + encodeURIComponent(dateToLoad));
      if (state.projectDrawerId !== projectId) return;
      state.projectEod = Object.assign({ loading: false, error: null }, data);
    } catch (err) {
      if (state.projectDrawerId !== projectId) return;
      state.projectEod = { projectId, date: dateToLoad, entries: [], members: [], loading: false, error: err.message };
    }
    render();
  }

  function getSortedAssignees(ws) {
    return (ws.team || []).slice().sort((a, b) => String(a.name || "").localeCompare(String(b.name || "")));
  }

  function filterTasksLocally(tasks) {
    const selectedSet = state.boardAssignees.length > 0 ? new Set(state.boardAssignees) : null;
    const q = state.boardSearch.trim().toLowerCase();
    return (tasks || []).filter((t) => {
      if (state.selectedProjectId !== "all" && t.project_id !== state.selectedProjectId) return false;
      if (state.boardPriority !== "all" && t.priority !== state.boardPriority) return false;
      if (selectedSet && !selectedSet.has(t.assignee_id)) return false;
      if (q) {
        const title = String(t.title || "").toLowerCase();
        const desc = String(t.description || "").toLowerCase();
        const tags = String(t.tags || "").toLowerCase();
        if (!title.includes(q) && !desc.includes(q) && !tags.includes(q)) return false;
      }
      return true;
    });
  }

  async function refreshBoardTasksFromDb() {
    if (!state.workspace) return;
    const seq = ++state.boardFilterSeq;
    const params = new URLSearchParams();
    if (state.selectedProjectId && state.selectedProjectId !== "all") {
      params.set("project_id", state.selectedProjectId);
    }
    if (state.boardPriority && state.boardPriority !== "all") {
      params.set("priority", state.boardPriority);
    }
    if (state.boardAssignees.length > 0) {
      params.set("assignee_ids", state.boardAssignees.join(","));
    }
    if (state.boardSearch.trim()) {
      params.set("q", state.boardSearch.trim());
    }
    state.boardTasksLoading = true;
    try {
      const qs = params.toString();
      const res = await apiFetch("/api/tasks" + (qs ? "?" + qs : ""));
      if (seq !== state.boardFilterSeq) return;
      state.boardServerTasks = Array.isArray(res.tasks) ? res.tasks : [];
    } catch (err) {
      if (seq !== state.boardFilterSeq) return;
      state.boardServerTasks = null;
      showToast(err.message);
    } finally {
      if (seq === state.boardFilterSeq) {
        state.boardTasksLoading = false;
        if (state.activeView === "board") render();
      }
    }
  }

  function renderKanbanView(ws) {
    const projectMap = new Map(ws.projects.map((p) => [p.id, p]));
    const memberMap = new Map(ws.team.map((m) => [m.id, m]));
    const canCreateTask = window.AxitexEnterprise ? window.AxitexEnterprise.can(ws, "task.create") : true;
    const sortedTeam = getSortedAssignees(ws);
    const validTeamIds = new Set(sortedTeam.map((m) => m.id));
    const appliedIds = state.boardAssignees.filter((id) => validTeamIds.has(id));
    const draftIds = state.boardAssigneeDraft.filter((id) => validTeamIds.has(id));
    const draftSet = new Set(draftIds);
    const allSelected = sortedTeam.length > 0 && draftSet.size === sortedTeam.length;
    const someSelected = draftSet.size > 0 && draftSet.size < sortedTeam.length;

    // Count tasks per assignee respecting project, priority, and search filters (ignoring assignee filter)
    const qLower = state.boardSearch.trim().toLowerCase();
    const baseTasksForCounts = ws.tasks.filter((t) => {
      if (state.selectedProjectId !== "all" && t.project_id !== state.selectedProjectId) return false;
      if (state.boardPriority !== "all" && t.priority !== state.boardPriority) return false;
      if (qLower) {
        const title = String(t.title || "").toLowerCase();
        const desc = String(t.description || "").toLowerCase();
        const tags = String(t.tags || "").toLowerCase();
        if (!title.includes(qLower) && !desc.includes(qLower) && !tags.includes(qLower)) return false;
      }
      return true;
    });
    const countByAssignee = new Map();
    baseTasksForCounts.forEach((t) => {
      countByAssignee.set(t.assignee_id, (countByAssignee.get(t.assignee_id) || 0) + 1);
    });

    const filtered = state.boardServerTasks !== null
      ? filterTasksLocally(state.boardServerTasks)
      : filterTasksLocally(ws.tasks);

    const appliedCount = appliedIds.length;
    const triggerLabelHtml = appliedCount === 0
      ? `<span>All Assignees</span>`
      : appliedCount === 1
        ? `<span><span class="ms-accent-count tabular">1</span> Assignee Selected</span>`
        : `<span><span class="ms-accent-count tabular">${appliedCount}</span> Assignees Selected</span>`;

    const selectedNames = appliedIds
      .map((id) => memberMap.get(id))
      .filter(Boolean)
      .map((m) => m.name);
    const defaultProjectId = state.selectedProjectId !== "all" && projectMap.has(state.selectedProjectId)
      ? state.selectedProjectId
      : (ws.projects[0] ? ws.projects[0].id : "");
    const defaultAssigneeId = appliedIds.length > 0
      ? appliedIds[0]
      : ws.currentUser.id;
    const defaultPriority = state.boardPriority !== "all" ? state.boardPriority : "medium";

    const checkIconSvg = `<svg width="11" height="11" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path d="M2.2 6.3L4.8 8.9L9.8 3.4" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
    const dashIconSvg = `<svg width="11" height="11" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path d="M2.5 6H9.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`;
    const chevronSvg = `<svg class="ms-chevron" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4 6L8 10L12 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

    const priStyle = {
      critical: "color:var(--ax-red);font-weight:700;",
      high: "color:var(--ax-orange-dark);font-weight:600;",
      medium: "color:var(--ax-muted);",
      low: "color:var(--ax-subtle);"
    };

    return `
      <div class="stack-16">
        <div class="panel" style="overflow:visible;">
          <div style="padding:14px 16px;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;">
            <div style="display:flex;flex-wrap:wrap;align-items:center;gap:10px;flex:1;">
              <input id="kanban-search" class="input" style="max-width:240px;" type="text" value="${esc(state.boardSearch)}" placeholder="Filter tasks by title or tag..." />
              <div class="seg-group">
                ${["all", "critical", "high", "medium", "low"].map((p) => `
                  <button type="button" class="seg-btn ${state.boardPriority === p ? "active" : ""}" data-board-pri="${p}">
                    ${p === "all" ? "All Priorities" : p.charAt(0).toUpperCase() + p.slice(1)}
                  </button>
                `).join("")}
              </div>

              <div id="kanban-assignee-ms" class="ms-wrap">
                <button
                  type="button"
                  id="btn-kanban-assignee-trigger"
                  class="ms-trigger ${state.boardAssigneeOpen ? "open" : ""} ${appliedCount > 0 ? "has-selection" : ""}"
                  aria-haspopup="listbox"
                  aria-expanded="${state.boardAssigneeOpen ? "true" : "false"}"
                  aria-controls="kanban-assignee-menu"
                >
                  <span class="ms-trigger-left">
                    ${triggerLabelHtml}
                  </span>
                  ${chevronSvg}
                </button>

                ${state.boardAssigneeOpen ? `
                  <div id="kanban-assignee-menu" class="ms-menu" role="dialog" aria-label="Filter Kanban board by assignees">
                    <div class="ms-head">
                      <label class="ms-select-all">
                        <input
                          type="checkbox"
                          id="kanban-assignee-select-all"
                          class="ms-chk-input"
                          ${allSelected ? "checked" : ""}
                        />
                        <span class="ms-chk-box ${someSelected ? "indeterminate" : ""}">
                          ${allSelected ? checkIconSvg : (someSelected ? dashIconSvg : "")}
                        </span>
                        <span>Select All</span>
                      </label>
                      <span class="ms-head-meta mono">${draftSet.size}/${sortedTeam.length} selected</span>
                    </div>

                    <div class="ms-list" role="listbox" aria-multiselectable="true">
                      ${sortedTeam.map((m) => {
                        const checked = draftSet.has(m.id);
                        const cnt = countByAssignee.get(m.id) || 0;
                        return `
                          <label class="ms-option ${checked ? "selected" : ""}">
                            <span class="ms-option-left">
                              <input
                                type="checkbox"
                                class="ms-chk-input"
                                data-assignee-opt="${esc(m.id)}"
                                ${checked ? "checked" : ""}
                              />
                              <span class="ms-chk-box">${checked ? checkIconSvg : ""}</span>
                              <span class="avatar" style="width:22px;height:22px;font-size:9.5px;background:${esc(m.avatar_bg)};">${esc(m.initials)}</span>
                              <span class="ms-option-name truncate">${esc(m.name)}</span>
                            </span>
                            <span class="ms-option-count mono">${cnt}</span>
                          </label>
                        `;
                      }).join("")}
                    </div>

                    <div class="ms-foot">
                      <button
                        type="button"
                        id="btn-kanban-assignee-clear"
                        class="ms-clear-btn"
                        ${draftSet.size === 0 && appliedCount === 0 ? "disabled" : ""}
                      >Clear Selection</button>
                      <button
                        type="button"
                        id="btn-kanban-assignee-apply"
                        class="ms-apply-btn"
                      >Apply Filter${draftSet.size > 0 ? " (" + draftSet.size + ")" : ""}</button>
                    </div>
                  </div>
                ` : ""}
              </div>
            </div>
            <span style="font-size:12px;color:var(--ax-subtle);">
              <span class="mono" style="color:var(--ax-charcoal);font-weight:600;">${filtered.length}</span> ${filtered.length === 1 ? "task" : "tasks"} &middot; Drag cards smoothly between columns to Completed
            </span>
          </div>
          ${appliedCount > 0 ? `
            <div class="kanban-filter-summary">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <span style="font-weight:600;color:#9B0A1A;">Filtered Assignees (${appliedCount}):</span>
                <span>${selectedNames.map((n) => esc(n)).join(" &middot; ")}</span>
              </div>
              <button type="button" id="btn-kanban-assignee-clear-inline" class="kanban-inline-clear">Clear Selection</button>
            </div>
          ` : ""}
        </div>

        <div class="kanban-grid" style="grid-template-columns:repeat(${Math.max(4, (window.AxitexEnterprise ? window.AxitexEnterprise.getStatusesForProject(ws, state.selectedProjectId) : COLUMNS).length)}, minmax(230px, 1fr));">
          ${(window.AxitexEnterprise ? window.AxitexEnterprise.getStatusesForProject(ws, state.selectedProjectId) : COLUMNS).map((col, colIdx, colsArr) => {
            const colId = col.key || col.id;
            const items = filtered.filter((t) => t.status === colId);
            const nextColObj = colIdx < colsArr.length - 1 ? colsArr[colIdx + 1] : null;
            const nextCol = nextColObj ? (nextColObj.key || nextColObj.id) : null;
            return `
              <div class="kanban-col" data-drop-col="${esc(colId)}">
                <div class="kanban-col-head">
                  <div class="kanban-col-heading">
                    <div class="kanban-col-title-row">
                      <span class="kanban-stage-name">${esc(col.label)}</span>
                      <span class="kanban-stage-count mono">${items.length}</span>
                    </div>
                    <div style="font-size:11px;color:var(--ax-faint);">${esc(col.hint || "")}</div>
                  </div>
                  ${canCreateTask ? `<button type="button" class="kanban-add-btn" data-quick-col="${esc(colId)}" title="Create a task in ${esc(col.label)}" aria-label="Create a task in ${esc(col.label)}" ${ws.projects.length === 0 ? "disabled" : ""}><span aria-hidden="true">+</span><span>Create</span></button>` : ""}
                </div>

                ${items.length === 0 && state.quickAddCol !== colId ? `<div class="kanban-empty-drop">Drop tasks here</div>` : ""}

                ${items.map((t) => {
                  const p = projectMap.get(t.project_id);
                  const m = memberMap.get(t.assignee_id);
                  const hasMeta = (t.subtask_count || 0) + (t.checklist_total || 0) + (t.comment_count || 0) + (t.attachment_count || 0) + (t.git_link_count || 0) > 0;
                  return `
                    <div class="kanban-card" draggable="true" data-drag-task="${esc(t.id)}">
                      <div style="display:flex;justify-content:space-between;font-size:11px;color:var(--ax-subtle);margin-bottom:5px;">
                        <span class="truncate">
                          <span class="mono" style="font-weight:600;color:var(--ax-muted);">${esc(p ? p.code : "")}</span>
                          <span style="margin:0 4px;">&middot;</span>
                          <span style="${priStyle[t.priority] || ""}">${esc(t.priority.charAt(0).toUpperCase() + t.priority.slice(1))}</span>
                        </span>
                        <span style="color:#C7C0B9;">&#8942;&#8942;</span>
                      </div>
                      <button type="button" data-open-task="${esc(t.id)}" style="background:none;border:none;padding:0;text-align:left;width:100%;font-size:13.5px;font-weight:600;color:var(--ax-charcoal);cursor:pointer;line-height:1.35;">
                        ${t.parent_task_id ? '<span class="meta-pill" style="margin-right:4px;">Sub</span>' : ""}${esc(t.title)}
                      </button>
                      ${hasMeta ? `
                        <div class="card-meta-badges">
                          ${t.subtask_count ? `<span class="meta-pill">${t.subtask_count} sub</span>` : ""}
                          ${t.checklist_total ? `<span class="meta-pill">${t.checklist_done || 0}/${t.checklist_total} chk</span>` : ""}
                          ${t.comment_count ? `<span class="meta-pill">${t.comment_count} cmt</span>` : ""}
                          ${t.attachment_count ? `<span class="meta-pill">${t.attachment_count} file</span>` : ""}
                          ${t.git_link_count ? `<span class="meta-pill">${t.git_link_count} git</span>` : ""}
                        </div>
                      ` : ""}
                      <div style="display:flex;align-items:center;gap:8px;margin-top:10px;">
                        <div class="prog-track" style="height:4px;"><div class="prog-fill" style="width:${t.progress}%;background:${t.status === "completed" ? "#15803D" : esc(p ? p.color : "#8B1E20")};"></div></div>
                        <span class="mono" style="font-size:10.5px;color:var(--ax-subtle);">${t.progress}%</span>
                      </div>
                      <div style="margin-top:10px;padding-top:8px;border-top:1px solid #F3F0ED;display:flex;align-items:center;justify-content:space-between;gap:6px;">
                        <div style="display:flex;align-items:center;gap:7px;min-width:0;">
                          <span class="avatar" style="width:20px;height:20px;font-size:9.5px;background:${esc(m ? m.avatar_bg : "#57534E")};" title="${esc(m ? m.name : "")}">${esc(m ? m.initials : "?")}</span>
                          <span class="mono truncate" style="font-size:11px;color:var(--ax-subtle);">${esc(t.due_date.slice(5))} &middot; ${t.logged_hours}/${t.estimated_hours}h</span>
                        </div>
                        ${nextCol ? `<button type="button" class="btn-icon" data-advance-task="${esc(t.id)}" data-advance-to="${esc(nextCol)}" title="Advance stage" style="color:var(--ax-maroon);font-weight:700;">&rarr;</button>` : ""}
                      </div>
                    </div>
                  `;
                }).join("")}

                ${state.quickAddCol === colId && canCreateTask && ws.projects.length > 0 ? `
                  <form class="kanban-card kanban-quick-create quick-add-form" data-col="${esc(colId)}">
                    <input class="input quick-add-input" type="text" required maxlength="200" placeholder="What needs to be done?" aria-label="Task title" />
                    <div class="kanban-quick-create-fields">
                      <select class="input quick-add-project" required aria-label="Project">
                        ${ws.projects.map((p) => `<option value="${esc(p.id)}" ${p.id === defaultProjectId ? "selected" : ""}>${esc(p.name)}</option>`).join("")}
                      </select>
                      <select class="input quick-add-assignee" aria-label="Assignee">
                        ${ws.team.map((m) => `<option value="${esc(m.id)}" ${m.id === defaultAssigneeId ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
                      </select>
                      <select class="input quick-add-priority" aria-label="Priority">
                        ${["critical", "high", "medium", "low"].map((priority) => `<option value="${priority}" ${priority === defaultPriority ? "selected" : ""}>${priority.charAt(0).toUpperCase() + priority.slice(1)}</option>`).join("")}
                      </select>
                    </div>
                    <div class="kanban-quick-create-actions">
                      <button type="button" class="btn btn-ghost quick-add-cancel">Cancel</button>
                      <button type="submit" class="btn btn-primary quick-add-submit">Create task</button>
                    </div>
                  </form>
                ` : ""}
              </div>
            `;
          }).join("")}
        </div>
      </div>
    `;
  }

  function renderGanttView(ws) {
    const isAdmin = ws.currentUser.role_type === "admin";
    const memberMap = new Map(ws.team.map((m) => [m.id, m]));
    const projects = state.selectedProjectId === "all" ? ws.projects : ws.projects.filter((p) => p.id === state.selectedProjectId);
    const visibleProjIds = new Set(projects.map((p) => p.id));
    const visibleTasks = ws.tasks.filter((t) => visibleProjIds.has(t.project_id) && t.status !== "cancelled");

    // Dynamically expand Gantt horizon around rolling Today & project/task dates
    const today = getTodayStr();
    let minIso = addDays(today, -14);
    let maxIso = addDays(today, 30);
    projects.forEach((p) => {
      if (p.start_date && p.start_date < minIso) minIso = p.start_date;
      if (p.end_date && p.end_date > maxIso) maxIso = p.end_date;
    });
    visibleTasks.forEach((t) => {
      if (t.start_date && t.start_date < minIso) minIso = t.start_date;
      if (t.due_date && t.due_date > maxIso) maxIso = t.due_date;
    });
    const TIMELINE_START = new Date(minIso + "T00:00:00Z");
    const rawSpan = daysBetween(TIMELINE_START, maxIso) + 5;
    const TIMELINE_DAYS = Math.max(45, Math.min(180, rawSpan));
    const dayW = state.ganttZoom === "day" ? 34 : 20;
    const totalW = TIMELINE_DAYS * dayW;
    const headers = [];
    for (let i = 0; i < TIMELINE_DAYS; i++) {
      const d = new Date(TIMELINE_START.getTime() + i * 86400000);
      const dow = d.getUTCDay();
      headers.push({
        str: d.toISOString().slice(0, 10),
        day: d.getUTCDate(),
        month: d.toLocaleDateString("en-US", { month: "short", timeZone: "UTC" }),
        wknd: dow === 0 || dow === 6,
        mon: dow === 1
      });
    }
    const todayX = daysBetween(TIMELINE_START, today) * dayW + dayW / 2;
    const selTask = ws.tasks.find((t) => t.id === state.ganttSelectedTaskId) || null;
    const singleProj = projects.length === 1 ? projects[0] : null;

    return `
      <div class="stack-16">
        <div class="panel" style="padding:14px 20px;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;">
          <div>
            <h2 style="font-size:15.5px;font-weight:700;">Project Plan &amp; Gantt Schedule</h2>
            <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">Click any bar or milestone to shift dates or adjust progress live</p>
          </div>
          <div style="display:flex;align-items:center;gap:14px;flex-wrap:wrap;">
            <span style="font-size:12px;color:var(--ax-muted);"><span style="display:inline-block;width:10px;height:8px;background:var(--ax-maroon);border-radius:2px;margin-right:5px;"></span>Deliverable</span>
            <span style="font-size:12px;color:var(--ax-muted);"><span style="color:var(--ax-orange);font-weight:700;margin-right:4px;">&#9670;</span>Milestone (0h)</span>
            <span style="font-size:12px;color:var(--ax-muted);"><span style="display:inline-block;width:2px;height:12px;background:var(--ax-orange);vertical-align:middle;margin-right:5px;"></span>Today (${esc(formatShortDate(today))})</span>
            ${isAdmin && singleProj ? `<button type="button" class="btn btn-soft" style="padding:5px 11px;font-size:12px;" data-proj-setup-miles="${esc(singleProj.id)}">+ Add Milestones</button>` : ""}
            <div class="seg-group">
              <button type="button" class="seg-btn ${state.ganttZoom === "day" ? "active" : ""}" data-gantt-zoom="day">Day Grid</button>
              <button type="button" class="seg-btn ${state.ganttZoom === "week" ? "active" : ""}" data-gantt-zoom="week">Compact</button>
            </div>
          </div>
        </div>

        ${selTask ? `
          <div class="panel" style="padding:14px 20px;border-color:rgba(139,30,32,0.4);display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:14px;">
            <div>
              <div class="mono" style="font-size:11.5px;color:var(--ax-subtle);">Selected Task &middot; ${esc(selTask.start_date)} &rarr; ${esc(selTask.due_date)}</div>
              <div style="font-size:14px;font-weight:700;margin-top:2px;">${esc(selTask.title)}</div>
            </div>
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
              <button type="button" class="btn btn-ghost" data-gantt-shift="-2">&larr; -2d</button>
              <button type="button" class="btn btn-ghost" data-gantt-shift="2">+2d &rarr;</button>
              <label style="display:inline-flex;align-items:center;gap:8px;font-size:12px;color:var(--ax-muted);">
                Progress
                <input id="gantt-prog-range" type="range" min="0" max="100" step="5" value="${selTask.progress}" style="width:96px;accent-color:var(--ax-maroon);" />
                <span class="mono" style="width:34px;text-align:right;color:var(--ax-charcoal);">${selTask.progress}%</span>
              </label>
              <button type="button" class="btn btn-primary" data-open-task="${esc(selTask.id)}">Edit Details</button>
            </div>
          </div>
        ` : ""}

        <div class="panel gantt-split">
          <div class="gantt-left">
            <div class="gantt-head" style="padding:0 16px;justify-content:space-between;font-size:12px;font-weight:600;color:var(--ax-subtle);">
              <span>Project / Task</span><span>Schedule</span>
            </div>
            ${projects.map((p) => {
              const pTasks = ws.tasks.filter((t) => t.project_id === p.id && t.status !== "cancelled").sort((a, b) => a.start_date.localeCompare(b.start_date));
              return `
                <div class="gantt-proj-row" style="padding:0 16px;justify-content:space-between;">
                  <span class="truncate" style="font-size:12px;font-weight:700;display:flex;align-items:center;gap:7px;">
                    <span style="width:8px;height:8px;border-radius:2px;background:${esc(p.color)};flex-shrink:0;"></span>
                    <span class="truncate">${esc(p.code)} &middot; ${esc(p.name)}</span>
                  </span>
                  <span class="mono" style="font-size:11px;color:var(--ax-subtle);">${p.progress}%</span>
                </div>
                ${pTasks.map((t) => {
                  const m = memberMap.get(t.assignee_id);
                  const sel = state.ganttSelectedTaskId === t.id;
                  return `
                    <button type="button" class="gantt-task-row" data-gantt-select="${esc(t.id)}" style="width:100%;border:none;border-bottom:1px solid var(--ax-divider);background:${sel ? "var(--ax-maroon-soft)" : "#fff"};padding:0 16px;justify-content:space-between;cursor:pointer;text-align:left;">
                      <span class="truncate" style="font-size:12.5px;font-weight:500;color:var(--ax-charcoal);">${t.is_milestone ? `<span style="color:var(--ax-orange);margin-right:4px;">&#9670;</span>` : ""}${esc(t.title)}</span>
                      <span class="mono nowrap" style="font-size:11px;color:var(--ax-subtle);margin-left:8px;">${esc(m ? m.initials : "")} &middot; ${esc(t.due_date.slice(5))}</span>
                    </button>
                  `;
                }).join("")}
              `;
            }).join("")}
          </div>

          <div class="gantt-right">
            <div style="width:${totalW}px;position:relative;">
              <div class="gantt-head">
                ${headers.map((h, i) => `
                  <div class="mono" style="width:${dayW}px;flex-shrink:0;height:100%;border-right:1px solid var(--ax-divider);display:flex;flex-direction:column;align-items:center;justify-content:flex-end;padding-bottom:6px;font-size:10px;background:${h.str === today ? "var(--ax-orange-soft)" : h.wknd ? "rgba(243,240,237,0.55)" : "transparent"};color:${h.str === today ? "var(--ax-orange)" : "var(--ax-subtle)"};font-weight:${h.str === today ? "700" : "400"};">
                    ${i === 0 || h.day === 1 ? `<span style="font-size:10px;font-weight:700;color:var(--ax-charcoal);margin-bottom:2px;">${esc(h.month)}</span>` : ""}
                    <span>${state.ganttZoom === "day" || h.mon || h.day === 1 ? h.day : ""}</span>
                  </div>
                `).join("")}
              </div>

              <div style="position:absolute;top:50px;bottom:0;left:${todayX}px;width:1.5px;background:var(--ax-orange);z-index:15;pointer-events:none;"></div>

              ${projects.map((p) => {
                const pTasks = ws.tasks.filter((t) => t.project_id === p.id && t.status !== "cancelled").sort((a, b) => a.start_date.localeCompare(b.start_date));
                const ps = Math.max(0, daysBetween(TIMELINE_START, p.start_date));
                const pe = Math.min(TIMELINE_DAYS, daysBetween(TIMELINE_START, p.end_date) + 1);
                return `
                  <div class="gantt-proj-row">
                    <div style="position:absolute;left:${ps * dayW}px;width:${Math.max(dayW, (pe - ps) * dayW)}px;height:7px;border-radius:999px;background:${esc(p.color)};opacity:0.32;"></div>
                  </div>
                  ${pTasks.map((t) => {
                    const ts = Math.max(0, daysBetween(TIMELINE_START, t.start_date));
                    const te = Math.min(TIMELINE_DAYS, Math.max(ts + 1, daysBetween(TIMELINE_START, t.due_date) + 1));
                    const lx = ts * dayW + 3;
                    const wx = Math.max(dayW - 6, (te - ts) * dayW - 6);
                    const sel = state.ganttSelectedTaskId === t.id;
                    const col = t.status === "completed" ? "#15803D" : p.color;
                    if (t.is_milestone) {
                      return `
                        <div class="gantt-task-row" style="background:${sel ? "rgba(249,240,240,0.65)" : "transparent"};">
                          <button type="button" data-gantt-select="${esc(t.id)}" style="position:absolute;left:${lx + wx - 10}px;z-index:10;background:none;border:none;display:inline-flex;align-items:center;gap:6px;cursor:pointer;">
                            <span style="color:var(--ax-orange);font-size:18px;line-height:1;">&#9670;</span>
                            <span style="font-size:11px;font-weight:600;background:#fff;border:1px solid var(--ax-border);padding:2px 6px;border-radius:4px;white-space:nowrap;">${esc(t.title)}</span>
                          </button>
                        </div>
                      `;
                    }
                    return `
                      <div class="gantt-task-row" style="background:${sel ? "rgba(249,240,240,0.65)" : "transparent"};">
                        <button type="button" class="gantt-bar ${sel ? "selected" : ""}" data-gantt-select="${esc(t.id)}" style="left:${lx}px;width:${wx}px;background:${esc(col)}28;">
                          <div style="position:absolute;inset:0 auto 0 0;width:${t.progress}%;background:${esc(col)};"></div>
                          <span class="truncate" style="position:relative;z-index:2;color:${t.progress > 45 ? "#fff" : "#1F1D1B"};">${esc(t.title)}</span>
                          <span class="mono" style="position:relative;z-index:2;font-size:10px;color:${t.progress > 82 ? "#fff" : "#57534E"};margin-left:6px;">${t.progress}%</span>
                        </button>
                      </div>
                    `;
                  }).join("")}
                `;
              }).join("")}
            </div>
          </div>
        </div>
      </div>
    `;
  }

  function parseCapWorkDays(raw) {
    const out = new Set();
    String(raw || "1,2,3,4,5").split(",").forEach((p) => {
      const n = parseInt(p.trim(), 10);
      if (n >= 1 && n <= 7) out.add(n);
    });
    return out.size ? out : new Set([1, 2, 3, 4, 5]);
  }

  function formatWorkDaysLabel(raw) {
    const set = parseCapWorkDays(raw);
    const arr = Array.from(set).sort((a, b) => a - b);
    if (arr.join(",") === "1,2,3,4,5") return "Mon–Fri";
    if (arr.join(",") === "1,2,3,4,5,6") return "Mon–Sat";
    if (arr.join(",") === "1,2,3,4,5,6,7") return "Daily";
    const names = ["", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    return arr.map((n) => names[n]).join(", ");
  }

  function buildCapWindow(weekOffset) {
    const todayDt = new Date(getTodayStr() + "T00:00:00Z");
    const todayWd = todayDt.getUTCDay() === 0 ? 7 : todayDt.getUTCDay();
    const base = new Date(todayDt.getTime() - (todayWd - 1) * 86400000);
    const start = new Date(base.getTime() + (weekOffset || 0) * 7 * 86400000);
    const dayNames = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const days = [];
    for (let i = 0; i < 7; i++) {
      const dt = new Date(start.getTime() + i * 86400000);
      const rawWd = dt.getUTCDay();
      const wd = rawWd === 0 ? 7 : rawWd;
      days.push({
        date: dt.toISOString().slice(0, 10),
        weekday: wd,
        label: dayNames[wd - 1] + " " + dt.getUTCDate(),
        short: dayNames[wd - 1],
        is_workday: wd <= 5
      });
    }
    const end = new Date(start.getTime() + 6 * 86400000);
    const label = months[start.getUTCMonth()] + " " + start.getUTCDate() + " – " + months[end.getUTCMonth()] + " " + end.getUTCDate() + ", " + end.getUTCFullYear();
    return { days, label };
  }

  function capAllocHoursOnDay(alloc, isoDate, isoWeekday) {
    if (alloc.start_date <= isoDate && isoDate <= alloc.end_date) {
      if (parseCapWorkDays(alloc.work_days).has(isoWeekday)) {
        return Number(alloc.daily_hours || 0);
      }
    }
    return 0;
  }

  function fmtSignedHours(val) {
    const n = Math.round(Number(val || 0) * 10) / 10;
    if (n > 0) return "+" + n.toFixed(1) + "h";
    if (n < 0) return n.toFixed(1) + "h";
    return "0.0h";
  }

  function renderCapacityView(ws) {
    const isAdmin = ws.currentUser.role_type === "admin";
    const allAllocations = Array.isArray(ws.allocations) ? ws.allocations : [];
    const projFilter = state.selectedProjectId;
    const scopedProjects = projFilter === "all" ? ws.projects : ws.projects.filter((p) => p.id === projFilter);
    const projMap = new Map(ws.projects.map((p) => [p.id, p]));
    const scopedTeamBase = isAdmin ? ws.team : ws.team.filter((m) => m.id === ws.currentUser.id);
    const scopedTeam = state.capMemberFilter === "all"
      ? scopedTeamBase
      : scopedTeamBase.filter((m) => m.id === state.capMemberFilter);

    // Strictly separate sources: Planned = ws.allocations, Actual = ws.timesheets
    const scopedAllocs = allAllocations.filter((a) => projFilter === "all" || a.project_id === projFilter);
    const scopedTimesheets = ws.timesheets.filter((ts) => projFilter === "all" || ts.project_id === projFilter);

    const win = buildCapWindow(state.capWeekOffset);
    const winDateSet = new Set(win.days.map((d) => d.date));

    // Index ACTUAL hours from Timesheets (never mixed with planned)
    const actualByMemberDate = new Map();
    const actualByProjMember = new Map();
    const actualByDate = new Map();
    scopedTimesheets.forEach((ts) => {
      if (!winDateSet.has(ts.work_date)) return;
      const hrs = Number(ts.hours || 0);
      const k1 = ts.member_id + "|" + ts.work_date;
      const k2 = ts.project_id + "|" + ts.member_id;
      actualByMemberDate.set(k1, (actualByMemberDate.get(k1) || 0) + hrs);
      actualByProjMember.set(k2, (actualByProjMember.get(k2) || 0) + hrs);
      actualByDate.set(ts.work_date, (actualByDate.get(ts.work_date) || 0) + hrs);
    });

    const teamMemberIds = new Set(scopedTeam.map((m) => m.id));
    const dailySeries = win.days.map((d) => {
      const capDay = d.is_workday
        ? Math.round(scopedTeam.reduce((s, m) => s + (Number(m.capacity_hours || 40) / 5), 0) * 10) / 10
        : 0;
      const planDay = Math.round(
        scopedAllocs
          .filter((a) => teamMemberIds.has(a.member_id))
          .reduce((s, a) => s + capAllocHoursOnDay(a, d.date, d.weekday), 0) * 10
      ) / 10;
      const actDay = Math.round(
        scopedTeam.reduce((s, m) => s + (actualByMemberDate.get(m.id + "|" + d.date) || 0), 0) * 10
      ) / 10;
      return {
        date: d.date,
        label: d.label,
        short: d.short,
        is_workday: d.is_workday,
        capacity_hours: capDay,
        planned_hours: planDay,
        actual_hours: actDay,
        variance_hours: Math.round((actDay - planDay) * 10) / 10
      };
    });

    // Team Capacity Matrix with daily workhour counting
    let overAllocatedMembers = 0;
    const matrixRows = scopedTeam.map((m) => {
      const weeklyCap = Math.round(Number(m.capacity_hours || 40) * 10) / 10;
      const dailyCap = Math.round((weeklyCap / 5) * 100) / 100;
      const mAllocs = scopedAllocs.filter((a) => a.member_id === m.id);
      const allMemberAllocs = allAllocations.filter((a) => a.member_id === m.id);
      const distinctProjIds = Array.from(new Set(allMemberAllocs.map((a) => a.project_id)));
      let weekPlanned = 0;
      let weekActual = 0;
      let overDays = 0;

      const dayCells = win.days.map((d) => {
        const dayCap = d.is_workday ? dailyCap : 0;
        let dayPlan = 0;
        const splits = [];
        mAllocs.forEach((a) => {
          const h = capAllocHoursOnDay(a, d.date, d.weekday);
          if (h > 0) {
            dayPlan += h;
            const p = projMap.get(a.project_id);
            splits.push((p ? p.code : a.project_id) + ": " + h.toFixed(1) + "h");
          }
        });
        dayPlan = Math.round(dayPlan * 10) / 10;
        const dayAct = Math.round((actualByMemberDate.get(m.id + "|" + d.date) || 0) * 10) / 10;
        const dayVar = Math.round((dayAct - dayPlan) * 10) / 10;
        weekPlanned += dayPlan;
        weekActual += dayAct;
        const isOver = d.is_workday ? dayPlan > dayCap + 0.01 : dayPlan > 0;
        if (isOver) overDays += 1;
        return {
          date: d.date,
          label: d.label,
          is_workday: d.is_workday,
          daily_capacity: dayCap,
          planned: dayPlan,
          actual: dayAct,
          variance: dayVar,
          is_over: isOver,
          splits
        };
      });

      weekPlanned = Math.round(weekPlanned * 10) / 10;
      weekActual = Math.round(weekActual * 10) / 10;
      const variance = Math.round((weekActual - weekPlanned) * 10) / 10;
      const planUtil = weeklyCap > 0 ? Math.round((weekPlanned / weeklyCap) * 100) : 0;
      const actUtil = weeklyCap > 0 ? Math.round((weekActual / weeklyCap) * 100) : 0;
      const adherence = weekPlanned > 0 ? Math.round((weekActual / weekPlanned) * 100) : null;
      const avail = Math.round((weeklyCap - weekPlanned) * 10) / 10;
      let statusLabel = "Available";
      if (planUtil > 100 || overDays > 0) {
        statusLabel = "Over-Allocated";
        overAllocatedMembers += 1;
      } else if (planUtil >= 80) {
        statusLabel = "Optimal";
      }

      return {
        member: m,
        weeklyCap,
        dailyCap,
        projectCount: distinctProjIds.length,
        weekPlanned,
        weekActual,
        variance,
        planUtil,
        actUtil,
        adherence,
        avail,
        overDays,
        statusLabel,
        dayCells
      };
    });

    const totalCap = Math.round(matrixRows.reduce((s, r) => s + r.weeklyCap, 0) * 10) / 10;
    const totalPlanned = Math.round(matrixRows.reduce((s, r) => s + r.weekPlanned, 0) * 10) / 10;
    const totalActual = Math.round(matrixRows.reduce((s, r) => s + r.weekActual, 0) * 10) / 10;
    const totalVar = Math.round((totalActual - totalPlanned) * 10) / 10;
    const totalPlanUtil = totalCap > 0 ? Math.round((totalPlanned / totalCap) * 100) : 0;
    const totalActUtil = totalCap > 0 ? Math.round((totalActual / totalCap) * 100) : 0;
    const totalAdherence = totalPlanned > 0 ? Math.round((totalActual / totalPlanned) * 100) : null;
    const totalAvail = Math.round((totalCap - totalPlanned) * 10) / 10;

    // Overview paired bar SVG
    const maxDailyVal = Math.max(
      12,
      ...dailySeries.map((d) => Math.max(d.capacity_hours, d.planned_hours, d.actual_hours))
    );
    const svgW = 700, svgH = 215, padL = 40, padR = 16, padT = 18, padB = 34;
    const plotW = svgW - padL - padR;
    const plotH = svgH - padT - padB;
    const slotW = plotW / dailySeries.length;
    const yScale = (v) => padT + plotH - (v / maxDailyVal) * plotH;
    const weekdayCap = dailySeries.find((d) => d.is_workday)?.capacity_hours || 0;
    const capLineY = yScale(weekdayCap);

    // Multi-project employee summary (for Section C)
    const memberMap = new Map(ws.team.map((m) => [m.id, m]));
    const multiProjectSummaries = scopedTeam.map((m) => {
      const mAll = allAllocations.filter((a) => a.member_id === m.id);
      const uniqueProjs = Array.from(new Set(mAll.map((a) => a.project_id)));
      const dailyTotal = Math.round(mAll.reduce((s, a) => s + Number(a.daily_hours || 0), 0) * 10) / 10;
      const dailyCap = Math.round((Number(m.capacity_hours || 40) / 5) * 10) / 10;
      return { member: m, count: uniqueProjs.length, dailyTotal, dailyCap, allocs: mAll };
    });

    // Server forecast (or recomputed if filtered by project/member)
    const serverForecast = ws.capacity && ws.capacity.forecast ? ws.capacity.forecast : null;
    const useServerForecast = serverForecast && projFilter === "all" && state.capMemberFilter === "all";
    let forecastWeeks = [];
    let realizationPct = serverForecast ? serverForecast.realization_ratio_pct : 85;
    if (useServerForecast) {
      forecastWeeks = serverForecast.weeks;
    } else {
      const ratio = totalPlanned > 0 ? Math.max(0.35, Math.min(1.25, totalActual / totalPlanned)) : 0.85;
      realizationPct = Math.round(ratio * 100);
      for (let wIdx = 0; wIdx < 5; wIdx++) {
        const fw = buildCapWindow(wIdx);
        const fDateSet = new Set(fw.days.map((d) => d.date));
        const wdCnt = fw.days.filter((d) => d.is_workday).length;
        const wCap = Math.round(scopedTeam.reduce((s, m) => s + (Number(m.capacity_hours || 40) / 5) * wdCnt, 0) * 10) / 10;
        let wPlan = 0;
        let wAct = 0;
        const overM = [];
        const mLoads = scopedTeam.map((m) => {
          const mCap = Math.round((Number(m.capacity_hours || 40) / 5) * wdCnt * 10) / 10;
          const mAllocs = scopedAllocs.filter((a) => a.member_id === m.id);
          let mPlan = 0;
          fw.days.forEach((d) => {
            mAllocs.forEach((a) => { mPlan += capAllocHoursOnDay(a, d.date, d.weekday); });
          });
          mPlan = Math.round(mPlan * 10) / 10;
          const mAct = Math.round(
            scopedTimesheets.filter((ts) => ts.member_id === m.id && fDateSet.has(ts.work_date)).reduce((s, ts) => s + Number(ts.hours || 0), 0) * 10
          ) / 10;
          wPlan += mPlan;
          wAct += mAct;
          const util = mCap > 0 ? Math.round((mPlan / mCap) * 100) : 0;
          if (util > 100) overM.push(m.name);
          return {
            member_id: m.id, name: m.name, initials: m.initials, avatar_bg: m.avatar_bg,
            capacity_hours: mCap, planned_hours: mPlan, actual_hours: mAct, util_pct: util,
            status: util > 100 ? "Overbooked" : util >= 75 ? "Balanced" : "Available"
          };
        });
        wPlan = Math.round(wPlan * 10) / 10;
        wAct = Math.round(wAct * 10) / 10;
        const wUtil = wCap > 0 ? Math.round((wPlan / wCap) * 100) : 0;
        forecastWeeks.push({
          week_index: wIdx,
          is_current: wIdx === 0,
          label: fw.label.replace(/,\s*\d{4}$/, ""),
          start_date: fw.days[0].date,
          end_date: fw.days[6].date,
          workdays: wdCnt,
          capacity_hours: wCap,
          planned_hours: wPlan,
          actual_hours: wAct,
          projected_actual_hours: wIdx === 0 ? wAct : Math.round(wPlan * ratio * 10) / 10,
          available_hours: Math.round((wCap - wPlan) * 10) / 10,
          planned_util_pct: wUtil,
          overallocated_members: overM,
          status: (wUtil > 100 || overM.length > 0) ? "Overload Risk" : (wUtil >= 75 ? "Balanced" : "Bench Available"),
          member_loads: mLoads
        });
      }
    }

    const showA = state.capSection === "all" || state.capSection === "overview";
    const showB = state.capSection === "all" || state.capSection === "matrix";
    const showC = state.capSection === "all" || state.capSection === "projects";
    const showD = state.capSection === "all" || state.capSection === "forecast";

    const maxForecastVal = Math.max(40, ...forecastWeeks.map((w) => Math.max(w.capacity_hours, w.planned_hours, w.projected_actual_hours)));

    return `
      <div class="stack-24">
        <!-- Top Control Strip -->
        <div class="panel panel-pad" style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:14px;">
          <div>
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
              <h2 style="font-size:17px;font-weight:700;letter-spacing:-0.015em;">Capacity Planning &amp; Resource Allocation</h2>
              <span class="mono" style="font-size:12px;color:var(--ax-subtle);">&middot; ${esc(win.label)}</span>
            </div>
            <p style="font-size:12.5px;color:var(--ax-subtle);margin-top:4px;">
              <strong style="color:var(--ax-maroon);">Planned Allocation</strong> is sourced exclusively from Capacity Planning &middot;
              <strong style="color:var(--ax-orange);">Actual Hours</strong> are sourced exclusively from Timesheets &middot;
              Values are never mixed and are compared side-by-side.
            </p>
          </div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <div class="seg-group">
              <button type="button" class="seg-btn" id="btn-cap-prev-wk">&larr; Prev</button>
              <button type="button" class="seg-btn ${state.capWeekOffset === 0 ? "active" : ""}" id="btn-cap-cur-wk">Active Week</button>
              <button type="button" class="seg-btn" id="btn-cap-next-wk">Next &rarr;</button>
            </div>
            ${isAdmin ? `
              <select id="cap-member-filter" class="select" style="width:170px;font-size:12.5px;">
                <option value="all" ${state.capMemberFilter === "all" ? "selected" : ""}>All Team Members</option>
                ${ws.team.map((m) => `<option value="${esc(m.id)}" ${state.capMemberFilter === m.id ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
              </select>
              <button id="btn-cap-new-alloc" type="button" class="btn btn-primary">+ Allocate Resource</button>
            ` : `
              <button type="button" class="btn btn-soft" data-nav="timesheets">Log Actuals in Timesheets &rarr;</button>
            `}
          </div>
        </div>

        <!-- Section Navigation Strip -->
        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
          <div class="seg-group">
            ${[
              ["all", "All Sections"],
              ["overview", "A. Overview"],
              ["matrix", "B. Team Matrix"],
              ["projects", "C. Project Allocation"],
              ["forecast", "D. Forecasting"]
            ].map(([k, lbl]) => `
              <button type="button" class="seg-btn ${state.capSection === k ? "active" : ""}" data-cap-sec="${k}">${lbl}</button>
            `).join("")}
          </div>
          <div class="cap-legend">
            <span><span class="cap-swatch" style="background:var(--ax-maroon);"></span>Planned Allocation (Capacity)</span>
            <span><span class="cap-swatch" style="background:var(--ax-orange);"></span>Actual Logged (Timesheets)</span>
            <span><span class="cap-swatch" style="background:#D6D1CC;"></span>Team Capacity Limit</span>
          </div>
        </div>

        ${showA ? `
          <!-- SECTION A: CAPACITY OVERVIEW -->
          <section class="stack-24" style="gap:16px;">
            <div class="panel kpi-bar">
              <div class="kpi-cell">
                <div class="kpi-label">A. Team Capacity</div>
                <div class="kpi-val mono">${totalCap.toFixed(1)}h</div>
                <div class="kpi-sub">${scopedTeam.length} member${scopedTeam.length === 1 ? "" : "s"} &middot; ${weekdayCap.toFixed(1)}h/workday limit</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Planned Allocation</div>
                <div class="kpi-val mono" style="color:var(--ax-maroon);">${totalPlanned.toFixed(1)}h</div>
                <div class="kpi-sub"><span class="mono">${totalPlanUtil}%</span> of capacity &middot; ${totalAvail >= 0 ? `<span style="color:var(--ax-green);">${totalAvail.toFixed(1)}h headroom</span>` : `<span style="color:var(--ax-red);">${Math.abs(totalAvail).toFixed(1)}h over capacity</span>`}</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Actual Hours (Timesheets)</div>
                <div class="kpi-val mono" style="color:var(--ax-orange);">${totalActual.toFixed(1)}h</div>
                <div class="kpi-sub"><span class="mono">${totalActUtil}%</span> of capacity &middot; Source: Timesheets</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Planned vs. Actual</div>
                <div class="kpi-val mono" style="color:${totalVar >= 0 ? "var(--ax-green)" : "var(--ax-charcoal)"};">${fmtSignedHours(totalVar)}</div>
                <div class="kpi-sub">${totalAdherence !== null ? `<span class="mono">${totalAdherence}%</span> plan adherence` : "No planned hours"} &middot; <span style="color:${overAllocatedMembers > 0 ? "var(--ax-red)" : "var(--ax-green)"};">${overAllocatedMembers} over-allocated</span></div>
              </div>
            </div>

            <div class="panel panel-pad">
              <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:14px;">
                <div>
                  <h3 style="font-size:15.5px;font-weight:700;">A. Daily Planned Allocation vs. Actual Hours (${esc(win.label)})</h3>
                  <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">Side-by-side daily comparison against team daily workhour capacity &mdash; planned and actual bars remain strictly separate</p>
                </div>
                <span class="mono" style="font-size:12px;color:var(--ax-muted);">Variance (Actual &minus; Planned): <strong>${fmtSignedHours(totalVar)}</strong></span>
              </div>
              <svg viewBox="0 0 ${svgW} ${svgH}" style="width:100%;height:auto;display:block;">
                ${[0, 0.25, 0.5, 0.75, 1].map((frac) => {
                  const val = Math.round(maxDailyVal * frac);
                  const y = yScale(val);
                  return `<line x1="${padL}" y1="${y}" x2="${svgW - padR}" y2="${y}" stroke="#EFECE9" stroke-width="1" />
                          <text x="${padL - 8}" y="${y + 3}" text-anchor="end" fill="#A09B96" font-size="10" font-family="JetBrains Mono,monospace">${val}h</text>`;
                }).join("")}
                ${weekdayCap > 0 ? `
                  <line x1="${padL}" y1="${capLineY}" x2="${svgW - padR}" y2="${capLineY}" stroke="#A09B96" stroke-width="1.25" stroke-dasharray="4 4" />
                  <text x="${svgW - padR - 4}" y="${capLineY - 5}" text-anchor="end" fill="#78716C" font-size="10" font-family="JetBrains Mono,monospace">Workday Capacity ${weekdayCap.toFixed(0)}h/d</text>
                ` : ""}
                ${dailySeries.map((d, i) => {
                  const cx = padL + i * slotW + slotW / 2;
                  const barW = Math.min(22, slotW * 0.28);
                  const gap = 4;
                  const pH = (d.planned_hours / maxDailyVal) * plotH;
                  const aH = (d.actual_hours / maxDailyVal) * plotH;
                  const pY = padT + plotH - pH;
                  const aY = padT + plotH - aH;
                  const overDay = d.is_workday && d.planned_hours > d.capacity_hours + 0.01;
                  return `
                    <g>
                      ${d.planned_hours > 0 ? `<rect x="${cx - barW - gap / 2}" y="${pY}" width="${barW}" height="${Math.max(2, pH)}" rx="3" fill="${overDay ? "#B91C1C" : "#8B1E20"}"><title>${esc(d.label)} Planned Allocation: ${d.planned_hours.toFixed(1)}h (Cap ${d.capacity_hours.toFixed(1)}h)</title></rect>` : ""}
                      ${d.actual_hours > 0 ? `<rect x="${cx + gap / 2}" y="${aY}" width="${barW}" height="${Math.max(2, aH)}" rx="3" fill="#E66A1F"><title>${esc(d.label)} Actual Logged (Timesheets): ${d.actual_hours.toFixed(1)}h</title></rect>` : ""}
                      <text x="${cx}" y="${svgH - 14}" text-anchor="middle" fill="${d.is_workday ? "#57534E" : "#A09B96"}" font-size="10.5" font-weight="${d.is_workday ? "600" : "400"}" font-family="JetBrains Mono,monospace">${esc(d.label)}</text>
                      <text x="${cx}" y="${svgH - 2}" text-anchor="middle" fill="#8B847E" font-size="9.5" font-family="JetBrains Mono,monospace">${d.planned_hours.toFixed(0)}p / ${d.actual_hours.toFixed(0)}a</text>
                    </g>
                  `;
                }).join("")}
              </svg>
            </div>
          </section>
        ` : ""}

        ${showB ? `
          <!-- SECTION B: TEAM CAPACITY MATRIX (DAILY WORKHOUR COUNTING) -->
          <section class="panel" style="overflow:hidden;">
            <div class="panel-head">
              <div>
                <h3 style="font-size:15.5px;font-weight:700;">B. Team Capacity Matrix &mdash; Daily Workhour Counting</h3>
                <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">Each day cell displays <strong style="color:var(--ax-maroon);">P</strong> (Planned hours from Capacity Planning) above <strong style="color:var(--ax-orange);">A</strong> (Actual hours from Timesheets). Hover any day for per-project breakdown.</p>
              </div>
              <span class="mono" style="font-size:12px;color:var(--ax-muted);">${esc(win.label)}</span>
            </div>
            <div class="table-wrap">
              <table class="ax-table">
                <thead>
                  <tr>
                    <th style="min-width:210px;">Team Member</th>
                    <th class="num-right nowrap">Daily Cap</th>
                    ${win.days.map((d) => `<th class="num-right mono nowrap" style="color:${d.is_workday ? "var(--ax-subtle)" : "#B5AEA8"};">${esc(d.label)}</th>`).join("")}
                    <th class="num-right nowrap" style="color:var(--ax-maroon);">Planned</th>
                    <th class="num-right nowrap" style="color:var(--ax-orange);">Actual (TS)</th>
                    <th class="num-right nowrap">Variance</th>
                    <th class="nowrap">Status</th>
                    ${isAdmin ? `<th class="num-right"></th>` : ""}
                  </tr>
                </thead>
                <tbody>
                  ${matrixRows.length === 0 ? `
                    <tr><td colspan="${isAdmin ? 14 : 13}" style="text-align:center;padding:34px;color:var(--ax-subtle);">No team members match the current filter.</td></tr>
                  ` : matrixRows.map((row) => {
                    const m = row.member;
                    const stCol = row.statusLabel === "Over-Allocated" ? "var(--ax-red)" : (row.statusLabel === "Optimal" ? "var(--ax-green)" : "var(--ax-muted)");
                    return `
                      <tr>
                        <td>
                          <div style="display:flex;align-items:center;gap:10px;">
                            <span class="avatar" style="width:30px;height:30px;font-size:11px;background:${esc(m.avatar_bg)};">${esc(m.initials)}</span>
                            <div style="min-width:0;">
                              <div style="font-size:13px;font-weight:600;white-space:nowrap;">${esc(m.name)}</div>
                              <div style="font-size:11.5px;color:var(--ax-subtle);white-space:nowrap;">${esc(m.role)} &middot; <span class="mono">${row.projectCount} proj</span></div>
                            </div>
                          </div>
                        </td>
                        <td class="num-right mono" style="font-size:12px;color:var(--ax-muted);white-space:nowrap;">
                          <div>${row.dailyCap.toFixed(1)}h/d</div>
                          <div style="font-size:10.5px;color:var(--ax-faint);">${row.weeklyCap.toFixed(0)}h/wk</div>
                        </td>
                        ${row.dayCells.map((dc) => {
                          const tip = dc.date + " | Cap: " + dc.daily_capacity.toFixed(1) + "h | Planned: " + dc.planned.toFixed(1) + "h" + (dc.splits.length ? " (" + dc.splits.join(", ") + ")" : "") + " | Actual (Timesheets): " + dc.actual.toFixed(1) + "h | Variance: " + fmtSignedHours(dc.variance);
                          return `
                            <td class="cap-cell mono ${!dc.is_workday ? "wknd" : ""} ${dc.is_over ? "over" : ""}" title="${esc(tip)}">
                              <span class="cap-p ${dc.planned === 0 ? "zero" : ""} ${dc.is_over ? "over" : ""}">P ${dc.planned > 0 ? dc.planned.toFixed(1) + "h" : "&mdash;"}</span>
                              <span class="cap-a ${dc.actual === 0 ? "zero" : ""}">A ${dc.actual > 0 ? dc.actual.toFixed(1) + "h" : "&mdash;"}</span>
                            </td>
                          `;
                        }).join("")}
                        <td class="num-right mono" style="border-left:1px solid var(--ax-border);white-space:nowrap;">
                          <div style="font-size:12.5px;font-weight:700;color:${row.planUtil > 100 ? "var(--ax-red)" : "var(--ax-maroon)"};">${row.weekPlanned.toFixed(1)}h</div>
                          <div style="font-size:10.5px;color:var(--ax-subtle);">${row.planUtil}% cap</div>
                        </td>
                        <td class="num-right mono" style="white-space:nowrap;">
                          <div style="font-size:12.5px;font-weight:700;color:var(--ax-orange);">${row.weekActual.toFixed(1)}h</div>
                          <div style="font-size:10.5px;color:var(--ax-subtle);">${row.actUtil}% cap</div>
                        </td>
                        <td class="num-right mono" style="white-space:nowrap;">
                          <div style="font-size:12px;font-weight:700;color:${row.variance >= 0 ? "var(--ax-green)" : "var(--ax-charcoal)"};">${fmtSignedHours(row.variance)}</div>
                          <div style="font-size:10.5px;color:var(--ax-subtle);">${row.adherence !== null ? row.adherence + "% adh" : "&mdash;"}</div>
                        </td>
                        <td style="font-size:12px;font-weight:700;color:${stCol};white-space:nowrap;">${esc(row.statusLabel)}</td>
                        ${isAdmin ? `
                          <td class="num-right" style="white-space:nowrap;">
                            <button type="button" class="btn-icon" data-cap-alloc-member="${esc(m.id)}" title="Allocate ${esc(m.name)} to a project" style="font-weight:700;color:var(--ax-maroon);">+</button>
                          </td>
                        ` : ""}
                      </tr>
                    `;
                  }).join("")}
                </tbody>
                ${matrixRows.length > 0 ? `
                  <tfoot>
                    <tr style="background:var(--ax-canvas);font-weight:700;">
                      <td style="font-size:12.5px;">Daily Totals (${matrixRows.length} member${matrixRows.length === 1 ? "" : "s"})</td>
                      <td class="num-right mono" style="font-size:11.5px;color:var(--ax-subtle);">${weekdayCap.toFixed(1)}h/d</td>
                      ${dailySeries.map((d) => `
                        <td class="cap-cell mono ${!d.is_workday ? "wknd" : ""}">
                          <span class="cap-p ${d.planned_hours === 0 ? "zero" : ""}">P ${d.planned_hours.toFixed(1)}h</span>
                          <span class="cap-a ${d.actual_hours === 0 ? "zero" : ""}">A ${d.actual_hours.toFixed(1)}h</span>
                        </td>
                      `).join("")}
                      <td class="num-right mono" style="border-left:1px solid var(--ax-border);color:var(--ax-maroon);">${totalPlanned.toFixed(1)}h</td>
                      <td class="num-right mono" style="color:var(--ax-orange);">${totalActual.toFixed(1)}h</td>
                      <td class="num-right mono">${fmtSignedHours(totalVar)}</td>
                      <td class="mono" style="font-size:11.5px;color:var(--ax-subtle);">${totalAdherence !== null ? totalAdherence + "% adh" : "&mdash;"}</td>
                      ${isAdmin ? `<td></td>` : ""}
                    </tr>
                  </tfoot>
                ` : ""}
              </table>
            </div>
          </section>
        ` : ""}

        ${showC ? `
          <!-- SECTION C: PROJECT RESOURCE ALLOCATION (MULTI-PROJECT ADMIN) -->
          <section class="panel" style="overflow:hidden;">
            <div class="panel-head">
              <div>
                <h3 style="font-size:15.5px;font-weight:700;">C. Project Resource Allocation</h3>
                <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">${isAdmin ? "Allocate employees across multiple projects simultaneously and compare planned project hours against actual Timesheet logs." : "Your planned multi-project allocations compared against actual hours logged in Timesheets."}</p>
              </div>
              ${isAdmin ? `<button type="button" class="btn btn-primary" data-cap-open-modal="1">+ Allocate Employee</button>` : ""}
            </div>

            <!-- Multi-Project Split Strip -->
            <div class="cap-split-strip">
              ${multiProjectSummaries.map((s) => {
                const over = s.dailyTotal > s.dailyCap + 0.01;
                return `
                  <div class="cap-split-item">
                    <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
                      <span style="font-size:12.5px;font-weight:700;">${esc(s.member.name)}</span>
                      <span class="mono" style="font-size:11.5px;font-weight:700;color:${over ? "var(--ax-red)" : "var(--ax-maroon)"};">${s.dailyTotal.toFixed(1)}h / ${s.dailyCap.toFixed(1)}h/d</span>
                    </div>
                    <div style="font-size:11.5px;color:var(--ax-subtle);margin-top:4px;">
                      ${s.count} project${s.count === 1 ? "" : "s"} &middot;
                      ${s.allocs.length ? s.allocs.map((a) => {
                        const p = projMap.get(a.project_id);
                        return `<span class="mono">${esc(p ? p.code : a.project_id)} ${Number(a.daily_hours).toFixed(1)}h</span>`;
                      }).join(" &middot; ") : "Unallocated"}
                    </div>
                  </div>
                `;
              }).join("")}
            </div>

            <!-- Project-grouped allocation tables -->
            <div>
              ${scopedProjects.map((p) => {
                const pAllocs = allAllocations.filter((a) => a.project_id === p.id && teamMemberIds.has(a.member_id));
                const projWinPlanned = Math.round(pAllocs.reduce((sum, a) => {
                  return sum + win.days.reduce((ds, d) => ds + capAllocHoursOnDay(a, d.date, d.weekday), 0);
                }, 0) * 10) / 10;
                const projWinActual = Math.round(
                  scopedTimesheets
                    .filter((ts) => ts.project_id === p.id && winDateSet.has(ts.work_date) && teamMemberIds.has(ts.member_id))
                    .reduce((s, ts) => s + Number(ts.hours || 0), 0) * 10
                ) / 10;
                const projVar = Math.round((projWinActual - projWinPlanned) * 10) / 10;
                const projAdh = projWinPlanned > 0 ? Math.round((projWinActual / projWinPlanned) * 100) : null;
                const seenActualMembers = new Set();

                return `
                  <div class="cap-proj-head">
                    <div style="display:flex;align-items:center;gap:10px;min-width:0;">
                      <span style="width:10px;height:10px;border-radius:2px;background:${esc(p.color)};flex-shrink:0;"></span>
                      <div>
                        <div style="font-size:13.5px;font-weight:700;"><span class="mono" style="font-size:12px;color:var(--ax-subtle);margin-right:6px;">${esc(p.code)}</span>${esc(p.name)}</div>
                        <div style="font-size:11.5px;color:var(--ax-subtle);">${esc(p.client)} &middot; ${pAllocs.length} allocation${pAllocs.length === 1 ? "" : "s"} &middot; Est. Effort <span class="mono">${Number(p.estimated_effort_hours || p.budget_hours || 0)}h</span>${p.financial_budget != null ? ` &middot; Financial Budget <span class="mono">${esc(formatMoney(p.financial_budget, p.currency_code))}</span>` : ""}</div>
                      </div>
                    </div>
                    <div style="display:flex;align-items:center;gap:16px;flex-wrap:wrap;">
                      <div class="mono" style="font-size:12px;">
                        <span style="color:var(--ax-maroon);font-weight:700;">Plan ${projWinPlanned.toFixed(1)}h</span>
                        <span style="color:#D6D1CC;margin:0 6px;">/</span>
                        <span style="color:var(--ax-orange);font-weight:700;">Actual ${projWinActual.toFixed(1)}h</span>
                        <span style="color:#D6D1CC;margin:0 6px;">/</span>
                        <span style="color:${projVar >= 0 ? "var(--ax-green)" : "var(--ax-muted)"};">Var ${fmtSignedHours(projVar)}${projAdh !== null ? " (" + projAdh + "%)" : ""}</span>
                      </div>
                      ${isAdmin ? `<button type="button" class="btn btn-ghost" style="padding:5px 10px;font-size:12px;" data-cap-alloc-proj="${esc(p.id)}">+ Add Member</button>` : ""}
                    </div>
                  </div>
                  ${pAllocs.length === 0 ? `
                    <div style="padding:16px 24px;font-size:12.5px;color:var(--ax-subtle);border-bottom:1px solid var(--ax-divider);">No resources allocated to this project yet.</div>
                  ` : `
                    <div class="table-wrap">
                      <table class="ax-table">
                        <thead>
                          <tr>
                            <th>Employee</th>
                            <th>Role / Scope</th>
                            <th class="num-right">Daily Plan</th>
                            <th>Schedule</th>
                            <th class="num-right" style="color:var(--ax-maroon);">Window Planned</th>
                            <th class="num-right" style="color:var(--ax-orange);">Window Actual (TS)</th>
                            <th class="num-right">Variance</th>
                            ${isAdmin ? `<th class="num-right">Actions</th>` : ""}
                          </tr>
                        </thead>
                        <tbody>
                          ${pAllocs.map((a) => {
                            const mem = memberMap.get(a.member_id);
                            const memProjCount = new Set(allAllocations.filter((x) => x.member_id === a.member_id).map((x) => x.project_id)).size;
                            const winPlan = Math.round(win.days.reduce((s, d) => s + capAllocHoursOnDay(a, d.date, d.weekday), 0) * 10) / 10;
                            let winAct = 0;
                            if (!seenActualMembers.has(a.member_id)) {
                              winAct = Math.round((actualByProjMember.get(p.id + "|" + a.member_id) || 0) * 10) / 10;
                              seenActualMembers.add(a.member_id);
                            }
                            const rowVar = Math.round((winAct - winPlan) * 10) / 10;
                            return `
                              <tr>
                                <td>
                                  <div style="display:flex;align-items:center;gap:9px;">
                                    <span class="avatar" style="width:26px;height:26px;font-size:10px;background:${esc(mem ? mem.avatar_bg : "#8B1E20")};">${esc(mem ? mem.initials : "?")}</span>
                                    <div>
                                      <div style="font-size:12.5px;font-weight:600;white-space:nowrap;">${esc(mem ? mem.name : a.member_id)}</div>
                                      <div style="font-size:11px;color:var(--ax-subtle);">${memProjCount > 1 ? `Multi-project (${memProjCount} projects)` : "Single project"}</div>
                                    </div>
                                  </div>
                                </td>
                                <td>
                                  <div style="font-size:12.5px;font-weight:500;">${esc(a.role_label || (mem ? mem.role : ""))}</div>
                                  ${a.notes ? `<div style="font-size:11.5px;color:var(--ax-subtle);margin-top:2px;">${esc(a.notes)}</div>` : ""}
                                </td>
                                <td class="num-right mono" style="font-size:12.5px;font-weight:700;color:var(--ax-maroon);white-space:nowrap;">${Number(a.daily_hours).toFixed(1)}h/d</td>
                                <td class="mono" style="font-size:11.5px;color:var(--ax-muted);white-space:nowrap;">
                                  <div>${esc(a.start_date)} &rarr; ${esc(a.end_date)}</div>
                                  <div style="font-size:10.5px;color:var(--ax-subtle);">${esc(formatWorkDaysLabel(a.work_days))}</div>
                                </td>
                                <td class="num-right mono" style="font-size:12.5px;font-weight:700;color:var(--ax-maroon);">${winPlan.toFixed(1)}h</td>
                                <td class="num-right mono" style="font-size:12.5px;font-weight:700;color:var(--ax-orange);">${winAct.toFixed(1)}h</td>
                                <td class="num-right mono" style="font-size:12px;font-weight:600;color:${rowVar >= 0 ? "var(--ax-green)" : "var(--ax-muted)"};">${fmtSignedHours(rowVar)}</td>
                                ${isAdmin ? `
                                  <td class="num-right" style="white-space:nowrap;">
                                    <button type="button" class="btn btn-ghost" style="padding:4px 9px;font-size:11.5px;" data-cap-edit="${esc(a.id)}">Edit</button>
                                    <button type="button" class="btn-icon" style="color:var(--ax-red);margin-left:4px;" data-cap-del="${esc(a.id)}" title="Remove allocation">&times;</button>
                                  </td>
                                ` : ""}
                              </tr>
                            `;
                          }).join("")}
                        </tbody>
                      </table>
                    </div>
                  `}
                `;
              }).join("")}
            </div>
          </section>
        ` : ""}

        ${showD ? `
          <!-- SECTION D: CAPACITY FORECASTING -->
          <section class="stack-24" style="gap:16px;">
            <div class="panel" style="overflow:hidden;">
              <div class="panel-head">
                <div>
                  <h3 style="font-size:15.5px;font-weight:700;">D. Capacity Forecasting &mdash; 5-Week Horizon</h3>
                  <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">Weekly planned allocation counted day-by-day against team capacity, alongside projected actual delivery at current <span class="mono">${realizationPct}%</span> Timesheet realization rate</p>
                </div>
                <span class="mono" style="font-size:12px;color:var(--ax-muted);">${esc(forecastWeeks.length ? forecastWeeks[0].label + " – " + forecastWeeks[forecastWeeks.length - 1].label : "")}</span>
              </div>

              <!-- 5-Week Visual Bar Strip -->
              <div style="padding:18px 24px;border-bottom:1px solid var(--ax-divider);display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:14px;">
                ${forecastWeeks.map((fw) => {
                  const planPctH = Math.min(100, Math.round((fw.planned_hours / maxForecastVal) * 100));
                  const projPctH = Math.min(100, Math.round((fw.projected_actual_hours / maxForecastVal) * 100));
                  const capPctH = Math.min(100, Math.round((fw.capacity_hours / maxForecastVal) * 100));
                  const overW = fw.planned_util_pct > 100 || fw.overallocated_members.length > 0;
                  return `
                    <div style="border:1px solid var(--ax-divider);border-radius:10px;padding:12px;background:${fw.is_current ? "#FAF9F8" : "#FFFFFF"};">
                      <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:8px;">
                        <span class="mono" style="font-size:11px;font-weight:700;color:${fw.is_current ? "var(--ax-maroon)" : "var(--ax-charcoal)"};">${esc(fw.label)}</span>
                        <span class="mono" style="font-size:11px;font-weight:700;color:${overW ? "var(--ax-red)" : "var(--ax-green)"};">${fw.planned_util_pct}%</span>
                      </div>
                      <div style="height:82px;display:flex;align-items:flex-end;gap:6px;padding-bottom:6px;border-bottom:1px solid var(--ax-divider);">
                        <div style="flex:1;height:100%;display:flex;flex-direction:column;justify-content:flex-end;">
                          <div style="height:${capPctH}%;background:#E6E2DE;border-radius:3px 3px 0 0;" title="Capacity ${fw.capacity_hours.toFixed(1)}h"></div>
                        </div>
                        <div style="flex:1;height:100%;display:flex;flex-direction:column;justify-content:flex-end;">
                          <div style="height:${planPctH}%;background:${overW ? "#B91C1C" : "#8B1E20"};border-radius:3px 3px 0 0;" title="Planned ${fw.planned_hours.toFixed(1)}h"></div>
                        </div>
                        <div style="flex:1;height:100%;display:flex;flex-direction:column;justify-content:flex-end;">
                          <div style="height:${projPctH}%;background:#E66A1F;opacity:${fw.is_current ? "1" : "0.7"};border-radius:3px 3px 0 0;" title="${fw.is_current ? "Actual (TS)" : "Projected Actual"} ${fw.projected_actual_hours.toFixed(1)}h"></div>
                        </div>
                      </div>
                      <div class="mono" style="margin-top:8px;font-size:11px;display:flex;justify-content:space-between;color:var(--ax-muted);">
                        <span>Cap ${fw.capacity_hours.toFixed(0)}h</span>
                        <span style="color:var(--ax-maroon);font-weight:700;">Plan ${fw.planned_hours.toFixed(0)}h</span>
                      </div>
                      <div class="mono" style="margin-top:2px;font-size:10.5px;color:${fw.available_hours < 0 ? "var(--ax-red)" : "var(--ax-subtle)"};">
                        ${fw.available_hours >= 0 ? fw.available_hours.toFixed(1) + "h bench" : Math.abs(fw.available_hours).toFixed(1) + "h deficit"}
                      </div>
                    </div>
                  `;
                }).join("")}
              </div>

              <!-- Forecast Summary Table -->
              <div class="table-wrap">
                <table class="ax-table">
                  <thead>
                    <tr>
                      <th>Forecast Week</th>
                      <th class="num-right">Workdays</th>
                      <th class="num-right">Capacity</th>
                      <th class="num-right" style="color:var(--ax-maroon);">Planned Alloc</th>
                      <th class="num-right" style="color:var(--ax-orange);">Actual / Projected</th>
                      <th class="num-right">Headroom / Deficit</th>
                      <th class="num-right">Planned Util</th>
                      <th>Forecast Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${forecastWeeks.map((fw) => {
                      const stCol = fw.status === "Overload Risk" ? "var(--ax-red)" : (fw.status === "Balanced" ? "var(--ax-green)" : "var(--ax-muted)");
                      return `
                        <tr>
                          <td style="font-weight:600;white-space:nowrap;">
                            ${esc(fw.label)} ${fw.is_current ? `<span style="font-size:11px;color:var(--ax-maroon);font-weight:700;">&middot; Active</span>` : ""}
                          </td>
                          <td class="num-right mono" style="color:var(--ax-muted);">${fw.workdays}d</td>
                          <td class="num-right mono">${fw.capacity_hours.toFixed(1)}h</td>
                          <td class="num-right mono" style="font-weight:700;color:var(--ax-maroon);">${fw.planned_hours.toFixed(1)}h</td>
                          <td class="num-right mono" style="font-weight:600;color:var(--ax-orange);">
                            ${fw.projected_actual_hours.toFixed(1)}h <span style="font-size:10.5px;color:var(--ax-subtle);font-weight:400;">${fw.is_current ? "(TS)" : "(est)"}</span>
                          </td>
                          <td class="num-right mono" style="font-weight:600;color:${fw.available_hours < 0 ? "var(--ax-red)" : "var(--ax-green)"};">
                            ${fw.available_hours >= 0 ? "+" + fw.available_hours.toFixed(1) + "h" : fw.available_hours.toFixed(1) + "h"}
                          </td>
                          <td class="num-right mono" style="font-weight:700;">${fw.planned_util_pct}%</td>
                          <td>
                            <span style="font-size:12px;font-weight:700;color:${stCol};">${esc(fw.status)}</span>
                            ${fw.overallocated_members.length ? `<div style="font-size:11px;color:var(--ax-red);margin-top:2px;">Overbooked: ${esc(fw.overallocated_members.join(", "))}</div>` : ""}
                          </td>
                        </tr>
                      `;
                    }).join("")}
                  </tbody>
                </table>
              </div>
            </div>

            <!-- Member Multi-Week Forecast Load Grid -->
            <div class="panel" style="overflow:hidden;">
              <div class="panel-head">
                <div>
                  <h3 style="font-size:14.5px;font-weight:700;">Per-Member 5-Week Planned Load Forecast</h3>
                  <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">Spot upcoming member overload weeks early and rebalance multi-project allocations</p>
                </div>
              </div>
              <div class="table-wrap">
                <table class="ax-table">
                  <thead>
                    <tr>
                      <th style="min-width:200px;">Team Member</th>
                      ${forecastWeeks.map((fw) => `<th class="num-right mono nowrap">${esc(fw.label)}</th>`).join("")}
                    </tr>
                  </thead>
                  <tbody>
                    ${scopedTeam.map((m) => `
                      <tr>
                        <td>
                          <div style="display:flex;align-items:center;gap:9px;">
                            <span class="avatar" style="width:26px;height:26px;font-size:10px;background:${esc(m.avatar_bg)};">${esc(m.initials)}</span>
                            <span style="font-size:12.5px;font-weight:600;">${esc(m.name)}</span>
                          </div>
                        </td>
                        ${forecastWeeks.map((fw) => {
                          const ml = (fw.member_loads || []).find((x) => x.member_id === m.id);
                          if (!ml) return `<td class="cap-heat-cell mono">&mdash;</td>`;
                          const cls = ml.util_pct > 100 ? "cap-heat-over" : (ml.util_pct >= 75 ? "cap-heat-ok" : "cap-heat-low");
                          return `
                            <td class="cap-heat-cell mono ${cls}">
                              <div style="font-size:12px;">${ml.planned_hours.toFixed(1)}h</div>
                              <div style="font-size:10.5px;opacity:0.85;">${ml.util_pct}% of ${ml.capacity_hours.toFixed(0)}h</div>
                            </td>
                          `;
                        }).join("")}
                      </tr>
                    `).join("")}
                  </tbody>
                </table>
              </div>
            </div>
          </section>
        ` : ""}
      </div>
    `;
  }

  function renderTimesheetsView(ws) {
    const isAdmin = ws.currentUser.role_type === "admin";
    const projectMap = new Map(ws.projects.map((p) => [p.id, p]));
    const memberMap = new Map(ws.team.map((m) => [m.id, m]));
    const taskMap = new Map(ws.tasks.map((t) => [t.id, t]));
    const defaultProj = state.selectedProjectId !== "all" ? state.selectedProjectId : (ws.projects[0] ? ws.projects[0].id : "");
    const tProj = state.timerProjectId || defaultProj;
    const filtered = ws.timesheets.filter((ts) => {
      if (state.selectedProjectId !== "all" && ts.project_id !== state.selectedProjectId) return false;
      if (state.tsFilter !== "all" && ts.status !== state.tsFilter) return false;
      return true;
    });
    const matrixProjs = state.selectedProjectId === "all" ? ws.projects : ws.projects.filter((p) => p.id === state.selectedProjectId);
    const totalH = filtered.reduce((a, b) => a + b.hours, 0);
    const billH = filtered.filter((x) => x.billable).reduce((a, b) => a + b.hours, 0);

    return `
      <div class="stack-24">
        <div class="panel panel-pad" style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:13px 20px;">
          <div style="font-size:12.5px;color:var(--ax-muted);">
            <strong style="color:var(--ax-orange);">Source of Actual Hours</strong> &middot; Entries logged here record actual work delivered and are compared against planned allocations in Capacity Planning without mixing the two values.
          </div>
          <button type="button" class="btn btn-ghost" style="padding:6px 11px;font-size:12px;" data-nav="capacity">Compare in Capacity Planning &rarr;</button>
        </div>
        <div class="grid-12">
          <div class="panel panel-pad col-5" style="display:flex;flex-direction:column;justify-content:space-between;gap:14px;">
            <div>
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <h2 style="font-size:15.5px;font-weight:700;">Live Work Timer</h2>
                <span class="mono" style="font-size:12px;color:var(--ax-subtle);">${state.timerRunning ? "Recording" : state.timerSeconds > 0 ? "Paused" : "Ready"}</span>
              </div>
              <div style="margin-top:14px;padding:14px 18px;background:var(--ax-canvas);border:1px solid var(--ax-divider);border-radius:10px;display:flex;align-items:center;justify-content:space-between;gap:12px;">
                <span id="live-stopwatch" class="mono" style="font-size:28px;font-weight:700;">${formatTimer(state.timerSeconds)}</span>
                <div style="display:flex;gap:8px;">
                  <button id="btn-timer-toggle" type="button" class="btn ${state.timerRunning ? "btn-orange" : "btn-primary"}">${state.timerRunning ? "Pause" : "Start"}</button>
                  <button id="btn-timer-reset" type="button" class="btn btn-ghost">Reset</button>
                </div>
              </div>
              <div style="margin-top:12px;display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <select id="timer-proj" class="select" style="font-size:12.5px;">
                  ${ws.projects.map((p) => `<option value="${esc(p.id)}" ${tProj === p.id ? "selected" : ""}>${esc(p.code)} &middot; ${esc(p.name)}</option>`).join("")}
                </select>
                <select id="timer-task" class="select" style="font-size:12.5px;">
                  <option value="">General project work</option>
                  ${ws.tasks.filter((t) => t.project_id === tProj).map((t) => `<option value="${esc(t.id)}" ${state.timerTaskId === t.id ? "selected" : ""}>${esc(t.title)}</option>`).join("")}
                </select>
              </div>
              <div style="margin-top:8px;display:flex;gap:8px;">
                ${isAdmin ? `
                  <select id="timer-member" class="select" style="width:165px;font-size:12.5px;">
                    ${ws.team.map((m) => `<option value="${esc(m.id)}" ${(state.timerMemberId || ws.currentUser.id) === m.id ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
                  </select>
                ` : `<div style="padding:9px 12px;font-size:12.5px;background:#F3F0ED;border:1px solid var(--ax-border);border-radius:8px;color:var(--ax-muted);white-space:nowrap;">${esc(ws.currentUser.name)}</div>`}
                <input id="timer-note" class="input" style="font-size:12.5px;" value="${esc(state.timerNote)}" placeholder="Session notes..." />
              </div>
            </div>
            <button id="btn-timer-log" type="button" class="btn btn-dark" ${state.timerSeconds === 0 ? "disabled" : ""} style="width:100%;padding:10px;">
              Log Session to Timesheet (min 0.25h)
            </button>
          </div>

          <form id="ts-manual-form" class="panel panel-pad col-7" style="display:flex;flex-direction:column;justify-content:space-between;gap:14px;">
            <div>
              <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px;">
                <div>
                  <h2 style="font-size:15.5px;font-weight:700;">Log Timesheet Entry</h2>
                  <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">Hours automatically sync to task effort totals in Python SQLite</p>
                </div>
                <button id="btn-export-csv" type="button" class="btn btn-ghost">Export CSV</button>
              </div>
              <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;">
                <div>
                  <label class="label">Project</label>
                  <select id="ts-proj" class="select" style="font-size:13px;">
                    ${ws.projects.map((p) => `<option value="${esc(p.id)}" ${defaultProj === p.id ? "selected" : ""}>${esc(p.code)} &middot; ${esc(p.name)}</option>`).join("")}
                  </select>
                </div>
                <div>
                  <label class="label">Task (optional)</label>
                  <select id="ts-task" class="select" style="font-size:13px;">
                    <option value="">General project work</option>
                    ${ws.tasks.map((t) => `<option value="${esc(t.id)}">${esc(t.title)}</option>`).join("")}
                  </select>
                </div>
                <div>
                  <label class="label">Team Member</label>
                  ${isAdmin ? `
                    <select id="ts-member" class="select" style="font-size:13px;">
                      ${ws.team.map((m) => `<option value="${esc(m.id)}" ${ws.currentUser.id === m.id ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
                    </select>
                  ` : `<div style="padding:9px 12px;font-size:13px;background:#F3F0ED;border:1px solid var(--ax-border);border-radius:8px;color:var(--ax-muted);">${esc(ws.currentUser.name)}</div>`}
                </div>
              </div>
              <div style="display:grid;grid-template-columns:150px 100px 1fr;gap:10px;margin-top:10px;">
                <div>
                  <label class="label">Work Date</label>
                  <input id="ts-date" class="input mono" type="date" value="${esc(getTodayStr())}" />
                </div>
                <div>
                  <label class="label">Hours</label>
                  <input id="ts-hours" class="input mono" type="number" step="0.25" min="0.25" max="24" value="2.0" />
                </div>
                <div>
                  <label class="label">Work Description</label>
                  <input id="ts-notes" class="input" type="text" placeholder="What did you deliver during this block?" />
                </div>
              </div>
            </div>
            <div style="padding-top:12px;border-top:1px solid var(--ax-divider);display:flex;align-items:center;justify-content:space-between;gap:12px;">
              <label style="display:inline-flex;align-items:center;gap:8px;font-size:12.5px;color:var(--ax-muted);cursor:pointer;">
                <input id="ts-billable" type="checkbox" checked style="accent-color:var(--ax-maroon);" /> Billable client hours
              </label>
              <button class="btn btn-primary" type="submit">+ Save Entry</button>
            </div>
          </form>
        </div>

        ${(() => {
          const weekDates = getWeekDates(ws);
          const wkRange = weekDates.length ? (weekDates[0].label + " – " + weekDates[weekDates.length - 1].label) : "Current Week";
          return `
        <div class="panel" style="overflow:hidden;">
          <div class="panel-head">
            <h2 style="font-size:15.5px;font-weight:700;">Weekly Allocation Matrix (${esc(wkRange)})</h2>
            <span class="mono" style="font-size:12px;color:var(--ax-muted);">Total ${totalH.toFixed(1)}h &middot; Billable ${billH.toFixed(1)}h</span>
          </div>
          <div class="table-wrap">
            <table class="ax-table">
              <thead>
                <tr>
                  <th>Project</th>
                  ${weekDates.map((d) => `<th class="num-right mono">${esc(d.label)}</th>`).join("")}
                  <th class="num-right">Week Total</th>
                </tr>
              </thead>
              <tbody>
                ${matrixProjs.map((p) => {
                  const per = weekDates.map((d) => ws.timesheets.filter((ts) => ts.project_id === p.id && ts.work_date === d.date && ts.status !== "draft" && ts.status !== "returned").reduce((a, b) => a + b.hours, 0));
                  const sum = per.reduce((a, b) => a + b, 0);
                  return `
                    <tr>
                      <td style="font-weight:600;white-space:nowrap;"><span class="mono" style="font-size:12px;color:var(--ax-subtle);margin-right:6px;">${esc(p.code)}</span>${esc(p.name)}</td>
                      ${per.map((v) => `<td class="num-right mono" style="font-size:12px;color:${v > 0 ? "var(--ax-charcoal)" : "#C7C0B9"};">${v > 0 ? v.toFixed(1) + "h" : "&mdash;"}</td>`).join("")}
                      <td class="num-right mono" style="font-size:12.5px;font-weight:700;color:var(--ax-maroon);">${sum.toFixed(1)}h</td>
                    </tr>
                  `;
                }).join("")}
              </tbody>
            </table>
          </div>
        </div>`;
        })()}

        <div class="panel" style="overflow:hidden;">
          <div class="panel-head">
            <h2 style="font-size:15.5px;font-weight:700;">Timesheet Ledger</h2>
            <div class="seg-group">
              ${["all", "draft", "submitted", "approved", "returned"].map((st) => `
                <button type="button" class="seg-btn ${state.tsFilter === st ? "active" : ""}" data-ts-filter="${st}">${st.charAt(0).toUpperCase() + st.slice(1)}</button>
              `).join("")}
            </div>
          </div>
          <div class="table-wrap">
            <table class="ax-table">
              <thead>
                <tr><th>Date</th><th>Member</th><th>Project &amp; Notes</th><th>Billing</th><th>Status</th><th class="num-right">Hours</th><th class="num-right">Actions</th></tr>
              </thead>
              <tbody>
                ${filtered.length === 0 ? `<tr><td colspan="7" style="text-align:center;padding:34px;color:var(--ax-subtle);">No timesheet entries match the current filter.</td></tr>` : filtered.map((e) => {
                  const m = memberMap.get(e.member_id);
                  const p = projectMap.get(e.project_id);
                  const t = e.task_id ? taskMap.get(e.task_id) : null;
                  const canApprove = window.AxitexEnterprise ? window.AxitexEnterprise.can(ws, "timesheet.approve", e.project_id) : isAdmin;
                  const stCol = e.status === "approved" ? "color:var(--ax-green);" : e.status === "returned" ? "color:var(--ax-red);" : e.status === "submitted" ? "color:var(--ax-orange);" : "color:var(--ax-subtle);";
                  return `
                    <tr>
                      <td class="mono" style="font-size:12px;color:var(--ax-muted);white-space:nowrap;">${esc(e.work_date)}</td>
                      <td style="font-size:12.5px;font-weight:600;white-space:nowrap;">${esc(m ? m.name : "")}</td>
                      <td>
                        <div style="font-size:12.5px;font-weight:600;">${esc(p ? p.code : "")} &middot; ${esc(t ? t.title : (p ? p.name : ""))}</div>
                        ${e.notes ? `<div style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">${esc(e.notes)}</div>` : ""}
                        ${e.reviewer_note ? `<div style="font-size:11.5px;color:var(--ax-red);margin-top:2px;">Reviewer note: ${esc(e.reviewer_note)}</div>` : ""}
                      </td>
                      <td style="font-size:12px;color:var(--ax-muted);">${e.billable ? "Billable" : "Internal"}</td>
                      <td style="font-size:12px;font-weight:600;${stCol}">${esc(e.status.charAt(0).toUpperCase() + e.status.slice(1))}</td>
                      <td class="num-right mono" style="font-size:12.5px;font-weight:700;">${Number(e.hours).toFixed(2)}h</td>
                      <td class="num-right" style="white-space:nowrap;">
                        ${e.status === "draft" || e.status === "returned" || (canApprove && e.status === "submitted") ? `
                          <button type="button" class="btn-icon" data-ts-advance="${esc(e.id)}" data-ts-next="${(e.status === "draft" || e.status === "returned") ? "submitted" : "approved"}" title="${(e.status === "draft" || e.status === "returned") ? "Submit" : "Approve"}" style="color:var(--ax-green);font-weight:700;">&#10003;</button>
                        ` : ""}
                        ${canApprove && e.status === "submitted" ? `
                          <button type="button" class="btn-icon" data-ts-return="${esc(e.id)}" title="Return for revision" style="color:var(--ax-orange-dark);font-weight:700;">&#8617;</button>
                        ` : ""}
                        ${canApprove || e.status !== "approved" ? `
                          <button type="button" class="btn-icon" data-ts-del="${esc(e.id)}" title="Delete" style="color:var(--ax-red);">&times;</button>
                        ` : ""}
                      </td>
                    </tr>
                  `;
                }).join("")}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    `;
  }

  function renderTeamView(ws) {
    const isAdmin = ws.currentUser.role_type === "admin";
    const memberMap = new Map(ws.team.map((m) => [m.id, m]));
    const taskMap = new Map(ws.tasks.map((t) => [t.id, t]));
    const nowUtcH = new Date().getUTCHours();
    const activeCh = state.channelProjectId && ws.projects.some((p) => p.id === state.channelProjectId)
      ? state.channelProjectId
      : (ws.projects[0] ? ws.projects[0].id : "");
    const chProj = ws.projects.find((p) => p.id === activeCh);
    const chMsgs = ws.discussions.filter((d) => d.project_id === activeCh);
    const chTasks = ws.tasks.filter((t) => t.project_id === activeCh);

    return `
      <div class="stack-24">
        <div class="panel" style="overflow:hidden;">
          <div class="panel-head">
            <div>
              <h2 style="font-size:15.5px;font-weight:700;">Axitex Team Directory &amp; Working Hours Overlap</h2>
              <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">24-hour UTC strip highlighting core hours (09:00&ndash;18:00 local) across your delivery team</p>
            </div>
            <span class="mono" style="font-size:12px;color:var(--ax-muted);">UTC ${String(nowUtcH).padStart(2, "0")}:${String(new Date().getUTCMinutes()).padStart(2, "0")}</span>
          </div>
          <div>
            ${ws.team.map((m) => {
              const loc = getLocalTime(m.timezone);
              const activeCount = ws.tasks.filter((t) => t.assignee_id === m.id && t.status !== "completed").length;
              const hrs = ws.timesheets.filter((ts) => ts.member_id === m.id).reduce((a, b) => a + b.hours, 0);
              const canEdit = isAdmin || m.id === ws.currentUser.id;
              return `
                <div style="padding:15px 24px;border-bottom:1px solid var(--ax-divider);display:grid;grid-template-columns:minmax(220px,1.2fr) minmax(240px,1.4fr) minmax(180px,0.9fr);gap:16px;align-items:center;">
                  <div style="display:flex;align-items:center;gap:12px;min-width:0;">
                    <span class="avatar" style="width:36px;height:36px;font-size:12px;background:${esc(m.avatar_bg)};">${esc(m.initials)}</span>
                    <div class="truncate">
                      <div style="font-size:13.5px;font-weight:600;">${esc(m.name)} ${m.role_type === "admin" ? `<span style="font-size:11px;color:var(--ax-maroon);">&middot; Admin</span>` : ""}</div>
                      <div class="truncate" style="font-size:12px;color:var(--ax-subtle);">${esc(m.role)} &middot; ${esc(m.location)}</div>
                    </div>
                  </div>
                  <div>
                    <div style="display:flex;justify-content:space-between;font-size:11.5px;margin-bottom:5px;">
                      <span class="mono" style="font-weight:600;">${esc(loc.time)}</span>
                      <span class="mono" style="color:var(--ax-subtle);">UTC+${m.utc_offset} &middot; ${loc.hr >= 9 && loc.hr < 18 ? "In Core Hours" : "Outside Core"}</span>
                    </div>
                    <div class="overlap-grid">
                      ${Array.from({ length: 24 }).map((_, h) => {
                        const mh = (h + Math.round(m.utc_offset) + 24) % 24;
                        const bg = h === nowUtcH ? "var(--ax-orange)" : (mh >= 9 && mh < 18 ? "rgba(139,30,32,0.72)" : "#EFECE9");
                        return `<div style="background:${bg};border-radius:1px;"></div>`;
                      }).join("")}
                    </div>
                  </div>
                  <div style="display:flex;align-items:center;justify-content:flex-end;gap:12px;">
                    <div class="mono" style="text-align:right;font-size:11.5px;color:var(--ax-muted);">
                      <div>${activeCount} active</div>
                      <div style="color:var(--ax-faint);">${hrs.toFixed(1)}h</div>
                    </div>
                    <select class="select" data-avail-member="${esc(m.id)}" ${canEdit ? "" : "disabled"} style="width:130px;font-size:12px;padding:6px 8px;">
                      ${AVAILABILITY_OPTIONS.map((o) => `<option value="${esc(o)}" ${m.availability === o ? "selected" : ""}>${esc(o)}</option>`).join("")}
                    </select>
                  </div>
                </div>
              `;
            }).join("")}
          </div>
        </div>

        <div class="grid-12">
          <div class="panel col-4" style="overflow:hidden;">
            <div class="panel-head"><span style="font-size:13px;font-weight:700;color:var(--ax-muted);">Project Handoff Channels</span></div>
            ${ws.projects.map((p) => {
              const cnt = ws.discussions.filter((d) => d.project_id === p.id).length;
              const sel = activeCh === p.id;
              return `
                <button type="button" data-ch-proj="${esc(p.id)}" style="width:100%;text-align:left;padding:13px 18px;border:none;border-bottom:1px solid var(--ax-divider);background:${sel ? "var(--ax-maroon-soft)" : "#fff"};display:flex;justify-content:space-between;align-items:center;gap:10px;cursor:pointer;">
                  <div class="truncate">
                    <div class="truncate" style="font-size:13.5px;font-weight:600;color:${sel ? "var(--ax-maroon)" : "var(--ax-charcoal)"};">${esc(p.name)}</div>
                    <div style="font-size:11.5px;color:var(--ax-subtle);margin-top:2px;">${esc(p.code)} &middot; ${esc(p.client)}</div>
                  </div>
                  <span class="mono" style="font-size:12px;color:var(--ax-subtle);">${cnt}</span>
                </button>
              `;
            }).join("")}
          </div>

          <div class="panel col-8" style="display:flex;flex-direction:column;">
            <div class="panel-head">
              <div>
                <h3 style="font-size:15.5px;font-weight:700;">${esc(chProj ? chProj.name : "Channel")}</h3>
                <p style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">Project handoff updates persisted in Python SQLite</p>
              </div>
            </div>
            <div style="padding:20px 24px;max-height:360px;overflow-y:auto;display:flex;flex-direction:column;gap:16px;">
              ${chMsgs.length === 0 ? `<div style="text-align:center;padding:30px;color:var(--ax-subtle);font-size:13px;">No updates yet in this channel.</div>` : chMsgs.map((d) => {
                const au = memberMap.get(d.author_id);
                const lt = d.linked_task_id ? taskMap.get(d.linked_task_id) : null;
                const eodDisplayDate = d.eod_date
                  ? new Date(d.eod_date + "T00:00:00").toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short", year: "numeric" })
                  : "";
                return `
                  <div style="display:flex;gap:12px;padding-bottom:14px;border-bottom:1px solid #F3F0ED;">
                    <span class="avatar" style="width:32px;height:32px;font-size:11px;background:${esc(au ? au.avatar_bg : "#57534E")};">${esc(au ? au.initials : "?")}</span>
                    <div style="flex:1;min-width:0;">
                      <div style="font-size:12px;">
                        <strong>${esc(au ? au.name : "")}</strong>
                        <span style="color:var(--ax-faint);"> &middot; ${esc(au ? au.location : "")} &middot; </span>
                        <span class="mono" style="color:var(--ax-faint);">${esc(d.created_at.replace("T", " ").slice(5, 16))} UTC</span>
                      </div>
                      ${d.eod_date ? `<span class="eod-badge">${esc(eodDisplayDate)}</span>` : ""}
                      <p style="font-size:13.5px;color:#2B2826;margin-top:5px;line-height:1.5;${d.eod_date ? "white-space:pre-wrap;" : ""}">${esc(d.message)}</p>
                      ${lt ? `<div style="font-size:12px;color:var(--ax-maroon);margin-top:6px;">Referenced task: <strong>${esc(lt.title)}</strong> (${lt.progress}%)</div>` : ""}
                    </div>
                  </div>
                `;
              }).join("")}
            </div>
            <form id="channel-form" data-ch-id="${esc(activeCh)}" style="padding:14px 20px;border-top:1px solid var(--ax-border);background:rgba(250,249,248,0.65);display:flex;flex-direction:column;gap:10px;">
              <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;">
                <span style="padding:6px 10px;background:#fff;border:1px solid var(--ax-border);border-radius:6px;font-size:12px;color:var(--ax-muted);">Posting as <strong style="color:var(--ax-charcoal);">${esc(ws.currentUser.name)}</strong></span>
                <select id="ch-link-task" class="select" style="width:auto;max-width:260px;font-size:12px;padding:6px 10px;">
                  <option value="">Link a task (optional)</option>
                  ${chTasks.map((t) => `<option value="${esc(t.id)}">${esc(t.title)}</option>`).join("")}
                </select>
              </div>
              <div style="display:flex;gap:8px;">
                <input id="ch-msg-input" class="input" type="text" required placeholder="Share a handoff update or blocker with the team..." />
                <button class="btn btn-primary" type="submit">Post Update</button>
              </div>
            </form>
          </div>
        </div>
      </div>
    `;
  }

  function renderAiInner(ws, isDrawer) {
    const projectMap = new Map(ws.projects.map((p) => [p.id, p]));
    const memberMap = new Map(ws.team.map((m) => [m.id, m]));
    return `
      <div class="ai-chat-layout ${state.aiHistoryOpen ? "history-open" : ""}">
        ${state.aiHistoryOpen ? `
          <aside class="ai-history">
            <div class="ai-history-head">
              <strong>History</strong>
              <button type="button" class="btn btn-ghost" data-ai-new ${state.aiLoading ? "disabled" : ""}>+ New chat</button>
            </div>
            <div class="ai-history-list">
              ${state.aiChats.length ? state.aiChats.map((chat) => `
                <button type="button" class="ai-history-item ${chat.id === state.aiActiveChatId ? "active" : ""}" data-ai-chat="${esc(chat.id)}" ${state.aiLoading ? "disabled" : ""}>
                  <span>${esc(chat.title)}</span>
                  <small>${esc(new Date(chat.updatedAt).toLocaleDateString([], { day: "2-digit", month: "short" }))}</small>
                </button>
              `).join("") : `<div class="ai-history-empty">Your conversations will appear here.</div>`}
            </div>
          </aside>
        ` : ""}
        <div class="ai-chat-main">
          <div class="panel-head ai-chat-head">
            <div style="display:flex;align-items:center;gap:12px;min-width:0;">
              <img src="${LOGO_URL}" alt="Estimate Ai" referrerpolicy="no-referrer" style="width:32px;height:32px;object-fit:contain;" />
              <div class="truncate">
                <h2 style="font-size:15.5px;font-weight:700;">Estimate Ai Co-Planner</h2>
                <p style="font-size:11.5px;color:var(--ax-subtle);">Connected to your live Python SQLite projects &amp; Gantt schedules</p>
              </div>
            </div>
            <div class="ai-chat-head-actions">
              <button type="button" class="btn btn-ghost ai-history-toggle" data-ai-history aria-expanded="${state.aiHistoryOpen ? "true" : "false"}">History</button>
              <button type="button" class="btn btn-ghost ai-new-chat" data-ai-new ${state.aiLoading ? "disabled" : ""}>New chat</button>
              ${isDrawer ? `<button id="btn-close-ai-drawer" type="button" class="btn-icon" style="font-size:18px;">&times;</button>` : ""}
            </div>
          </div>
          <div id="ai-stream" class="ai-stream">
            ${state.aiMessages.length === 0 ? `
              <div class="ai-welcome">
                <div class="ai-welcome-intro">
                  <h3><span aria-hidden="true">✦</span> ${new Date().getHours() < 12 ? "Good morning!" : new Date().getHours() < 17 ? "Good afternoon!" : "Good evening!"}</h3>
                  <p>What would you like to plan today?</p>
                </div>
                <div class="ai-welcome-tiles">
                  ${STARTER_PROMPTS.map((sp) => `
                    <button type="button" class="ai-welcome-tile" data-ai-starter="${esc(sp.prompt)}">
                      <span class="ai-tile-icon" aria-hidden="true">${AI_STARTER_ICONS[sp.icon]}</span>
                      <strong>${esc(sp.title)}</strong>
                      <span>${esc(sp.subtitle)}</span>
                    </button>
                  `).join("")}
                </div>
              </div>
            ` : ""}
            ${state.aiMessages.map((m) => `
              <div style="display:flex;flex-direction:column;align-items:${m.role === "user" ? "flex-end" : "flex-start"};gap:6px;">
                <span class="mono" style="font-size:10.5px;color:var(--ax-faint);">${m.role === "user" ? "You" : "Estimate Ai"} &middot; ${esc(m.timestamp)}</span>
                <div class="ai-bubble ${m.role}">
                  ${esc(m.content)}
                  ${m.highlights && m.highlights.length ? `
                    <div style="margin-top:10px;padding-top:10px;border-top:1px solid var(--ax-border);font-size:12px;">
                      <div style="font-weight:700;color:var(--ax-maroon);margin-bottom:4px;">Key Takeaways</div>
                      ${m.highlights.map((h) => `<div style="color:var(--ax-muted);margin-top:2px;">&mdash; ${esc(h)}</div>`).join("")}
                    </div>
                  ` : ""}
                </div>
                ${m.role === "assistant" && m.options && m.options.length ? `
                  <div class="ai-answer-options" aria-label="Suggested questions">
                    ${m.options.map((o) => `<button type="button" class="ai-answer-option" data-ai-starter="${esc(o.prompt)}">${esc(o.label)}</button>`).join("")}
                  </div>
                ` : ""}
                ${m.suggestedTasks && m.suggestedTasks.length ? `
                  <div style="width:100%;max-width:88%;display:flex;flex-direction:column;gap:8px;margin-top:4px;">
                    <div style="font-size:11.5px;font-weight:700;color:var(--ax-muted);">Suggested Actions (Add directly to Board &amp; Gantt)</div>
                    ${m.suggestedTasks.map((st, idx) => {
                      const key = m.id + "-" + idx;
                      const added = state.addedAiKeys.has(key);
                      const proj = projectMap.get(st.project_id);
                      const mem = memberMap.get(st.assignee_id);
                      return `
                        <div style="padding:10px 12px;background:#fff;border:1px solid var(--ax-border);border-radius:8px;display:flex;align-items:center;justify-content:space-between;gap:10px;">
                          <div class="truncate">
                            <div class="truncate" style="font-size:13px;font-weight:600;">${esc(st.title)}</div>
                            <div class="mono" style="font-size:11px;color:var(--ax-subtle);margin-top:2px;">${esc(proj ? proj.code : st.project_id)} &middot; ${esc(mem ? mem.name : "Team")} &middot; ${st.estimated_hours || 8}h &middot; Due ${esc(st.due_date || addDays(getTodayStr(), 7))}</div>
                          </div>
                          <button type="button" class="btn ${added ? "btn-ghost" : "btn-orange"}" data-accept-ai="${esc(m.id)}" data-accept-idx="${idx}" ${added ? "disabled" : ""} style="padding:6px 11px;font-size:11.5px;">
                            ${added ? "Added" : "+ Add to Board"}
                          </button>
                        </div>
                      `;
                    }).join("")}
                  </div>
                ` : ""}
              </div>
            `).join("")}
            ${state.aiLoading ? `<div class="ai-loading-label">Estimate Ai is reviewing your live Python workspace...</div>` : ""}
            ${state.aiError ? `<div class="alert-err">${esc(state.aiError)}</div>` : ""}
          </div>
          <form class="ai-chat-form">
            <input class="input ai-chat-input" type="text" required placeholder="Ask Estimate Ai about priorities, deadlines, or team plans..." />
            <button class="btn btn-primary" type="submit" ${state.aiLoading ? "disabled" : ""}>Send</button>
          </form>
        </div>
      </div>
    `;
  }

  function renderAdminView(ws) {
    if (window.AxitexEnterprise) {
      return window.AxitexEnterprise.renderAdminConsole(entCtx(), ws);
    }
    return `<div class="panel panel-pad">Admin console unavailable.</div>`;
  }

  function renderModals(ws) {
    let html = "";
    const isAdmin = ws.currentUser.role_type === "admin";
    const Ent = window.AxitexEnterprise;
    if (state.taskModal) {
      if (Ent) {
        html += Ent.renderTaskModal(entCtx(), ws);
      }
    }
    if (Ent) {
      html += Ent.renderNewWorkspaceModal(entCtx());
    }

    if (state.projectWizard && isAdmin) {
      const wiz = state.projectWizard;
      const d = wiz.draft || {};
      const cp = wiz.createdProject;
      const isStep3 = wiz.step === 3 && cp;

      const stepperHtml = `
        <div class="stepper">
          <span class="step-item ${wiz.step === 1 ? "active" : "done"}"><span class="mono">01</span> Core Scope &amp; Schedule</span>
          <span style="color:#D6D1CC;">/</span>
          <span class="step-item ${wiz.step === 2 ? "active" : (wiz.step > 2 ? "done" : "")}"><span class="mono">02</span> Effort, Financial Budget &amp; Team</span>
          <span style="color:#D6D1CC;">/</span>
          <span class="step-item ${wiz.step === 3 ? "active" : ""}"><span class="mono">03</span> Milestones &amp; Deliverables (Optional)</span>
        </div>
      `;

      let stepBody = "";
      if (wiz.step === 1) {
        stepBody = `
          <form id="proj-step1-form" style="padding:20px 24px;display:flex;flex-direction:column;gap:14px;">
            ${wiz.error ? `<div class="alert-err">${esc(wiz.error)}</div>` : ""}
            <div>
              <label class="label">Project Name</label>
              <input id="pm-name" class="input" required value="${esc(d.name || "")}" placeholder="e.g., Predictive Supply Chain Suite" />
            </div>
            <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;">
              <div>
                <label class="label">Client / Division</label>
                <input id="pm-client" class="input" value="${esc(d.client || "")}" placeholder="e.g., Meridian Logistics" />
              </div>
              <div>
                <label class="label">Project Manager (Lead)</label>
                <select id="pm-lead" class="select">
                  ${ws.team.map((m) => `<option value="${esc(m.id)}" ${(d.lead_id || ws.currentUser.id) === m.id ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
                </select>
              </div>
              <div>
                <label class="label">Timesheet Approver (Finance)</label>
                <select id="pm-approver" class="select">
                  <option value="">Default (Admin / Lead)</option>
                  ${ws.team.map((m) => `<option value="${esc(m.id)}" ${d.approver_id === m.id ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
                </select>
              </div>
            </div>
            <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;">
              <div>
                <label class="label">Start Date</label>
                <input id="pm-start" class="input mono" type="date" required value="${esc(d.start_date || getTodayStr())}" />
              </div>
              <div>
                <label class="label">Target End Date</label>
                <input id="pm-end" class="input mono" type="date" required value="${esc(d.end_date || addDays(getTodayStr(), 27))}" />
              </div>
              <div>
                <label class="label">Theme Color</label>
                <select id="pm-color" class="select">
                  <option value="#8B1E20" ${d.color === "#8B1E20" ? "selected" : ""}>Axitex Maroon</option>
                  <option value="#E66A1F" ${d.color === "#E66A1F" ? "selected" : ""}>Axitex Orange</option>
                  <option value="#6D1517" ${d.color === "#6D1517" ? "selected" : ""}>Deep Burgundy</option>
                  <option value="#3C3C3C" ${d.color === "#3C3C3C" ? "selected" : ""}>Slate Charcoal</option>
                </select>
              </div>
            </div>
            <div>
              <label class="label">Project Objective</label>
              <textarea id="pm-desc" class="textarea" rows="2" placeholder="Key business objective and expected outcomes...">${esc(d.description || "")}</textarea>
            </div>
            <div style="padding-top:14px;border-top:1px solid var(--ax-divider);display:flex;justify-content:space-between;align-items:center;">
              <span style="font-size:11.5px;color:var(--ax-subtle);">Step 1 of 2 &middot; Next: effort hours, financial budget &amp; team</span>
              <div style="display:flex;gap:8px;">
                <button type="button" class="btn btn-ghost" id="btn-cancel-proj">Cancel</button>
                <button type="submit" class="btn btn-primary">Next: Effort &amp; Team &rarr;</button>
              </div>
            </div>
          </form>
        `;
      } else if (wiz.step === 2) {
        const chosenSet = new Set(d.member_ids || []);
        stepBody = `
          <form id="proj-step2-form" style="padding:20px 24px;display:flex;flex-direction:column;gap:15px;">
            ${wiz.error ? `<div class="alert-err">${esc(wiz.error)}</div>` : ""}
            <div class="formula-box" style="padding:10px 12px;">
              <strong>${esc(d.name)}</strong> &middot; ${esc(d.client || "Axitex Client")} &middot; <span class="mono">${esc(d.start_date)} &rarr; ${esc(d.end_date)}</span>
            </div>

            <!-- DASH-04: Strictly Separated Effort Hours vs Financial Budget -->
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;">
              <div>
                <label class="label">Estimated Project Effort (Hours)</label>
                <input id="pm-effort" class="input mono" type="number" min="1" max="100000" step="1" required value="${esc(d.estimated_effort_hours || 180)}" />
                <div style="font-size:11px;color:var(--ax-subtle);margin-top:4px;">Measured strictly in hours (h). Used for remaining &amp; forecast effort.</div>
              </div>
              <div>
                <label class="label">Financial Budget (Optional Monetary Amount)</label>
                <div style="display:grid;grid-template-columns:92px 1fr;gap:6px;">
                  <select id="pm-currency" class="select mono" aria-label="Currency Code">
                    ${CURRENCIES.map((c) => `<option value="${c}" ${(d.currency_code || "USD") === c ? "selected" : ""}>${c}</option>`).join("")}
                  </select>
                  <input id="pm-fin-budget" class="input mono" type="number" min="0" step="100" value="${esc(d.financial_budget)}" placeholder="e.g., 35000" />
                </div>
                <div style="font-size:11px;color:var(--ax-subtle);margin-top:4px;">Tracked in money separately from effort hours &mdash; never mixed.</div>
              </div>
            </div>

            <div>
              <label class="label">Assign Project Team Members</label>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                ${ws.team.map((m) => `
                  <label style="display:flex;align-items:center;gap:8px;padding:7px 9px;border:1px solid var(--ax-border);border-radius:8px;background:var(--ax-canvas);font-size:12px;">
                    <input type="checkbox" class="pm-mem-chk" value="${esc(m.id)}" ${m.role_type === "admin" || chosenSet.has(m.id) ? "checked" : ""} ${m.role_type === "admin" ? "disabled" : ""} style="accent-color:var(--ax-maroon);" />
                    <span class="truncate">${esc(m.name)}</span>
                  </label>
                `).join("")}
              </div>
            </div>

            <div style="padding-top:14px;border-top:1px solid var(--ax-divider);display:flex;justify-content:space-between;align-items:center;gap:8px;">
              <button type="button" class="btn btn-ghost" id="btn-proj-back">&larr; Back</button>
              <div style="display:flex;gap:8px;">
                <button type="button" class="btn btn-ghost" id="btn-cancel-proj">Cancel</button>
                <button type="submit" class="btn btn-primary" ${wiz.submitting ? "disabled" : ""}>${wiz.submitting ? "Creating..." : "Create Project"}</button>
              </div>
            </div>
          </form>
        `;
      } else if (isStep3) {
        const items = wiz.setupItems || [];
        stepBody = `
          <form id="proj-step3-form" style="padding:20px 24px;display:flex;flex-direction:column;gap:14px;">
            ${wiz.error ? `<div class="alert-err">${esc(wiz.error)}</div>` : ""}
            <div class="alert-ok">
              <strong>${esc(cp.code)} &middot; ${esc(cp.name)}</strong> is ready. Set up milestones now or skip to configure them later. Milestones are zero-duration target dates (<span class="mono">0h</span>) linked directly to Gantt; deliverables are scheduled tasks.
            </div>

            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <button type="button" class="btn btn-soft" id="btn-setup-add-mile" style="padding:6px 11px;font-size:12px;">+ Add Milestone (0h)</button>
                <button type="button" class="btn btn-ghost" id="btn-setup-add-deliv" style="padding:6px 11px;font-size:12px;">+ Add Deliverable (Task)</button>
              </div>
              <button type="button" class="btn btn-ghost" id="btn-setup-starter" style="padding:6px 11px;font-size:12px;">Load 3-Phase Starter Pack</button>
            </div>

            <div style="display:flex;flex-direction:column;gap:10px;max-height:360px;overflow-y:auto;padding-right:2px;">
              ${items.length === 0 ? `
                <div style="padding:26px;text-align:center;border:1px dashed var(--ax-border);border-radius:10px;color:var(--ax-subtle);font-size:12.5px;">
                  No milestones or deliverables queued yet. Click <strong>Load 3-Phase Starter Pack</strong> or add items above.
                </div>
              ` : items.map((it, idx) => {
                const isM = it.kind === "milestone";
                return `
                  <div class="setup-item-card" data-setup-idx="${idx}">
                    <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                      <div style="display:flex;align-items:center;gap:8px;">
                        <select class="select setup-kind" data-idx="${idx}" style="width:auto;padding:5px 8px;font-size:12px;font-weight:600;">
                          <option value="milestone" ${isM ? "selected" : ""}>&#9670; Milestone (0h target date)</option>
                          <option value="deliverable" ${!isM ? "selected" : ""}>Deliverable (Task)</option>
                        </select>
                        <input class="input setup-phase" data-idx="${idx}" value="${esc(it.phase || "")}" placeholder="Phase (e.g., Launch)" style="width:140px;padding:5px 8px;font-size:12px;" />
                      </div>
                      <button type="button" class="btn-icon setup-remove" data-idx="${idx}" title="Remove item" style="color:var(--ax-red);font-size:16px;">&times;</button>
                    </div>
                    <div style="display:grid;grid-template-columns:1fr 160px;gap:8px;">
                      <input class="input setup-title" data-idx="${idx}" required value="${esc(it.title || "")}" placeholder="${isM ? "Milestone name (e.g., UAT Sign-off)" : "Deliverable name (e.g., API Integration)"}" style="padding:6px 10px;font-size:12.5px;" />
                      <select class="select setup-assignee" data-idx="${idx}" style="padding:6px 8px;font-size:12px;">
                        ${ws.team.map((m) => `<option value="${esc(m.id)}" ${it.assignee_id === m.id ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
                      </select>
                    </div>
                    ${isM ? `
                      <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
                        <label style="display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--ax-muted);">
                          Target Date
                          <input class="input mono setup-target" data-idx="${idx}" type="date" required value="${esc(it.target_date || cp.start_date)}" style="width:155px;padding:5px 8px;font-size:12px;" />
                        </label>
                        <span class="mono" style="font-size:11.5px;color:var(--ax-orange-dark);font-weight:600;">Zero-duration event (0h)</span>
                      </div>
                    ` : `
                      <div style="display:grid;grid-template-columns:1fr 1fr 110px;gap:8px;">
                        <label style="font-size:11px;color:var(--ax-subtle);">Start Date<input class="input mono setup-start" data-idx="${idx}" type="date" required value="${esc(it.start_date || cp.start_date)}" style="padding:5px 8px;font-size:12px;margin-top:3px;" /></label>
                        <label style="font-size:11px;color:var(--ax-subtle);">Due Date<input class="input mono setup-due" data-idx="${idx}" type="date" required value="${esc(it.due_date || cp.end_date)}" style="padding:5px 8px;font-size:12px;margin-top:3px;" /></label>
                        <label style="font-size:11px;color:var(--ax-subtle);">Est. Effort (h)<input class="input mono setup-hours" data-idx="${idx}" type="number" min="0" max="5000" value="${esc(it.estimated_hours)}" style="padding:5px 8px;font-size:12px;margin-top:3px;" /></label>
                      </div>
                    `}
                  </div>
                `;
              }).join("")}
            </div>

            <div style="padding-top:14px;border-top:1px solid var(--ax-divider);display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn btn-ghost" id="btn-setup-skip">Skip for Now</button>
              <button type="submit" class="btn btn-primary" ${wiz.submitting || items.length === 0 ? "disabled" : ""}>${wiz.submitting ? "Linking to Gantt..." : "Save & Open in Gantt &rarr;"}</button>
            </div>
          </form>
        `;
      }

      html += `
        <div class="modal-backdrop" id="proj-modal-bg">
          <div class="modal-box ${isStep3 ? "wide" : ""}">
            <div class="panel-head">
              <h3 style="font-size:16px;font-weight:700;">${isStep3 ? "Set Up Milestones &amp; Deliverables" : "Plan New Project"}</h3>
              <button type="button" class="btn-icon" id="btn-close-proj-modal" style="font-size:18px;">&times;</button>
            </div>
            ${stepperHtml}
            ${stepBody}
          </div>
        </div>
      `;
    }

    if (state.allocationModal && ws.currentUser.role_type === "admin") {
      const am = state.allocationModal;
      const existing = am.allocation || null;
      const selMemberId = existing ? existing.member_id : (am.presetMemberId || (ws.team[1] ? ws.team[1].id : ws.currentUser.id));
      const selProjectId = existing ? existing.project_id : (am.presetProjectId || (state.selectedProjectId !== "all" ? state.selectedProjectId : (ws.projects[0] ? ws.projects[0].id : "")));
      const dailyVal = existing ? Number(existing.daily_hours) : 4.0;
      const startVal = existing ? existing.start_date : getTodayStr();
      const endVal = existing ? existing.end_date : addDays(getTodayStr(), 21);
      const wdSet = parseCapWorkDays(existing ? existing.work_days : "1,2,3,4,5");
      const dayLabels = [[1, "Mon"], [2, "Tue"], [3, "Wed"], [4, "Thu"], [5, "Fri"], [6, "Sat"], [7, "Sun"]];

      html += `
        <div class="modal-backdrop" id="alloc-modal-bg">
          <div class="modal-box">
            <div class="panel-head">
              <h2 style="font-size:15.5px;font-weight:700;">${existing ? "Edit Planned Resource Allocation" : "Allocate Employee to Project"}</h2>
              <button type="button" class="btn-icon" id="btn-close-alloc-modal">&times;</button>
            </div>
            <form id="alloc-modal-form" style="padding:20px;display:flex;flex-direction:column;gap:14px;">
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;">
                <div>
                  <label class="label">Employee</label>
                  <select id="am-member" class="select">
                    ${ws.team.map((m) => `<option value="${esc(m.id)}" ${selMemberId === m.id ? "selected" : ""}>${esc(m.name)} (${(Number(m.capacity_hours || 40) / 5).toFixed(1)}h/d cap)</option>`).join("")}
                  </select>
                </div>
                <div>
                  <label class="label">Project</label>
                  <select id="am-project" class="select">
                    ${ws.projects.map((p) => `<option value="${esc(p.id)}" ${selProjectId === p.id ? "selected" : ""}>${esc(p.code)} &middot; ${esc(p.name)}</option>`).join("")}
                  </select>
                </div>
              </div>

              <div id="am-load-preview" style="padding:11px 14px;border-radius:8px;background:var(--ax-canvas);border:1px solid var(--ax-border);font-size:12px;color:var(--ax-muted);"></div>

              <div style="display:grid;grid-template-columns:130px 1fr 1fr;gap:12px;">
                <div>
                  <label class="label">Planned Hours / Day</label>
                  <input id="am-hours" class="input mono" type="number" step="0.25" min="0.25" max="16" required value="${dailyVal}" />
                </div>
                <div>
                  <label class="label">Start Date</label>
                  <input id="am-start" class="input mono" type="date" required value="${esc(startVal)}" />
                </div>
                <div>
                  <label class="label">End Date</label>
                  <input id="am-end" class="input mono" type="date" required value="${esc(endVal)}" />
                </div>
              </div>

              <div>
                <label class="label">Active Workdays (Daily Workhour Counting)</label>
                <div class="workday-group">
                  ${dayLabels.map(([num, lbl]) => `
                    <label class="workday-chk">
                      <input type="checkbox" class="am-wd-chk" value="${num}" ${wdSet.has(num) ? "checked" : ""} /> ${lbl}
                    </label>
                  `).join("")}
                </div>
              </div>

              <div>
                <label class="label">Allocation Role / Focus</label>
                <input id="am-role" class="input" maxlength="80" value="${esc(existing ? existing.role_label : "")}" placeholder="e.g. Frontend Architecture, UAT Lead, API Delivery..." />
              </div>

              <div>
                <label class="label">Planning Notes</label>
                <textarea id="am-notes" class="textarea" rows="2" maxlength="300" placeholder="Optional scope notes (does not alter actual Timesheet logs)...">${esc(existing ? existing.notes : "")}</textarea>
              </div>

              <div style="padding-top:14px;border-top:1px solid var(--ax-divider);display:flex;justify-content:space-between;align-items:center;">
                ${existing ? `<button type="button" class="btn btn-ghost" id="btn-del-alloc-modal" style="color:var(--ax-red);">Remove</button>` : `<span></span>`}
                <div style="display:flex;gap:8px;">
                  <button type="button" class="btn btn-ghost" id="btn-cancel-alloc">Cancel</button>
                  <button type="submit" class="btn btn-primary">${existing ? "Save Allocation" : "Create Allocation"}</button>
                </div>
              </div>
            </form>
          </div>
        </div>
      `;
    }
    if (state.recoveryPhoneModal) {
      html += `
        <div class="modal-backdrop" id="recovery-phone-modal-bg">
          <div class="modal-box recovery-phone-modal">
            <div class="panel-head">
              <h2 style="font-size:15.5px;font-weight:700;">Recovery phone</h2>
              <button type="button" class="btn-icon" id="btn-close-recovery-phone" aria-label="Close">&times;</button>
            </div>
            <form id="recovery-phone-form" class="recovery-phone-form">
              <p style="font-size:12.5px;color:var(--ax-subtle);line-height:1.5;margin:0;">
                ${ws.currentUser.recovery_phone_verified
                  ? `Verified recovery number: <strong>${esc(ws.currentUser.recovery_phone_masked)}</strong>. Verify a new number to replace it.`
                  : "Add a mobile number and verify it by SMS. Only verified numbers can be used to reset your password."}
              </p>
              ${state.recoveryPhoneError ? `<div class="alert-err">${esc(state.recoveryPhoneError)}</div>` : ""}
              ${state.recoveryPhoneStep === "phone" ? `
                <div>
                  <label class="label" for="recovery-phone-input">Mobile number</label>
                  <input id="recovery-phone-input" class="input mono" type="tel" required autocomplete="tel" value="${esc(state.recoveryPhoneDraft)}" placeholder="+14155552671" />
                  <span style="display:block;margin-top:5px;font-size:11px;color:var(--ax-subtle);">Use international format with country code.</span>
                </div>
              ` : `
                <div>
                  <div class="recovery-phone-sent">Code sent to ${esc(state.recoveryPhoneDraft)}</div>
                  <label class="label" for="recovery-phone-code">Verification code</label>
                  <input id="recovery-phone-code" class="input mono" type="text" required inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{4,10}" maxlength="10" placeholder="Enter SMS code" />
                </div>
              `}
              <div class="recovery-phone-actions">
                <button type="button" class="btn btn-ghost" id="btn-cancel-recovery-phone">Cancel</button>
                <button type="submit" class="btn btn-primary" ${state.authBusy ? "disabled" : ""}>
                  ${state.authBusy ? "Please wait..." : (state.recoveryPhoneStep === "phone" ? "Send verification code" : "Verify phone")}
                </button>
              </div>
            </form>
          </div>
        </div>
      `;
    }
    return html;
  }

  function renderWorkspace(root) {
    const ws = state.workspace;
    if (state.loadingWorkspace && !ws) {
      root.innerHTML = `<div class="auth-wrap"><div style="font-size:14px;color:var(--ax-subtle);">Loading Axitex Python workspace...</div></div>`;
      return;
    }
    if (!ws) {
      root.innerHTML = `
        <div class="auth-wrap">
          <div class="panel panel-pad" style="text-align:center;max-width:420px;">
            <h2 style="font-size:16px;font-weight:700;">Unable to load workspace</h2>
            <p style="font-size:13px;color:var(--ax-subtle);margin-top:6px;">${esc(state.loadError || "Connection interrupted.")}</p>
            <button id="btn-retry-ws" class="btn btn-primary" type="button" style="margin-top:16px;">Retry</button>
          </div>
        </div>
      `;
      document.getElementById("btn-retry-ws").onclick = loadWorkspace;
      return;
    }

    const Ent = window.AxitexEnterprise;
    const isAdmin = ws.currentUser.role_type === "admin";
    const canAdminPanel = Ent ? (Ent.can(ws, "admin.manage_roles") || Ent.can(ws, "admin.manage_users") || Ent.can(ws, "workflow.manage") || Ent.can(ws, "workspace.manage")) : isAdmin;
    const canCreateProj = Ent ? Ent.can(ws, "project.create") : isAdmin;
    const canCreateTask = Ent ? Ent.can(ws, "task.create") : true;
    const navItems = [
      { key: "dashboard", label: "Dashboard" },
      { key: "board", label: "Kanban Board" },
      { key: "gantt", label: "Gantt Plan" },
      { key: "capacity", label: "Capacity Planning" },
      { key: "timesheets", label: "Timesheets" },
      { key: "team", label: "Global Team" },
      { key: "automations", label: "Automations" },
      { key: "integrations", label: "Integrations & Mail" },
      { key: "ai", label: "Estimate Ai" }
    ];
    if (canAdminPanel) navItems.push({ key: "admin", label: "Governance & Roles" });

    const activeNav = navItems.find((n) => n.key === state.activeView) || navItems[0];
    const selProj = state.selectedProjectId !== "all" ? ws.projects.find((p) => p.id === state.selectedProjectId) : null;

    let mainBody = "";
    if (state.activeView === "dashboard") mainBody = renderDashboardView(ws);
    else if (state.activeView === "board") mainBody = renderKanbanView(ws);
    else if (state.activeView === "gantt") mainBody = renderGanttView(ws);
    else if (state.activeView === "capacity") mainBody = renderCapacityView(ws);
    else if (state.activeView === "timesheets") mainBody = renderTimesheetsView(ws);
    else if (state.activeView === "team") mainBody = renderTeamView(ws);
    else if (state.activeView === "automations" && Ent) mainBody = Ent.renderAutomationsView(entCtx(), ws);
    else if (state.activeView === "integrations" && Ent) mainBody = Ent.renderIntegrationsView(entCtx(), ws);
    else if (state.activeView === "ai") mainBody = `<div class="panel ai-full">${renderAiInner(ws, false)}</div>`;
    else if (state.activeView === "admin" && canAdminPanel) mainBody = renderAdminView(ws);

    const workspacesList = ws.workspaces || [];
    const curWs = ws.currentWorkspace || { id: "ws-axitex", name: "Axitex Core" };
    const unreadCnt = ws.unreadNotificationCount || 0;

    root.innerHTML = `
      <div class="app-shell">
        <aside class="sidebar ${state.mobileMenuOpen ? "open" : ""}">
          <div class="sidebar-head">
            <button type="button" class="brand-btn" data-nav="dashboard">
              <img class="brand-logo" src="${LOGO_URL}" alt="Axitex Software Logo" referrerpolicy="no-referrer" />
              <div>
                <div class="brand-name">AXITEX</div>
                <div class="brand-sub">PROJECT HUB</div>
              </div>
            </button>
            <button type="button" id="btn-close-mobile-nav" class="btn-icon mobile-menu-btn" style="font-size:18px;">&times;</button>
          </div>

          <div class="ws-switcher">
            <div style="font-size:10.5px;font-weight:700;color:var(--ax-subtle);text-transform:uppercase;letter-spacing:0.05em;">Tenant Workspace</div>
            <div class="ws-select-row">
              <select id="ws-switcher-sel" class="select" style="padding:6px 8px;font-size:12px;font-weight:600;">
                ${workspacesList.length ? workspacesList.map((w) => `<option value="${esc(w.id)}" ${w.id === curWs.id ? "selected" : ""}>${esc(w.name)}</option>`).join("") : `<option value="${esc(curWs.id)}">${esc(curWs.name)}</option>`}
              </select>
              <button type="button" id="btn-side-new-ws" class="btn-icon" title="New workspace" style="font-weight:700;font-size:15px;">+</button>
            </div>
          </div>

          <nav class="nav-section">
            ${navItems.map((n) => `
              <button type="button" class="nav-btn ${state.activeView === n.key ? "active" : ""}" data-nav="${n.key}">
                <span>${esc(n.label)}</span>
              </button>
            `).join("")}
          </nav>

          <div class="proj-section">
            <div class="proj-header">
              <span>${isAdmin ? "All Projects" : "My Assigned Projects"}</span>
              ${canCreateProj ? `<button type="button" id="btn-side-new-proj" class="btn-icon" title="New project" style="font-weight:700;">+</button>` : ""}
            </div>
            <button type="button" class="proj-btn ${state.selectedProjectId === "all" ? "active" : ""}" data-select-proj="all">
              <span class="truncate">${isAdmin ? "All Projects" : "All Assigned"}</span>
              <span class="mono" style="font-size:11px;color:var(--ax-subtle);">${ws.tasks.length}</span>
            </button>
            ${ws.projects.map((p) => `
              <button type="button" class="proj-btn ${state.selectedProjectId === p.id ? "active" : ""}" data-select-proj="${esc(p.id)}">
                <span class="truncate" style="display:flex;align-items:center;gap:7px;">
                  <span style="width:8px;height:8px;border-radius:2px;background:${esc(p.color)};flex-shrink:0;"></span>
                  <span class="truncate">${esc(p.name)}</span>
                </span>
                <span class="mono" style="font-size:11px;color:var(--ax-subtle);">${p.progress}%</span>
              </button>
            `).join("")}
          </div>

          <div class="sidebar-foot">
            <div style="display:flex;align-items:center;gap:10px;min-width:0;">
              <span class="avatar" style="width:32px;height:32px;font-size:11px;background:${esc(ws.currentUser.avatar_bg)};">${esc(ws.currentUser.initials)}</span>
              <div class="truncate">
                <div class="truncate" style="font-size:12.5px;font-weight:700;">${esc(ws.currentUser.name)}</div>
                <div class="truncate" style="font-size:11px;color:var(--ax-subtle);">${esc(ws.currentUser.workspace_role || ws.currentUser.role)}</div>
              </div>
            </div>
            <button type="button" id="btn-manage-recovery-phone" class="btn btn-ghost sidebar-recovery-btn">
              ${ws.currentUser.recovery_phone_verified ? `Recovery phone ${esc(ws.currentUser.recovery_phone_masked)}` : "Set recovery phone"}
            </button>
            <button id="btn-signout" type="button" class="btn btn-ghost" style="width:100%;padding:6px 10px;font-size:12px;">Sign Out</button>
            <div class="mono" style="font-size:10.5px;color:var(--ax-faint);text-align:center;">${esc(ws.engine)}</div>
          </div>
        </aside>

        <div class="main-col">
          <header class="topbar">
            <div class="breadcrumb">
              <button id="btn-open-mobile-nav" type="button" class="btn-icon mobile-menu-btn" style="font-size:18px;">&#9776;</button>
              <span style="color:var(--ax-subtle);" class="nowrap">${esc(curWs.name)}</span>
              <span style="color:#D6D1CC;">/</span>
              <h1 style="font-size:14.5px;font-weight:700;" class="nowrap">${esc(activeNav.label)}</h1>
              ${selProj ? `<span style="color:#D6D1CC;">/</span><span class="truncate" style="color:var(--ax-maroon);font-weight:600;">${esc(selProj.name)}</span>` : ""}
            </div>
            <div class="topbar-actions">
              <button id="btn-open-notifs" type="button" class="notif-bell-btn" title="Notifications &amp; Push">
                <span>Alerts</span>
                ${unreadCnt > 0 ? `<span class="notif-badge mono">${unreadCnt}</span>` : ""}
              </button>
              ${state.activeView !== "ai" ? `<button id="btn-open-ai" type="button" class="btn btn-soft">Estimate Ai</button>` : ""}
              ${canCreateTask ? `<button id="btn-new-task" type="button" class="btn btn-primary">+ New Task</button>` : ""}
            </div>
          </header>

          <main class="viewport">${mainBody}</main>
        </div>
      </div>

      ${state.aiDrawerOpen && state.activeView !== "ai" ? `
        <div class="drawer-backdrop" id="ai-drawer-bg">
          <div class="drawer-panel">${renderAiInner(ws, true)}</div>
        </div>
      ` : ""}

      ${Ent ? Ent.renderNotificationsDrawer(entCtx(), ws) : ""}
      ${renderKpiDrawer(ws)}
      ${renderProjectDrawer(ws)}
      ${renderModals(ws)}
    `;

    bindWorkspaceEvents(root, ws);
  }

  function bindWorkspaceEvents(root, ws) {
    // Navigation & sidebar
    const manageRecoveryPhone = document.getElementById("btn-manage-recovery-phone");
    if (manageRecoveryPhone) manageRecoveryPhone.onclick = () => {
      state.recoveryPhoneModal = true;
      state.recoveryPhoneStep = "phone";
      state.recoveryPhoneDraft = "";
      state.recoveryPhoneError = null;
      render();
    };
    const closeRecoveryPhone = () => {
      state.recoveryPhoneModal = false;
      state.recoveryPhoneError = null;
      render();
    };
    const recoveryPhoneBg = document.getElementById("recovery-phone-modal-bg");
    if (recoveryPhoneBg) recoveryPhoneBg.onclick = (e) => {
      if (e.target === recoveryPhoneBg) closeRecoveryPhone();
    };
    const closeRecoveryPhoneBtn = document.getElementById("btn-close-recovery-phone");
    if (closeRecoveryPhoneBtn) closeRecoveryPhoneBtn.onclick = closeRecoveryPhone;
    const cancelRecoveryPhoneBtn = document.getElementById("btn-cancel-recovery-phone");
    if (cancelRecoveryPhoneBtn) cancelRecoveryPhoneBtn.onclick = closeRecoveryPhone;
    const recoveryPhoneForm = document.getElementById("recovery-phone-form");
    if (recoveryPhoneForm) recoveryPhoneForm.onsubmit = async (e) => {
      e.preventDefault();
      const step = state.recoveryPhoneStep;
      if (step === "phone") {
        state.recoveryPhoneDraft = document.getElementById("recovery-phone-input").value.trim();
      }
      const code = step === "verify" ? document.getElementById("recovery-phone-code").value.trim() : "";
      state.authBusy = true;
      state.recoveryPhoneError = null;
      render();
      try {
        if (step === "phone") {
          await apiFetch("/api/profile/recovery-phone/send", {
            method: "POST",
            body: JSON.stringify({ phone: state.recoveryPhoneDraft })
          });
          state.recoveryPhoneStep = "verify";
        } else {
          const res = await apiFetch("/api/profile/recovery-phone/verify", {
            method: "POST",
            body: JSON.stringify({ phone: state.recoveryPhoneDraft, code })
          });
          state.workspace.currentUser.recovery_phone_verified = true;
          state.workspace.currentUser.recovery_phone_masked = res.phone_masked;
          state.recoveryPhoneModal = false;
          showToast("Recovery phone verified");
        }
      } catch (err) {
        state.recoveryPhoneError = err.message;
      } finally {
        state.authBusy = false;
        render();
      }
    };

    root.querySelectorAll("[data-nav]").forEach((el) => {
      el.onclick = () => {
        state.activeView = el.getAttribute("data-nav");
        state.mobileMenuOpen = false;
        state.boardAssigneeOpen = false;
        render();
        if (state.activeView === "board") refreshBoardTasksFromDb();
      };
    });
    root.querySelectorAll("[data-select-proj]").forEach((el) => {
      el.onclick = () => {
        state.selectedProjectId = el.getAttribute("data-select-proj");
        state.mobileMenuOpen = false;
        state.boardServerTasks = null;
        render();
        if (state.activeView === "board") refreshBoardTasksFromDb();
      };
    });
    const openMob = document.getElementById("btn-open-mobile-nav");
    if (openMob) openMob.onclick = () => { state.mobileMenuOpen = true; render(); };
    const closeMob = document.getElementById("btn-close-mobile-nav");
    if (closeMob) closeMob.onclick = () => { state.mobileMenuOpen = false; render(); };

    const btnSignout = document.getElementById("btn-signout");
    if (btnSignout) btnSignout.onclick = async () => {
      try { await apiFetch("/api/auth/logout", { method: "POST" }); } catch (_) {}
      authToken = null; state.currentUser = null; state.workspace = null;
      clearAiChats(); state.aiDrawerOpen = false; state.activeView = "dashboard";
      state.boardAssignees = []; state.boardAssigneeDraft = []; state.boardAssigneeOpen = false;
      state.boardServerTasks = null;
      await fetchAuthStatus();
    };

    const btnNewTask = document.getElementById("btn-new-task");
    if (btnNewTask) btnNewTask.onclick = () => { state.taskModal = { task: null, tab: "overview", details: null }; render(); };
    const btnOpenAi = document.getElementById("btn-open-ai");
    if (btnOpenAi) btnOpenAi.onclick = () => { state.aiDrawerOpen = true; render(); };
    const btnOpenNotifs = document.getElementById("btn-open-notifs");
    if (btnOpenNotifs) btnOpenNotifs.onclick = () => { state.notifDrawerOpen = true; render(); };
    const btnSideProj = document.getElementById("btn-side-new-proj");
    if (btnSideProj) btnSideProj.onclick = () => { state.projectWizard = createProjectWizard(ws); render(); };
    const btnDashProj = document.getElementById("btn-dash-new-proj");
    if (btnDashProj) btnDashProj.onclick = () => { state.projectWizard = createProjectWizard(ws); render(); };

    // Workspace Switcher & New Workspace Modal (F10)
    const wsSel = document.getElementById("ws-switcher-sel");
    if (wsSel) {
      wsSel.onchange = async (e) => {
        try {
          const res = await apiFetch("/api/workspaces/switch", {
            method: "POST",
            body: JSON.stringify({ workspace_id: e.target.value })
          });
          state.workspace = res.workspace;
          clearAiChats();
          state.selectedProjectId = "all";
          state.boardServerTasks = null;
          showToast("Switched to " + res.workspace.currentWorkspace.name);
          render();
        } catch (err) { showToast(err.message); }
      };
    }
    const btnSideNewWs = document.getElementById("btn-side-new-ws");
    if (btnSideNewWs) btnSideNewWs.onclick = () => { state.newWorkspaceModal = true; render(); };
    const nwsBg = document.getElementById("new-ws-modal-bg");
    if (nwsBg) nwsBg.onclick = (e) => { if (e.target === nwsBg) { state.newWorkspaceModal = false; render(); } };
    const closeNws = document.getElementById("btn-close-new-ws");
    if (closeNws) closeNws.onclick = () => { state.newWorkspaceModal = false; render(); };
    const cancelNws = document.getElementById("btn-cancel-new-ws");
    if (cancelNws) cancelNws.onclick = () => { state.newWorkspaceModal = false; render(); };
    const nwsForm = document.getElementById("new-ws-form");
    if (nwsForm) {
      nwsForm.onsubmit = async (e) => {
        e.preventDefault();
        try {
          const res = await apiFetch("/api/workspaces", {
            method: "POST",
            body: JSON.stringify({
              name: document.getElementById("nws-name").value.trim(),
              client_name: document.getElementById("nws-client").value.trim(),
              mail_domain: document.getElementById("nws-domain").value.trim(),
              brand_color: document.getElementById("nws-color").value
            })
          });
          state.workspace = res.workspace;
          clearAiChats();
          state.selectedProjectId = "all";
          state.newWorkspaceModal = false;
          showToast("Created workspace " + res.workspace.currentWorkspace.name);
          render();
        } catch (err) { showToast(err.message); }
      };
    }

    // Open task modal
    root.querySelectorAll("[data-open-task]").forEach((el) => {
      el.onclick = () => {
        const tid = el.getAttribute("data-open-task");
        const task = ws.tasks.find((t) => t.id === tid) || null;
        if (task) { state.taskModal = { task, tab: "overview", details: null }; render(); }
      };
    });

    // Dashboard Global Filters (DASH-06)
    const dashProjSel = document.getElementById("dash-filter-proj");
    if (dashProjSel) dashProjSel.onchange = (e) => { state.selectedProjectId = e.target.value; render(); };
    const dashMgrSel = document.getElementById("dash-filter-mgr");
    if (dashMgrSel) dashMgrSel.onchange = (e) => { state.dashManagerId = e.target.value; render(); };
    root.querySelectorAll("[data-dash-range]").forEach((b) => {
      b.onclick = () => {
        const r = b.getAttribute("data-dash-range");
        state.dashRange = r;
        if (r === "7d" || r === "30d" || r === "90d") state.flowRange = r;
        render();
      };
    });
    const clearDashFilters = () => {
      state.selectedProjectId = "all";
      state.dashManagerId = "all";
      state.dashRange = "all";
      render();
    };
    const btnClearFilters = document.getElementById("btn-dash-clear-filters");
    if (btnClearFilters) btnClearFilters.onclick = clearDashFilters;
    const btnDrawerClear = document.getElementById("btn-drawer-clear-filters");
    if (btnDrawerClear) btnDrawerClear.onclick = clearDashFilters;
    root.querySelectorAll("[data-dash-reset-empty]").forEach((b) => { b.onclick = clearDashFilters; });

    // Delivery Flow Chart Range & Interactive Hover Readout (DASH-08)
    root.querySelectorAll("[data-flow-range]").forEach((b) => {
      b.onclick = () => {
        const r = b.getAttribute("data-flow-range");
        state.flowRange = r;
        if (state.dashRange !== "all") state.dashRange = r;
        render();
      };
    });
    root.querySelectorAll(".chart-pt").forEach((el) => {
      el.onmouseenter = () => {
        const ro = document.getElementById("chart-readout");
        if (ro) {
          ro.innerHTML = `<span style="color:var(--ax-subtle);">${esc(el.getAttribute("data-date"))}</span><span style="color:var(--ax-orange-dark);font-weight:600;">Logged ${esc(el.getAttribute("data-hrs"))}h (${esc(el.getAttribute("data-entries"))})</span><span style="color:var(--ax-maroon);font-weight:600;">Completed ${esc(el.getAttribute("data-deliv"))} tasks</span>`;
        }
      };
    });

    // Interactive KPI Drill-Down Drawers (DASH-06 & DASH-07)
    root.querySelectorAll("[data-kpi-drill]").forEach((el) => {
      el.onclick = () => {
        state.projectDrawerId = null;
        state.kpiDrawer = el.getAttribute("data-kpi-drill");
        render();
      };
    });
    const kpiBg = document.getElementById("kpi-drawer-bg");
    if (kpiBg) kpiBg.onclick = (e) => { if (e.target === kpiBg) { state.kpiDrawer = null; render(); } };
    const closeKpi = document.getElementById("btn-close-kpi-drawer");
    if (closeKpi) closeKpi.onclick = () => { state.kpiDrawer = null; render(); };
    const doneKpi = document.getElementById("btn-done-kpi-drawer");
    if (doneKpi) doneKpi.onclick = () => { state.kpiDrawer = null; render(); };

    // Project Portfolio Detail Drawer (DASH-09)
    root.querySelectorAll("[data-open-proj-drawer]").forEach((el) => {
      el.onclick = () => {
        state.kpiDrawer = null;
        state.projectDrawerId = el.getAttribute("data-open-proj-drawer");
        state.projectDrawerTab = "overview";
        state.projectFiles = null;
        state.projectEod = null;
        state.projectEodSearch = "";
        state.projectEodMemberFilter = "all";
        render();
      };
    });
    const projBg = document.getElementById("proj-drawer-bg");
    if (projBg) projBg.onclick = (e) => { if (e.target === projBg) { state.projectDrawerId = null; render(); } };
    const closeProjDr = document.getElementById("btn-close-proj-drawer");
    if (closeProjDr) closeProjDr.onclick = () => { state.projectDrawerId = null; render(); };
    const doneProjDr = document.getElementById("btn-done-proj-drawer");
    if (doneProjDr) doneProjDr.onclick = () => { state.projectDrawerId = null; render(); };
    root.querySelectorAll("[data-proj-tab]").forEach((tab) => {
      tab.onclick = () => {
        state.projectDrawerTab = tab.getAttribute("data-proj-tab");
        if (state.projectDrawerTab === "eod" && state.projectDrawerId) {
          loadProjectEod(state.projectDrawerId);
        } else if (state.projectDrawerTab === "files" && state.projectDrawerId) {
          loadProjectFiles(state.projectDrawerId);
        } else {
          render();
        }
      };
    });
    root.querySelectorAll("[data-reload-project-eod]").forEach((button) => {
      button.onclick = () => loadProjectEod(button.getAttribute("data-reload-project-eod"), state.projectEod && state.projectEod.date);
    });
    const eodDateInput = document.getElementById("eod-date");
    if (eodDateInput) {
      eodDateInput.onchange = () => {
        if (state.projectDrawerId && eodDateInput.value) loadProjectEod(state.projectDrawerId, eodDateInput.value);
      };
    }
    const eodMemberFilter = document.getElementById("eod-member-filter");
    if (eodMemberFilter) {
      eodMemberFilter.onchange = () => {
        state.projectEodMemberFilter = eodMemberFilter.value;
        render();
      };
    }
    const eodSearchInput = document.getElementById("eod-search");
    if (eodSearchInput) {
      eodSearchInput.oninput = () => {
        const cursor = eodSearchInput.selectionStart;
        state.projectEodSearch = eodSearchInput.value;
        render();
        const nextSearch = document.getElementById("eod-search");
        if (nextSearch) {
          nextSearch.focus();
          if (typeof cursor === "number") nextSearch.setSelectionRange(cursor, cursor);
        }
      };
    }
    const eodUpdateForm = document.getElementById("eod-update-form");
    if (eodUpdateForm) {
      eodUpdateForm.onsubmit = async (event) => {
        event.preventDefault();
        const projectId = state.projectDrawerId;
        const updateDate = state.projectEod && state.projectEod.date;
        if (!projectId || !updateDate) return;
        const linkedTaskSelect = document.getElementById("eod-tasks");
        const linkedTaskIds = linkedTaskSelect
          ? Array.from(linkedTaskSelect.selectedOptions).map((option) => option.value)
          : [];
        try {
          await apiFetch("/api/projects/" + encodeURIComponent(projectId) + "/eod", {
            method: "POST",
            body: JSON.stringify({
              date: updateDate,
              done_today: document.getElementById("eod-done").value,
              blockers: document.getElementById("eod-blockers").value,
              plan_tomorrow: document.getElementById("eod-plan").value,
              linked_task_ids: linkedTaskIds
            })
          });
          showToast("EOD update saved");
          await loadProjectEod(projectId, updateDate);
        } catch (err) {
          showToast(err.message);
        }
      };
    }
    const projectEodChatForm = document.getElementById("project-eod-chat-form");
    if (projectEodChatForm) {
      const messageInput = document.getElementById("project-eod-chat-message");
      const submitButton = document.getElementById("project-eod-chat-submit");
      const errorElement = document.getElementById("project-eod-chat-error");
      let posting = false;
      const updateSubmitState = () => {
        submitButton.disabled = posting || !messageInput.value.trim();
      };
      messageInput.oninput = () => {
        errorElement.hidden = true;
        updateSubmitState();
      };
      messageInput.onkeydown = (event) => {
        if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
          event.preventDefault();
          if (!submitButton.disabled) projectEodChatForm.requestSubmit();
        }
      };
      projectEodChatForm.onsubmit = async (event) => {
        event.preventDefault();
        const message = messageInput.value.trim();
        const projectId = projectEodChatForm.getAttribute("data-project-id");
        const updateDate = state.projectEod && state.projectEod.date;
        if (posting || !message || !projectId || !updateDate) return;
        posting = true;
        updateSubmitState();
        errorElement.hidden = true;
        try {
          const res = await apiFetch("/api/discussions", {
            method: "POST",
            body: JSON.stringify({
              project_id: projectId,
              message,
              eod_date: updateDate
            })
          });
          applyWriteResponse(res, { entity: "discussion" });
          messageInput.value = "";
          showToast("EOD update posted");
          await loadProjectEod(projectId, updateDate);
        } catch (err) {
          errorElement.textContent = err.message;
          errorElement.hidden = false;
        } finally {
          posting = false;
          if (submitButton.isConnected) updateSubmitState();
        }
      };
    }
    const eodExport = document.getElementById("btn-eod-export");
    if (eodExport) {
      eodExport.onclick = async () => {
        const params = new URLSearchParams({
          date: state.projectEod ? state.projectEod.date : getTodayStr(),
          q: state.projectEodSearch,
          member_id: state.projectEodMemberFilter
        });
        const headers = {};
        if (authToken) headers.Authorization = "Bearer " + authToken;
        if (ws.currentWorkspace) headers["X-Workspace-Id"] = ws.currentWorkspace.id;
        try {
          const response = await fetch(
            "/api/projects/" + encodeURIComponent(state.projectDrawerId) + "/eod-export?" + params.toString(),
            { headers }
          );
          if (!response.ok) {
            const data = await response.json().catch(() => ({}));
            throw new Error(data.error || "EOD export failed.");
          }
          const objectUrl = URL.createObjectURL(await response.blob());
          const link = document.createElement("a");
          link.href = objectUrl;
          link.download = "project-eod-" + (state.projectEod ? state.projectEod.date : getTodayStr()) + ".csv";
          link.click();
          URL.revokeObjectURL(objectUrl);
        } catch (err) {
          showToast(err.message);
        }
      };
    }
    root.querySelectorAll("[data-reload-project-files]").forEach((button) => {
      button.onclick = () => loadProjectFiles(button.getAttribute("data-reload-project-files"));
    });
    const projectFileForm = document.getElementById("proj-file-form");
    if (projectFileForm) {
      projectFileForm.onsubmit = async (e) => {
        e.preventDefault();
        const fileInput = document.getElementById("proj-file-input");
        if (!fileInput || !fileInput.files || !fileInput.files[0] || !state.projectDrawerId) return;
        const projectId = state.projectDrawerId;
        const formData = new FormData();
        formData.append("project_id", projectId);
        formData.append("file", fileInput.files[0]);
        try {
          const headers = {};
          if (authToken) headers.Authorization = "Bearer " + authToken;
          if (ws.currentWorkspace) headers["X-Workspace-Id"] = ws.currentWorkspace.id;
          const response = await fetch("/api/attachments", { method: "POST", headers, body: formData });
          const data = await response.json().catch(() => ({}));
          if (!response.ok) throw new Error(data.error || "Upload failed.");
          showToast("Uploaded and scanned: " + data.attachment.original_name);
          await loadProjectFiles(projectId);
        } catch (err) {
          showToast(err.message);
        }
      };
    }
    root.querySelectorAll(".proj-file-download").forEach((button) => {
      button.onclick = async () => {
        try {
          const headers = {};
          if (authToken) headers.Authorization = "Bearer " + authToken;
          if (ws.currentWorkspace) headers["X-Workspace-Id"] = ws.currentWorkspace.id;
          const response = await fetch("/api/attachments/" + button.getAttribute("data-file-id") + "/download", { headers });
          if (!response.ok) {
            const data = await response.json().catch(() => ({}));
            throw new Error(data.error || "Download failed.");
          }
          const url = URL.createObjectURL(await response.blob());
          const link = document.createElement("a");
          link.href = url;
          link.download = button.getAttribute("data-file-name") || "project-file";
          link.click();
          URL.revokeObjectURL(url);
        } catch (err) {
          showToast(err.message);
        }
      };
    });
    root.querySelectorAll(".proj-file-delete").forEach((button) => {
      button.onclick = async () => {
        const projectId = state.projectDrawerId;
        try {
          await apiFetch("/api/attachments/" + button.getAttribute("data-file-id"), { method: "DELETE" });
          showToast("Project file deleted");
          if (projectId) await loadProjectFiles(projectId);
        } catch (err) {
          showToast(err.message);
        }
      };
    });
    root.querySelectorAll("[data-drawer-jump]").forEach((b) => {
      b.onclick = () => {
        const view = b.getAttribute("data-drawer-jump");
        const pid = b.getAttribute("data-proj-id");
        if (pid) state.selectedProjectId = pid;
        state.projectDrawerId = null;
        state.activeView = view;
        render();
      };
    });
    root.querySelectorAll("[data-proj-setup-miles]").forEach((b) => {
      b.onclick = () => {
        const pid = b.getAttribute("data-proj-setup-miles");
        const proj = ws.projects.find((x) => x.id === pid);
        if (proj) {
          state.projectDrawerId = null;
          openMilestoneSetupForProject(proj, ws);
          render();
        }
      };
    });

    const dashAiForm = document.getElementById("dash-ai-form");
    if (dashAiForm) {
      dashAiForm.onsubmit = (e) => {
        e.preventDefault();
        const val = document.getElementById("dash-ai-input").value.trim();
        if (!val) return;
        state.aiDrawerOpen = true;
        sendAiPrompt(val);
      };
    }

    // Kanban filters & drag-and-drop
    const kSearch = document.getElementById("kanban-search");
    if (kSearch) {
      kSearch.oninput = (e) => {
        const pos = e.target.selectionStart;
        state.boardSearch = e.target.value;
        state.boardServerTasks = null;
        render();
        const nextSearch = document.getElementById("kanban-search");
        if (nextSearch) {
          nextSearch.focus();
          if (typeof pos === "number") nextSearch.setSelectionRange(pos, pos);
        }
        if (state.boardSearchTimer) clearTimeout(state.boardSearchTimer);
        state.boardSearchTimer = setTimeout(() => {
          if (state.activeView === "board") refreshBoardTasksFromDb();
        }, 160);
      };
    }
    root.querySelectorAll("[data-board-pri]").forEach((b) => {
      b.onclick = () => {
        state.boardPriority = b.getAttribute("data-board-pri");
        state.boardServerTasks = null;
        render();
        refreshBoardTasksFromDb();
      };
    });

    const msTrigger = document.getElementById("btn-kanban-assignee-trigger");
    if (msTrigger) {
      msTrigger.onclick = (e) => {
        e.stopPropagation();
        if (!state.boardAssigneeOpen) {
          state.boardAssigneeDraft = state.boardAssignees.slice();
          state.boardAssigneeOpen = true;
        } else {
          state.boardAssigneeOpen = false;
        }
        render();
      };
    }

    const msMenu = document.getElementById("kanban-assignee-menu");
    if (msMenu) {
      msMenu.onclick = (e) => { e.stopPropagation(); };
    }

    const msSelectAll = document.getElementById("kanban-assignee-select-all");
    if (msSelectAll) {
      const sortedTeam = getSortedAssignees(ws);
      const validIds = sortedTeam.map((m) => m.id);
      const draftCount = state.boardAssigneeDraft.filter((id) => validIds.includes(id)).length;
      msSelectAll.indeterminate = draftCount > 0 && draftCount < validIds.length;
      msSelectAll.onchange = () => {
        if (draftCount === validIds.length) {
          state.boardAssigneeDraft = [];
        } else {
          state.boardAssigneeDraft = validIds.slice();
        }
        render();
      };
    }

    root.querySelectorAll("[data-assignee-opt]").forEach((chk) => {
      chk.onchange = () => {
        const mid = chk.getAttribute("data-assignee-opt");
        if (!mid) return;
        const set = new Set(state.boardAssigneeDraft);
        if (chk.checked) set.add(mid);
        else set.delete(mid);
        state.boardAssigneeDraft = Array.from(set);
        render();
      };
    });

    const clearAssigneeFilter = (closeMenu) => {
      state.boardAssigneeDraft = [];
      state.boardAssignees = [];
      state.boardServerTasks = null;
      if (closeMenu) state.boardAssigneeOpen = false;
      render();
      refreshBoardTasksFromDb();
    };

    const msClearBtn = document.getElementById("btn-kanban-assignee-clear");
    if (msClearBtn) {
      msClearBtn.onclick = () => clearAssigneeFilter(false);
    }

    const msClearInline = document.getElementById("btn-kanban-assignee-clear-inline");
    if (msClearInline) {
      msClearInline.onclick = () => clearAssigneeFilter(true);
    }

    const msApplyBtn = document.getElementById("btn-kanban-assignee-apply");
    if (msApplyBtn) {
      msApplyBtn.onclick = () => {
        const validTeamIds = new Set(getSortedAssignees(ws).map((m) => m.id));
        state.boardAssignees = state.boardAssigneeDraft.filter((id) => validTeamIds.has(id));
        state.boardAssigneeOpen = false;
        state.boardServerTasks = null;
        render();
        refreshBoardTasksFromDb();
      };
    }
    root.querySelectorAll("[data-quick-col]").forEach((b) => {
      b.onclick = () => {
        const c = b.getAttribute("data-quick-col");
        state.quickAddCol = state.quickAddCol === c ? null : c;
        render();
        const quickInput = root.querySelector(".quick-add-input");
        if (quickInput) quickInput.focus();
      };
    });
    root.querySelectorAll(".quick-add-cancel").forEach((b) => {
      b.onclick = () => { state.quickAddCol = null; render(); };
    });
    root.querySelectorAll(".quick-add-form").forEach((f) => {
      f.onsubmit = async (e) => {
        e.preventDefault();
        const col = f.getAttribute("data-col");
        const title = f.querySelector(".quick-add-input").value.trim();
        const projectId = f.querySelector(".quick-add-project").value;
        const assigneeId = f.querySelector(".quick-add-assignee").value;
        const priority = f.querySelector(".quick-add-priority").value;
        if (!title || !projectId) return;
        const submitButton = f.querySelector(".quick-add-submit");
        submitButton.disabled = true;
        try {
          const res = await apiFetch("/api/tasks", {
            method: "POST",
            body: JSON.stringify({ title, project_id: projectId, assignee_id: assigneeId, priority, status: col })
          });
          applyWriteResponse(res, { entity: "task" });
          state.boardServerTasks = null;
          state.quickAddCol = null;
          showToast('Created "' + title + '"');
          render();
          refreshBoardTasksFromDb();
        } catch (err) {
          submitButton.disabled = false;
          showToast(err.message);
        }
      };
    });
    root.querySelectorAll("[data-drag-task]").forEach((card) => {
      card.ondragstart = (e) => {
        const tid = card.getAttribute("data-drag-task");
        state.draggedTaskId = tid;
        card.classList.add("dragging");
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", tid);
      };
      card.ondragend = () => {
        state.draggedTaskId = null;
        card.classList.remove("dragging");
        root.querySelectorAll(".kanban-col.drag-over").forEach((c) => c.classList.remove("drag-over"));
      };
    });
    root.querySelectorAll("[data-drop-col]").forEach((colEl) => {
      colEl.ondragover = (e) => { e.preventDefault(); colEl.classList.add("drag-over"); };
      colEl.ondragleave = () => { colEl.classList.remove("drag-over"); };
      colEl.ondrop = async (e) => {
        e.preventDefault();
        colEl.classList.remove("drag-over");
        const tid = e.dataTransfer.getData("text/plain") || state.draggedTaskId;
        const newSt = colEl.getAttribute("data-drop-col");
        if (tid && newSt) await moveTaskStage(tid, newSt);
      };
    });
    root.querySelectorAll("[data-advance-task]").forEach((b) => {
      b.onclick = async (e) => {
        e.stopPropagation();
        await moveTaskStage(b.getAttribute("data-advance-task"), b.getAttribute("data-advance-to"));
      };
    });

    // Gantt controls
    root.querySelectorAll("[data-gantt-zoom]").forEach((b) => {
      b.onclick = () => { state.ganttZoom = b.getAttribute("data-gantt-zoom"); render(); };
    });
    root.querySelectorAll("[data-gantt-select]").forEach((b) => {
      b.onclick = () => {
        const tid = b.getAttribute("data-gantt-select");
        state.ganttSelectedTaskId = state.ganttSelectedTaskId === tid ? null : tid;
        render();
      };
    });
    root.querySelectorAll("[data-gantt-shift]").forEach((b) => {
      b.onclick = async () => {
        const delta = Number(b.getAttribute("data-gantt-shift"));
        const t = ws.tasks.find((x) => x.id === state.ganttSelectedTaskId);
        if (!t) return;
        try {
          const res = await apiFetch("/api/tasks/" + t.id, {
            method: "PATCH",
            body: JSON.stringify({ start_date: addDays(t.start_date, delta), due_date: addDays(t.due_date, delta) })
          });
          applyWriteResponse(res, { entity: "task" });
          showToast("Schedule shifted " + (delta > 0 ? "+" : "") + delta + "d");
          render();
        } catch (err) { showToast(err.message); }
      };
    });
    const gRange = document.getElementById("gantt-prog-range");
    if (gRange) {
      gRange.onchange = async () => {
        const t = ws.tasks.find((x) => x.id === state.ganttSelectedTaskId);
        if (!t) return;
        const p = Number(gRange.value);
        try {
          const res = await apiFetch("/api/tasks/" + t.id, {
            method: "PATCH",
            body: JSON.stringify({ progress: p, status: p === 100 ? "completed" : (t.status === "completed" ? "in_progress" : t.status) })
          });
          applyWriteResponse(res, { entity: "task" });
          showToast("Progress updated to " + p + "%");
          render();
        } catch (err) { showToast(err.message); }
      };
    }

    // Timesheet timer & manual log
    const btnTT = document.getElementById("btn-timer-toggle");
    if (btnTT) {
      btnTT.onclick = () => {
        state.timerRunning = !state.timerRunning;
        if (state.timerRunning) {
          if (stopwatchInterval) clearInterval(stopwatchInterval);
          stopwatchInterval = setInterval(() => {
            state.timerSeconds += 1;
            const sw = document.getElementById("live-stopwatch");
            if (sw) sw.textContent = formatTimer(state.timerSeconds);
            const logBtn = document.getElementById("btn-timer-log");
            if (logBtn && state.timerSeconds === 1) logBtn.disabled = false;
          }, 1000);
        } else if (stopwatchInterval) {
          clearInterval(stopwatchInterval); stopwatchInterval = null;
        }
        render();
      };
    }
    const btnTR = document.getElementById("btn-timer-reset");
    if (btnTR) btnTR.onclick = () => {
      state.timerRunning = false; state.timerSeconds = 0;
      if (stopwatchInterval) { clearInterval(stopwatchInterval); stopwatchInterval = null; }
      render();
    };
    const tProjEl = document.getElementById("timer-proj");
    if (tProjEl) tProjEl.onchange = (e) => { state.timerProjectId = e.target.value; state.timerTaskId = ""; render(); };
    const tTaskEl = document.getElementById("timer-task");
    if (tTaskEl) tTaskEl.onchange = (e) => { state.timerTaskId = e.target.value; };
    const tMemEl = document.getElementById("timer-member");
    if (tMemEl) tMemEl.onchange = (e) => { state.timerMemberId = e.target.value; };
    const tNoteEl = document.getElementById("timer-note");
    if (tNoteEl) tNoteEl.oninput = (e) => { state.timerNote = e.target.value; };
    const btnTLog = document.getElementById("btn-timer-log");
    if (btnTLog) btnTLog.onclick = async () => {
      const hrs = Math.max(0.25, Math.round((state.timerSeconds / 3600) * 4) / 4);
      try {
        const res = await apiFetch("/api/timesheets", {
          method: "POST",
          body: JSON.stringify({
            project_id: state.timerProjectId || (ws.projects[0] && ws.projects[0].id),
            task_id: state.timerTaskId || null,
            member_id: state.timerMemberId || ws.currentUser.id,
            work_date: getTodayStr(),
            hours: hrs,
            billable: true,
            status: "submitted",
            notes: state.timerNote.trim() || "Tracked focus work session"
          })
        });
        state.timerRunning = false; state.timerSeconds = 0; state.timerNote = "";
        if (stopwatchInterval) { clearInterval(stopwatchInterval); stopwatchInterval = null; }
        applyWriteResponse(res, { entity: "timesheet" });
        showToast("Logged " + hrs.toFixed(2) + "h from timer");
        render();
      } catch (err) { showToast(err.message); }
    };

    const tsForm = document.getElementById("ts-manual-form");
    if (tsForm) {
      tsForm.onsubmit = async (e) => {
        e.preventDefault();
        const hrs = parseFloat(document.getElementById("ts-hours").value);
        if (!Number.isFinite(hrs) || hrs <= 0) return;
        const memEl = document.getElementById("ts-member");
        try {
          const res = await apiFetch("/api/timesheets", {
            method: "POST",
            body: JSON.stringify({
              project_id: document.getElementById("ts-proj").value,
              task_id: document.getElementById("ts-task").value || null,
              member_id: memEl ? memEl.value : ws.currentUser.id,
              work_date: document.getElementById("ts-date").value,
              hours: hrs,
              billable: document.getElementById("ts-billable").checked,
              status: "submitted",
              notes: document.getElementById("ts-notes").value.trim() || "Project delivery work"
            })
          });
          applyWriteResponse(res, { entity: "timesheet" });
          showToast("Saved " + hrs.toFixed(2) + "h entry");
          render();
        } catch (err) { showToast(err.message); }
      };
    }

    const btnCsv = document.getElementById("btn-export-csv");
    if (btnCsv) btnCsv.onclick = async () => {
      try { await apiFetch("/api/timesheets/export-log", { method: "POST", body: JSON.stringify({ count: ws.timesheets.length }) }).catch(() => null); } catch (_) {}
      const mMap = new Map(ws.team.map((m) => [m.id, m.name]));
      const pMap = new Map(ws.projects.map((p) => [p.id, p.name]));
      const lines = ["Date,Member,Project,Hours,Billable,Status,Notes"];
      ws.timesheets.forEach((ts) => {
        lines.push([ts.work_date, mMap.get(ts.member_id) || "", pMap.get(ts.project_id) || "", ts.hours.toFixed(2), ts.billable ? "Yes" : "No", ts.status, '"' + (ts.notes || "").replace(/"/g, '""') + '"'].join(","));
      });
      const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a"); a.href = url; a.download = "axitex-timesheets.csv"; a.click();
      URL.revokeObjectURL(url);
    };

    root.querySelectorAll("[data-ts-filter]").forEach((b) => {
      b.onclick = () => { state.tsFilter = b.getAttribute("data-ts-filter"); render(); };
    });
    root.querySelectorAll("[data-ts-advance]").forEach((b) => {
      b.onclick = async () => {
        try {
          const res = await apiFetch("/api/timesheets/" + b.getAttribute("data-ts-advance"), {
            method: "PATCH",
            body: JSON.stringify({ status: b.getAttribute("data-ts-next") })
          });
          applyWriteResponse(res, { entity: "timesheet" });
          showToast("Timesheet updated");
          render();
        } catch (err) { showToast(err.message); }
      };
    });
    root.querySelectorAll("[data-ts-return]").forEach((b) => {
      b.onclick = async () => {
        const note = window.prompt("Reason for returning timesheet (optional):", "Please clarify task hours");
        if (note === null) return;
        try {
          const res = await apiFetch("/api/timesheets/" + b.getAttribute("data-ts-return"), {
            method: "PATCH",
            body: JSON.stringify({ status: "returned", reviewer_note: note.trim() })
          });
          applyWriteResponse(res, { entity: "timesheet" });
          showToast("Timesheet returned to member");
          render();
        } catch (err) { showToast(err.message); }
      };
    });
    root.querySelectorAll("[data-ts-del]").forEach((b) => {
      b.onclick = async () => {
        try {
          const res = await apiFetch("/api/timesheets/" + b.getAttribute("data-ts-del"), { method: "DELETE" });
          applyWriteResponse(res, { entity: "timesheet" });
          showToast("Timesheet removed");
          render();
        } catch (err) { showToast(err.message); }
      };
    });

    // Team availability & discussions
    root.querySelectorAll("[data-avail-member]").forEach((sel) => {
      sel.onchange = async () => {
        try {
          const res = await apiFetch("/api/team/" + sel.getAttribute("data-avail-member"), {
            method: "PATCH",
            body: JSON.stringify({ availability: sel.value })
          });
          applyWriteResponse(res);
          render();
        } catch (err) { showToast(err.message); }
      };
    });
    root.querySelectorAll("[data-ch-proj]").forEach((b) => {
      b.onclick = () => { state.channelProjectId = b.getAttribute("data-ch-proj"); render(); };
    });
    const chForm = document.getElementById("channel-form");
    if (chForm) {
      chForm.onsubmit = async (e) => {
        e.preventDefault();
        const msg = document.getElementById("ch-msg-input").value.trim();
        if (!msg) return;
        try {
          const res = await apiFetch("/api/discussions", {
            method: "POST",
            body: JSON.stringify({
              project_id: chForm.getAttribute("data-ch-id"),
              message: msg,
              linked_task_id: document.getElementById("ch-link-task").value || null
            })
          });
          applyWriteResponse(res, { entity: "discussion" });
          showToast("Team update posted");
          render();
        } catch (err) { showToast(err.message); }
      };
    }
    // AI Drawer & Chat handlers
    const aiBg = document.getElementById("ai-drawer-bg");
    if (aiBg) aiBg.onclick = (e) => { if (e.target === aiBg) { state.aiDrawerOpen = false; render(); } };
    const btnCloseAi = document.getElementById("btn-close-ai-drawer");
    if (btnCloseAi) btnCloseAi.onclick = () => { state.aiDrawerOpen = false; render(); };

    root.querySelectorAll("[data-ai-history]").forEach((b) => {
      b.onclick = () => { state.aiHistoryOpen = !state.aiHistoryOpen; render(); };
    });
    root.querySelectorAll("[data-ai-new]").forEach((b) => {
      b.onclick = () => { if (!state.aiLoading) { startNewAiChat(); render(); } };
    });
    root.querySelectorAll("[data-ai-chat]").forEach((b) => {
      b.onclick = () => {
        if (state.aiLoading) return;
        const chat = state.aiChats.find((item) => item.id === b.getAttribute("data-ai-chat"));
        if (!chat) return;
        state.aiActiveChatId = chat.id;
        state.aiMessages = chat.messages.map((message) => Object.assign({}, message));
        state.aiHistoryOpen = false;
        state.aiError = null;
        render();
      };
    });

    root.querySelectorAll("[data-ai-starter]").forEach((b) => {
      b.onclick = () => sendAiPrompt(b.getAttribute("data-ai-starter"));
    });
    root.querySelectorAll(".ai-chat-form").forEach((f) => {
      f.onsubmit = (e) => {
        e.preventDefault();
        const inp = f.querySelector(".ai-chat-input");
        const val = inp.value.trim();
        if (!val || state.aiLoading) return;
        inp.value = "";
        sendAiPrompt(val);
      };
    });
    root.querySelectorAll("[data-accept-ai]").forEach((b) => {
      b.onclick = async () => {
        const mid = b.getAttribute("data-accept-ai");
        const idx = Number(b.getAttribute("data-accept-idx"));
        const msg = state.aiMessages.find((x) => x.id === mid);
        if (!msg || !msg.suggestedTasks || !msg.suggestedTasks[idx]) return;
        const st = msg.suggestedTasks[idx];
        const validProj = ws.projects.some((p) => p.id === st.project_id) ? st.project_id : (ws.projects[0] && ws.projects[0].id);
        const validMem = ws.team.some((m) => m.id === st.assignee_id) ? st.assignee_id : ws.currentUser.id;
        try {
          const res = await apiFetch("/api/tasks", {
            method: "POST",
            body: JSON.stringify({
              title: st.title,
              project_id: validProj,
              assignee_id: validMem,
              priority: st.priority || "medium",
              status: "planned",
              estimated_hours: st.estimated_hours || 8,
              start_date: st.start_date || getTodayStr(),
              due_date: st.due_date || addDays(getTodayStr(), 7),
              tags: st.tags || "AI Plan"
            })
          });
          state.addedAiKeys.add(mid + "-" + idx);
          applyWriteResponse(res, { entity: "task" });
          showToast('Added AI task "' + st.title + '" to Board');
          render();
        } catch (err) { showToast(err.message); }
      };
    });

    const stream = document.getElementById("ai-stream");
    if (stream) stream.scrollTop = stream.scrollHeight;

    // Admin Access Control handlers
    root.querySelectorAll(".admin-pw-form").forEach((f) => {
      f.onsubmit = async (e) => {
        e.preventDefault();
        const mid = f.getAttribute("data-member-id");
        const name = f.getAttribute("data-member-name");
        const pw = f.querySelector(".admin-pw-input").value;
        state.adminMsg = null; state.adminErr = null;
        try {
          const res = await apiFetch("/api/admin/users/" + mid + "/password", {
            method: "POST",
            body: JSON.stringify({ password: pw })
          });
          state.workspace = res.workspace;
          state.adminMsg = "Updated login password for " + name + ".";
          showToast("Password updated");
          render();
        } catch (err) {
          state.adminErr = err.message;
          render();
        }
      };
    });
    root.querySelectorAll(".admin-proj-chk").forEach((chk) => {
      chk.onchange = async () => {
        const mid = chk.getAttribute("data-member-id");
        const pid = chk.getAttribute("data-proj-id");
        const mem = ws.team.find((m) => m.id === mid);
        if (!mem) return;
        const cur = mem.assigned_project_ids || [];
        const next = chk.checked ? Array.from(new Set([...cur, pid])) : cur.filter((x) => x !== pid);
        state.adminMsg = null; state.adminErr = null;
        try {
          const res = await apiFetch("/api/admin/users/" + mid + "/projects", {
            method: "PUT",
            body: JSON.stringify({ project_ids: next })
          });
          state.workspace = res.workspace;
          state.adminMsg = "Updated project access for " + mem.name + ".";
          render();
        } catch (err) {
          state.adminErr = err.message;
          render();
        }
      };
    });

    // Task Modal handlers
    const tmBg = document.getElementById("task-modal-bg");
    if (tmBg) tmBg.onclick = (e) => { if (e.target === tmBg) { state.taskModal = null; render(); } };
    const closeTM = document.getElementById("btn-close-task-modal");
    if (closeTM) closeTM.onclick = () => { state.taskModal = null; render(); };
    const cancelTM = document.getElementById("btn-cancel-task");
    if (cancelTM) cancelTM.onclick = () => { state.taskModal = null; render(); };
    const tmProg = document.getElementById("tm-prog");
    if (tmProg) tmProg.oninput = () => { document.getElementById("tm-prog-val").textContent = tmProg.value; };
    const btnDelTask = document.getElementById("btn-del-task");
    if (btnDelTask) btnDelTask.onclick = async () => {
      if (!state.taskModal || !state.taskModal.task) return;
      try {
        const res = await apiFetch("/api/tasks/" + state.taskModal.task.id, { method: "DELETE" });
        applyWriteResponse(res, { entity: "task" });
        state.boardServerTasks = null;
        state.taskModal = null;
        showToast("Task archived");
        render();
        if (state.activeView === "board") refreshBoardTasksFromDb();
      } catch (err) { showToast(err.message); }
    };
    const tmForm = document.getElementById("task-modal-form");
    if (tmForm) {
      tmForm.onsubmit = async (e) => {
        e.preventDefault();
        const customValues = {};
        tmForm.querySelectorAll(".tm-cf-input").forEach((inp) => {
          const k = inp.getAttribute("data-cf-key");
          if (k) customValues[k] = inp.value;
        });
        const parentEl = document.getElementById("tm-parent");
        const revEl = document.getElementById("tm-reviewer");
        const payload = {
          title: document.getElementById("tm-title").value.trim(),
          description: document.getElementById("tm-desc").value.trim(),
          project_id: document.getElementById("tm-proj").value,
          parent_task_id: parentEl && parentEl.value ? parentEl.value : null,
          assignee_id: document.getElementById("tm-assignee").value,
          reviewer_id: revEl && revEl.value ? revEl.value : null,
          status: document.getElementById("tm-status").value,
          priority: document.getElementById("tm-priority").value,
          estimated_hours: (() => {
            const rawH = document.getElementById("tm-hours").value;
            const n = Number(rawH);
            return document.getElementById("tm-mile").checked ? 0 : (Number.isFinite(n) && n >= 0 ? n : 8);
          })(),
          start_date: document.getElementById("tm-start").value,
          due_date: document.getElementById("tm-due").value,
          progress: Number(document.getElementById("tm-prog").value) || 0,
          tags: document.getElementById("tm-tags").value.trim() || "General",
          is_milestone: document.getElementById("tm-mile").checked ? 1 : 0,
          custom_values: customValues
        };
        try {
          const existing = state.taskModal && state.taskModal.task;
          const res = existing
            ? await apiFetch("/api/tasks/" + existing.id, { method: "PATCH", body: JSON.stringify(payload) })
            : await apiFetch("/api/tasks", { method: "POST", body: JSON.stringify(payload) });
          applyWriteResponse(res, { entity: "task" });
          state.boardServerTasks = null;
          state.taskModal = null;
          showToast(existing ? "Task updated" : "Task created");
          render();
          if (state.activeView === "board") refreshBoardTasksFromDb();
        } catch (err) { showToast(err.message); }
      };
    }

    // Enterprise Modules Event Bindings (F1-F10)
    if (window.AxitexEnterprise) {
      const Ent = window.AxitexEnterprise;
      const ctx = entCtx();
      Ent.bindTaskModalEvents(ctx, root, ws);
      Ent.bindNotificationDrawerEvents(ctx, root, ws);
      if (state.activeView === "automations") Ent.bindAutomationsEvents(ctx, root, ws);
      if (state.activeView === "integrations") Ent.bindIntegrationsEvents(ctx, root);
      if (state.activeView === "admin") Ent.bindAdminEnterpriseEvents(ctx, root, ws);
    }

    // Guided 2-Step Project Wizard + Optional Post-Creation Milestones Setup (DASH-04 & DASH-05)
    const closeProjWizard = () => { state.projectWizard = null; render(); };
    const pmBg = document.getElementById("proj-modal-bg");
    if (pmBg) pmBg.onclick = (e) => { if (e.target === pmBg) closeProjWizard(); };
    const closePM = document.getElementById("btn-close-proj-modal");
    if (closePM) closePM.onclick = closeProjWizard;
    const cancelPM = document.getElementById("btn-cancel-proj");
    if (cancelPM) cancelPM.onclick = closeProjWizard;

    const step1Form = document.getElementById("proj-step1-form");
    if (step1Form && state.projectWizard) {
      step1Form.onsubmit = (e) => {
        e.preventDefault();
        const name = document.getElementById("pm-name").value.trim();
        const startDate = document.getElementById("pm-start").value;
        const endDate = document.getElementById("pm-end").value;
        if (!name) { state.projectWizard.error = "Project name is required."; render(); return; }
        if (startDate && endDate && endDate < startDate) {
          state.projectWizard.error = "Target end date cannot be earlier than start date.";
          render();
          return;
        }
        const appEl = document.getElementById("pm-approver");
        state.projectWizard.draft = Object.assign({}, state.projectWizard.draft, {
          name,
          client: document.getElementById("pm-client").value.trim(),
          lead_id: document.getElementById("pm-lead").value,
          approver_id: appEl ? appEl.value : "",
          color: document.getElementById("pm-color").value,
          start_date: startDate,
          end_date: endDate,
          description: document.getElementById("pm-desc").value.trim()
        });
        state.projectWizard.error = null;
        state.projectWizard.step = 2;
        render();
      };
    }

    const btnProjBack = document.getElementById("btn-proj-back");
    if (btnProjBack && state.projectWizard) {
      btnProjBack.onclick = () => {
        const effEl = document.getElementById("pm-effort");
        const finEl = document.getElementById("pm-fin-budget");
        const curEl = document.getElementById("pm-currency");
        const memIds = Array.from(root.querySelectorAll(".pm-mem-chk:checked")).map((c) => c.value);
        state.projectWizard.draft = Object.assign({}, state.projectWizard.draft, {
          estimated_effort_hours: effEl ? Number(effEl.value) || 180 : 180,
          financial_budget: finEl ? finEl.value.trim() : "",
          currency_code: curEl ? curEl.value : "USD",
          member_ids: memIds
        });
        state.projectWizard.error = null;
        state.projectWizard.step = 1;
        render();
      };
    }

    const step2Form = document.getElementById("proj-step2-form");
    if (step2Form && state.projectWizard) {
      step2Form.onsubmit = async (e) => {
        e.preventDefault();
        const effortVal = Number(document.getElementById("pm-effort").value);
        const finRaw = document.getElementById("pm-fin-budget").value.trim();
        const finVal = finRaw === "" ? null : Number(finRaw);
        const currVal = document.getElementById("pm-currency").value;
        const memIds = Array.from(root.querySelectorAll(".pm-mem-chk:checked")).map((c) => c.value);
        if (!Number.isFinite(effortVal) || effortVal < 1) {
          state.projectWizard.error = "Estimated Project Effort (Hours) must be at least 1 hour.";
          render();
          return;
        }
        if (finVal !== null && (!Number.isFinite(finVal) || finVal < 0)) {
          state.projectWizard.error = "Financial Budget must be zero or a positive currency amount.";
          render();
          return;
        }
        const d = state.projectWizard.draft;
        state.projectWizard.submitting = true;
        state.projectWizard.error = null;
        render();
        try {
          const res = await apiFetch("/api/projects", {
            method: "POST",
            body: JSON.stringify({
              name: d.name,
              client: d.client || "Axitex Client",
              color: d.color,
              start_date: d.start_date,
              end_date: d.end_date,
              estimated_effort_hours: effortVal,
              financial_budget: finVal,
              currency_code: currVal,
              description: d.description,
              lead_id: d.lead_id || ws.currentUser.id,
              approver_id: d.approver_id || null,
              member_ids: memIds
            })
          });
          applyWriteResponse(res);
          state.selectedProjectId = res.id;
          const created = res.workspace.projects.find((p) => p.id === res.id) || {
            id: res.id, code: "AX-NEW", name: d.name, start_date: d.start_date, end_date: d.end_date, lead_id: d.lead_id
          };
          state.projectWizard.createdProject = created;
          state.projectWizard.setupItems = buildStarterSetupItems(created, res.workspace);
          state.projectWizard.step = 3;
          state.projectWizard.submitting = false;
          showToast("Project created — optional: set up milestones now");
          render();
        } catch (err) {
          state.projectWizard.submitting = false;
          state.projectWizard.error = err.message;
          render();
        }
      };
    }

    // Step 3: Post-Creation Milestones & Deliverables Setup (DASH-05)
    const syncSetupItemsFromDom = () => {
      if (!state.projectWizard || !state.projectWizard.setupItems) return;
      state.projectWizard.setupItems.forEach((it, idx) => {
        const titleEl = root.querySelector('.setup-title[data-idx="' + idx + '"]');
        const phaseEl = root.querySelector('.setup-phase[data-idx="' + idx + '"]');
        const assEl = root.querySelector('.setup-assignee[data-idx="' + idx + '"]');
        if (titleEl) it.title = titleEl.value;
        if (phaseEl) it.phase = phaseEl.value;
        if (assEl) it.assignee_id = assEl.value;
        if (it.kind === "milestone") {
          const tEl = root.querySelector('.setup-target[data-idx="' + idx + '"]');
          if (tEl) { it.target_date = tEl.value; it.start_date = tEl.value; it.due_date = tEl.value; }
          it.estimated_hours = 0;
        } else {
          const sEl = root.querySelector('.setup-start[data-idx="' + idx + '"]');
          const dEl = root.querySelector('.setup-due[data-idx="' + idx + '"]');
          const hEl = root.querySelector('.setup-hours[data-idx="' + idx + '"]');
          if (sEl) it.start_date = sEl.value;
          if (dEl) { it.due_date = dEl.value; it.target_date = dEl.value; }
          if (hEl) it.estimated_hours = Math.max(0, Number(hEl.value) || 0);
        }
      });
    };

    if (state.projectWizard && state.projectWizard.step === 3) {
      const cp = state.projectWizard.createdProject;
      root.querySelectorAll(".setup-kind").forEach((sel) => {
        sel.onchange = () => {
          syncSetupItemsFromDom();
          const idx = Number(sel.getAttribute("data-idx"));
          const it = state.projectWizard.setupItems[idx];
          if (it) {
            it.kind = sel.value;
            if (it.kind === "milestone") {
              it.estimated_hours = 0;
              it.target_date = it.due_date || cp.start_date;
              it.start_date = it.target_date;
              it.due_date = it.target_date;
            } else if (!it.estimated_hours) {
              it.estimated_hours = 16;
            }
            render();
          }
        };
      });
      root.querySelectorAll(".setup-remove").forEach((btn) => {
        btn.onclick = () => {
          syncSetupItemsFromDom();
          const idx = Number(btn.getAttribute("data-idx"));
          state.projectWizard.setupItems.splice(idx, 1);
          render();
        };
      });
      const btnAddMile = document.getElementById("btn-setup-add-mile");
      if (btnAddMile) btnAddMile.onclick = () => {
        syncSetupItemsFromDom();
        state.projectWizard.setupItems.push({
          kind: "milestone",
          title: "",
          phase: "Milestone",
          target_date: cp.end_date || getTodayStr(),
          start_date: cp.end_date || getTodayStr(),
          due_date: cp.end_date || getTodayStr(),
          estimated_hours: 0,
          assignee_id: cp.lead_id || ws.currentUser.id,
          priority: "high"
        });
        render();
      };
      const btnAddDeliv = document.getElementById("btn-setup-add-deliv");
      if (btnAddDeliv) btnAddDeliv.onclick = () => {
        syncSetupItemsFromDom();
        state.projectWizard.setupItems.push({
          kind: "deliverable",
          title: "",
          phase: "Execution",
          target_date: cp.end_date || getTodayStr(),
          start_date: cp.start_date || getTodayStr(),
          due_date: cp.end_date || getTodayStr(),
          estimated_hours: 24,
          assignee_id: cp.lead_id || ws.currentUser.id,
          priority: "medium"
        });
        render();
      };
      const btnStarter = document.getElementById("btn-setup-starter");
      if (btnStarter) btnStarter.onclick = () => {
        state.projectWizard.setupItems = buildStarterSetupItems(cp, ws);
        state.projectWizard.error = null;
        render();
      };
      const btnSkip = document.getElementById("btn-setup-skip");
      if (btnSkip) btnSkip.onclick = () => {
        state.projectWizard = null;
        showToast("Project saved — you can add milestones anytime from Project Details");
        render();
      };

      const step3Form = document.getElementById("proj-step3-form");
      if (step3Form) {
        step3Form.onsubmit = async (e) => {
          e.preventDefault();
          syncSetupItemsFromDom();
          const items = state.projectWizard.setupItems;
          if (!items.length) {
            state.projectWizard.error = "Add at least one milestone or deliverable, or click Skip for Now.";
            render();
            return;
          }
          for (let i = 0; i < items.length; i++) {
            const it = items[i];
            if (!it.title || !it.title.trim()) {
              state.projectWizard.error = "Item #" + (i + 1) + " requires a title.";
              render();
              return;
            }
            if (it.kind !== "milestone" && it.due_date < it.start_date) {
              state.projectWizard.error = 'Deliverable "' + it.title + '" due date cannot be earlier than start date.';
              render();
              return;
            }
          }
          state.projectWizard.submitting = true;
          state.projectWizard.error = null;
          render();
          try {
            const payloadItems = items.map((it) => ({
              item_type: it.kind,
              kind: it.kind,
              title: it.title.trim(),
              phase_tag: (it.phase || "").trim() || (it.kind === "milestone" ? "Milestone" : "Deliverable"),
              target_date: it.target_date,
              start_date: it.start_date,
              due_date: it.due_date,
              estimated_hours: it.kind === "milestone" ? 0 : it.estimated_hours,
              assignee_id: it.assignee_id,
              priority: it.priority
            }));
            const res = await apiFetch("/api/projects/" + cp.id + "/setup-items", {
              method: "POST",
              body: JSON.stringify({ items: payloadItems })
            });
            state.workspace = res.workspace;
            state.selectedProjectId = cp.id;
            state.projectWizard = null;
            state.activeView = "gantt";
            showToast("Linked " + (res.created_ids ? res.created_ids.length : items.length) + " item(s) to " + cp.code + " in Gantt");
            render();
          } catch (err) {
            state.projectWizard.submitting = false;
            state.projectWizard.error = err.message;
            render();
          }
        };
      }
    }

    // Capacity Planning handlers
    root.querySelectorAll("[data-cap-sec]").forEach((btn) => {
      btn.onclick = () => {
        state.capSection = btn.getAttribute("data-cap-sec");
        render();
      };
    });
    const capPrev = document.getElementById("btn-cap-prev-wk");
    if (capPrev) capPrev.onclick = () => { state.capWeekOffset -= 1; render(); };
    const capCur = document.getElementById("btn-cap-cur-wk");
    if (capCur) capCur.onclick = () => { state.capWeekOffset = 0; render(); };
    const capNext = document.getElementById("btn-cap-next-wk");
    if (capNext) capNext.onclick = () => { state.capWeekOffset += 1; render(); };
    const capMemSel = document.getElementById("cap-member-filter");
    if (capMemSel) capMemSel.onchange = (e) => { state.capMemberFilter = e.target.value; render(); };

    const capNewBtn = document.getElementById("btn-cap-new-alloc");
    if (capNewBtn) capNewBtn.onclick = () => { state.allocationModal = { allocation: null }; render(); };
    root.querySelectorAll("[data-cap-open-modal]").forEach((b) => {
      b.onclick = () => { state.allocationModal = { allocation: null }; render(); };
    });
    root.querySelectorAll("[data-cap-alloc-member]").forEach((b) => {
      b.onclick = () => {
        state.allocationModal = { allocation: null, presetMemberId: b.getAttribute("data-cap-alloc-member") };
        render();
      };
    });
    root.querySelectorAll("[data-cap-alloc-proj]").forEach((b) => {
      b.onclick = () => {
        state.allocationModal = { allocation: null, presetProjectId: b.getAttribute("data-cap-alloc-proj") };
        render();
      };
    });
    root.querySelectorAll("[data-cap-edit]").forEach((b) => {
      b.onclick = () => {
        const aid = b.getAttribute("data-cap-edit");
        const alloc = (ws.allocations || []).find((a) => a.id === aid) || null;
        if (alloc) { state.allocationModal = { allocation: alloc }; render(); }
      };
    });
    root.querySelectorAll("[data-cap-del]").forEach((b) => {
      b.onclick = async () => {
        const aid = b.getAttribute("data-cap-del");
        try {
          const res = await apiFetch("/api/capacity/allocations/" + aid, { method: "DELETE" });
          applyWriteResponse(res, { entity: "allocation" });
          showToast("Planned allocation removed");
          render();
        } catch (err) { showToast(err.message); }
      };
    });

    // Allocation Modal handlers
    const amBg = document.getElementById("alloc-modal-bg");
    if (amBg) amBg.onclick = (e) => { if (e.target === amBg) { state.allocationModal = null; render(); } };
    const closeAM = document.getElementById("btn-close-alloc-modal");
    if (closeAM) closeAM.onclick = () => { state.allocationModal = null; render(); };
    const cancelAM = document.getElementById("btn-cancel-alloc");
    if (cancelAM) cancelAM.onclick = () => { state.allocationModal = null; render(); };
    const delAM = document.getElementById("btn-del-alloc-modal");
    if (delAM && state.allocationModal && state.allocationModal.allocation) {
      delAM.onclick = async () => {
        try {
          const res = await apiFetch("/api/capacity/allocations/" + state.allocationModal.allocation.id, { method: "DELETE" });
          applyWriteResponse(res, { entity: "allocation" });
          state.allocationModal = null;
          showToast("Planned allocation removed");
          render();
        } catch (err) { showToast(err.message); }
      };
    }

    const amForm = document.getElementById("alloc-modal-form");
    if (amForm) {
      const updateLoadPreview = () => {
        const prevEl = document.getElementById("am-load-preview");
        if (!prevEl) return;
        const mid = document.getElementById("am-member").value;
        const hrs = Number(document.getElementById("am-hours").value) || 0;
        const existingId = state.allocationModal && state.allocationModal.allocation ? state.allocationModal.allocation.id : null;
        const mem = ws.team.find((m) => m.id === mid);
        const capDay = mem ? Math.round((Number(mem.capacity_hours || 40) / 5) * 10) / 10 : 8.0;
        const otherAllocs = (ws.allocations || []).filter((a) => a.member_id === mid && a.id !== existingId);
        const otherSum = Math.round(otherAllocs.reduce((s, a) => s + Number(a.daily_hours || 0), 0) * 10) / 10;
        const newTotal = Math.round((otherSum + hrs) * 10) / 10;
        const over = newTotal > capDay + 0.01;
        const pMap = new Map(ws.projects.map((p) => [p.id, p]));
        const otherList = otherAllocs.length
          ? otherAllocs.map((a) => {
              const p = pMap.get(a.project_id);
              return esc(p ? p.code : a.project_id) + " (" + Number(a.daily_hours).toFixed(1) + "h/d)";
            }).join(", ")
          : "No other active project allocations";
        prevEl.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <span><strong>Multi-Project Daily Load:</strong> <span class="mono">${otherSum.toFixed(1)}h</span> existing + <span class="mono">${hrs.toFixed(1)}h</span> this = <strong class="mono" style="color:${over ? "var(--ax-red)" : "var(--ax-green)"};">${newTotal.toFixed(1)}h/d</strong></span>
            <span class="mono" style="color:${over ? "var(--ax-red)" : "var(--ax-subtle)"};font-weight:700;">${over ? "Exceeds " + capDay.toFixed(1) + "h/d cap by +" + (newTotal - capDay).toFixed(1) + "h" : "Within " + capDay.toFixed(1) + "h/d cap"}</span>
          </div>
          <div style="margin-top:4px;font-size:11.5px;color:var(--ax-subtle);">Other projects: ${otherList}</div>
        `;
      };
      const amMemEl = document.getElementById("am-member");
      const amHrsEl = document.getElementById("am-hours");
      if (amMemEl) amMemEl.onchange = updateLoadPreview;
      if (amHrsEl) amHrsEl.oninput = updateLoadPreview;
      updateLoadPreview();

      amForm.onsubmit = async (e) => {
        e.preventDefault();
        const workDays = Array.from(root.querySelectorAll(".am-wd-chk:checked")).map((c) => c.value).join(",");
        if (!workDays) {
          showToast("Select at least one active workday.");
          return;
        }
        const payload = {
          member_id: document.getElementById("am-member").value,
          project_id: document.getElementById("am-project").value,
          daily_hours: Number(document.getElementById("am-hours").value),
          start_date: document.getElementById("am-start").value,
          end_date: document.getElementById("am-end").value,
          work_days: workDays,
          role_label: document.getElementById("am-role").value.trim(),
          notes: document.getElementById("am-notes").value.trim()
        };
        try {
          const existing = state.allocationModal && state.allocationModal.allocation;
          const res = existing
            ? await apiFetch("/api/capacity/allocations/" + existing.id, { method: "PATCH", body: JSON.stringify(payload) })
            : await apiFetch("/api/capacity/allocations", { method: "POST", body: JSON.stringify(payload) });
          applyWriteResponse(res, { entity: "allocation" });
          state.allocationModal = null;
          showToast(existing ? "Planned allocation updated" : "Employee allocated to project");
          render();
        } catch (err) { showToast(err.message); }
      };
    }
  }

  async function moveTaskStage(taskId, newStatus) {
    if (!state.workspace) return;
    const t = state.workspace.tasks.find((x) => x.id === taskId);
    if (!t || t.status === newStatus) return;
    t.status = newStatus;
    if (newStatus === "completed") t.progress = 100;
    if (Array.isArray(state.boardServerTasks)) {
      const st = state.boardServerTasks.find((x) => x.id === taskId);
      if (st) {
        st.status = newStatus;
        if (newStatus === "completed") st.progress = 100;
      }
    }
    render();
    try {
      const res = await apiFetch("/api/tasks/" + taskId, {
        method: "PATCH",
        body: JSON.stringify({ status: newStatus })
      });
      applyWriteResponse(res, { entity: "task" });
      state.boardServerTasks = null;
      const cols = window.AxitexEnterprise ? window.AxitexEnterprise.getStatusesForProject(state.workspace, t.project_id) : COLUMNS;
      const col = cols.find((c) => (c.key || c.id) === newStatus);
      showToast('Moved "' + t.title + '" to ' + (col ? col.label : newStatus));
      render();
      if (state.activeView === "board") refreshBoardTasksFromDb();
    } catch (err) {
      showToast(err.message);
      await loadWorkspace();
    }
  }

  async function sendAiPrompt(prompt) {
    if (state.aiLoading) return;
    const ts = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    const history = state.aiMessages.map((m) => ({ role: m.role, content: m.content }));
    state.aiMessages.push({ id: "u-" + Date.now(), role: "user", content: prompt, timestamp: ts });
    saveAiChat();
    state.aiLoading = true;
    state.aiError = null;
    render();
    try {
      const res = await apiFetch("/api/ai/chat", {
        method: "POST",
        body: JSON.stringify({ message: prompt, history })
      });
      state.aiMessages.push({
        id: "a-" + Date.now(),
        role: "assistant",
        content: res.reply,
        highlights: res.highlights || [],
        options: res.options || [],
        suggestedTasks: res.suggestedTasks || [],
        timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      });
    } catch (err) {
      state.aiError = err.message;
    } finally {
      state.aiLoading = false;
      saveAiChat();
      render();
    }
  }

  document.addEventListener("click", (e) => {
    if (!state.boardAssigneeOpen) return;
    const msWrap = document.getElementById("kanban-assignee-ms");
    if (msWrap && !msWrap.contains(e.target)) {
      state.boardAssigneeOpen = false;
      render();
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && state.boardAssigneeOpen) {
      state.boardAssigneeOpen = false;
      render();
    }
  });

  function render() {
    const root = document.getElementById("axitex-root");
    if (!root) return;
    if (state.showIntro) {
      renderFluidScreen(root);
      return;
    }
    teardownFluid();
    if (!state.currentUser) {
      renderAuthScreen(root);
      return;
    }
    renderWorkspace(root);
  }

  // Boot app
  render();
  fetchAuthStatus();
})();
"""
