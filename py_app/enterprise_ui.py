"""Enterprise UI module (F1-F10) loaded alongside client_app.py."""

ENTERPRISE_UI_JS = r"""
window.AxitexEnterprise = (function() {
  "use strict";

  function can(ws, perm, projectId) {
    if (!ws || !ws.currentUser) return false;
    if (ws.currentUser.workspace_role === "admin" || ws.currentUser.role_type === "admin") return true;
    if (projectId && ws.currentUser.project_roles && ws.currentUser.project_roles[projectId]) {
      const pRole = ws.currentUser.project_roles[projectId];
      const matrix = ws.permissionMatrix || {};
      if (matrix[pRole] && perm in matrix[pRole]) return Boolean(matrix[pRole][perm]);
    }
    const perms = ws.currentUser.permissions || {};
    return Boolean(perms[perm]);
  }

  function addDaysIso(iso, delta) {
    const d = new Date((iso || new Date().toISOString().slice(0, 10)) + "T00:00:00Z");
    d.setUTCDate(d.getUTCDate() + (delta || 0));
    return d.toISOString().slice(0, 10);
  }

  function formatBytes(bytes) {
    const n = Number(bytes || 0);
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
    return (n / (1024 * 1024)).toFixed(2) + " MB";
  }

  function highlightMentions(esc, text) {
    return esc(text).replace(/@([A-Za-z0-9._-]+)/g, '<span class="mention-pill">@$1</span>');
  }

  function getStatusesForProject(ws, projectId) {
    if (projectId && projectId !== "all" && ws.workflowsByProject && ws.workflowsByProject[projectId]) {
      return ws.workflowsByProject[projectId].statuses || ws.defaultWorkflowStatuses || [];
    }
    return ws.defaultWorkflowStatuses || [
      { key: "backlog", label: "Backlog", hint: "Queued scope" },
      { key: "planned", label: "Planned", hint: "Ready for sprint" },
      { key: "in_progress", label: "In Progress", hint: "Active delivery" },
      { key: "in_review", label: "In Review", hint: "QA & sign-off" },
      { key: "completed", label: "Completed", hint: "Shipped" }
    ];
  }

  // ==================== TASK MODAL (F1, F2, F3, F5, F6) ====================

  function renderTaskModal(ctx, ws) {
    const { state, esc, TODAY_STR } = ctx;
    if (!state.taskModal) return "";
    const t = state.taskModal.task;
    const tab = state.taskModal.tab || "overview";
    const details = state.taskModal.details || null;
    const defP = t ? t.project_id : (state.selectedProjectId !== "all" ? state.selectedProjectId : (ws.projects[0] ? ws.projects[0].id : ""));
    const projCustomFields = (ws.customFieldsByProject && ws.customFieldsByProject[defP]) || [];
    const projStatuses = getStatusesForProject(ws, defP);
    const parentCandidates = ws.tasks.filter((x) => (!t || x.id !== t.id) && x.project_id === defP && !x.parent_task_id);
    const canEdit = can(ws, "task.edit", defP);
    const canDel = can(ws, "task.delete", defP);
    const canComment = can(ws, "task.comment", defP);
    const canUpload = can(ws, "attachment.upload", defP);
    const curCustomVals = (t && t.custom_values) ? t.custom_values : {};

    const tabsHtml = t ? `
      <div class="modal-tabs">
        <button type="button" class="modal-tab ${tab === "overview" ? "active" : ""}" data-tm-tab="overview">Overview &amp; Fields</button>
        <button type="button" class="modal-tab ${tab === "subtasks" ? "active" : ""}" data-tm-tab="subtasks">Subtasks &amp; Checklist (${details ? details.subtasks.length + details.checklist.length : ((t.subtask_count || 0) + (t.checklist_total || 0))})</button>
        <button type="button" class="modal-tab ${tab === "comments" ? "active" : ""}" data-tm-tab="comments">Comments (${details ? details.comments.length : (t.comment_count || 0)})</button>
        <button type="button" class="modal-tab ${tab === "attachments" ? "active" : ""}" data-tm-tab="attachments">Attachments (${details ? details.attachments.length : (t.attachment_count || 0)})</button>
        <button type="button" class="modal-tab ${tab === "links" ? "active" : ""}" data-tm-tab="links">Git &amp; Google</button>
      </div>
    ` : "";

    let bodyHtml = "";
    if (tab === "overview" || !t) {
      const cfHtml = projCustomFields.length ? `
        <div style="padding-top:10px;border-top:1px solid var(--ax-divider);">
          <div style="font-size:12px;font-weight:700;color:var(--ax-maroon);margin-bottom:8px;">Project Custom Fields</div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
            ${projCustomFields.map((cf) => {
              const val = curCustomVals[cf.field_key] !== undefined ? curCustomVals[cf.field_key] : "";
              if (cf.field_type === "dropdown") {
                return `
                  <div>
                    <label class="label">${esc(cf.name)}${cf.required ? " *" : ""}</label>
                    <select class="select tm-cf-input" data-cf-key="${esc(cf.field_key)}">
                      <option value="">-- Select --</option>
                      ${(cf.options || []).map((o) => `<option value="${esc(o)}" ${String(val) === String(o) ? "selected" : ""}>${esc(o)}</option>`).join("")}
                    </select>
                  </div>
                `;
              }
              const itype = cf.field_type === "number" ? "number" : (cf.field_type === "date" ? "date" : "text");
              return `
                <div>
                  <label class="label">${esc(cf.name)}${cf.required ? " *" : ""}</label>
                  <input class="input tm-cf-input ${itype !== "text" ? "mono" : ""}" type="${itype}" data-cf-key="${esc(cf.field_key)}" value="${esc(val)}" />
                </div>
              `;
            }).join("")}
          </div>
        </div>
      ` : "";

      bodyHtml = `
        <form id="task-modal-form" style="padding:20px 24px;display:flex;flex-direction:column;gap:14px;">
          <div>
            <label class="label">Task Title</label>
            <input id="tm-title" class="input" required value="${esc(t ? t.title : "")}" placeholder="e.g., Finalize Power BI connector" />
          </div>
          <div>
            <label class="label">Description</label>
            <textarea id="tm-desc" class="textarea" rows="2" placeholder="Scope and acceptance criteria...">${esc(t ? t.description : "")}</textarea>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
            <div>
              <label class="label">Project</label>
              <select id="tm-proj" class="select">
                ${ws.projects.map((p) => `<option value="${esc(p.id)}" ${defP === p.id ? "selected" : ""}>${esc(p.code)} &middot; ${esc(p.name)}</option>`).join("")}
              </select>
            </div>
            <div>
              <label class="label">Parent Task (Optional Subtask)</label>
              <select id="tm-parent" class="select">
                <option value="">None (Top-Level Task)</option>
                ${parentCandidates.map((pt) => `<option value="${esc(pt.id)}" ${t && t.parent_task_id === pt.id ? "selected" : ""}>${esc(pt.title)}</option>`).join("")}
              </select>
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
            <div>
              <label class="label">Assignee</label>
              <select id="tm-assignee" class="select">
                ${ws.team.map((m) => `<option value="${esc(m.id)}" ${(t ? t.assignee_id : ws.currentUser.id) === m.id ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
              </select>
            </div>
            <div>
              <label class="label">Reviewer (Optional)</label>
              <select id="tm-reviewer" class="select">
                <option value="">Unassigned</option>
                ${ws.team.map((m) => `<option value="${esc(m.id)}" ${t && t.reviewer_id === m.id ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
              </select>
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;">
            <div>
              <label class="label">Stage</label>
              <select id="tm-status" class="select">
                ${projStatuses.map((c) => `<option value="${esc(c.key)}" ${(t ? t.status : projStatuses[0].key) === c.key ? "selected" : ""}>${esc(c.label)}</option>`).join("")}
                <option value="cancelled" ${(t && t.status === "cancelled") ? "selected" : ""}>Cancelled (excluded)</option>
              </select>
            </div>
            <div>
              <label class="label">Priority</label>
              <select id="tm-priority" class="select">
                ${["low", "medium", "high", "critical"].map((p) => `<option value="${p}" ${(t ? t.priority : "medium") === p ? "selected" : ""}>${p.charAt(0).toUpperCase() + p.slice(1)}</option>`).join("")}
              </select>
            </div>
            <div>
              <label class="label">Est. Effort (Hours)</label>
              <input id="tm-hours" class="input mono" type="number" min="0" step="0.5" value="${t ? t.estimated_hours : 12}" />
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
            <div>
              <label class="label">Start Date</label>
              <input id="tm-start" class="input mono" type="date" value="${esc(t ? t.start_date : TODAY_STR)}" />
            </div>
            <div>
              <label class="label">Due Date</label>
              <input id="tm-due" class="input mono" type="date" value="${esc(t ? t.due_date : addDaysIso(TODAY_STR, 7))}" />
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;align-items:center;">
            <div>
              <label class="label">Progress (<span id="tm-prog-val">${t ? t.progress : 0}</span>%)</label>
              <input id="tm-prog" type="range" min="0" max="100" step="5" value="${t ? t.progress : 0}" style="width:100%;accent-color:var(--ax-maroon);" />
            </div>
            <div>
              <label class="label">Tags</label>
              <input id="tm-tags" class="input" value="${esc(t ? t.tags : "Engineering")}" />
            </div>
          </div>
          <label style="display:inline-flex;align-items:center;gap:8px;font-size:12.5px;color:var(--ax-muted);cursor:pointer;">
            <input id="tm-mile" type="checkbox" ${t && t.is_milestone ? "checked" : ""} style="accent-color:var(--ax-orange);" /> Mark as Gantt Milestone
          </label>
          ${cfHtml}
          <div style="padding-top:14px;border-top:1px solid var(--ax-divider);display:flex;justify-content:space-between;align-items:center;">
            ${t && canDel ? `<button type="button" id="btn-del-task" class="btn btn-danger">Delete Task</button>` : `<span></span>`}
            <div style="display:flex;gap:8px;">
              <button type="button" class="btn btn-ghost" id="btn-cancel-task">Cancel</button>
              ${(!t || canEdit) ? `<button type="submit" class="btn btn-primary">${t ? "Save Changes" : "Create Task"}</button>` : ""}
            </div>
          </div>
        </form>
      `;
    } else if (tab === "subtasks" && t) {
      const subtasks = details ? details.subtasks : ws.tasks.filter((x) => x.parent_task_id === t.id);
      const checklist = details ? details.checklist : (ws.checklistItems || []).filter((c) => c.task_id === t.id);
      const memberMap = new Map(ws.team.map((m) => [m.id, m]));
      bodyHtml = `
        <div style="padding:20px 24px;display:flex;flex-direction:column;gap:18px;">
          <div class="formula-box">
            <strong>Effort-Weighted Rollup:</strong> Current parent progress is <span class="mono" style="color:var(--ax-maroon);font-weight:700;">${t.progress}%</span>. Completing subtasks and checklist items automatically rolls progress up to this task and its project.
          </div>

          <div>
            <div style="font-size:13px;font-weight:700;margin-bottom:8px;">Child Tasks (Subtasks) &middot; ${subtasks.length}</div>
            <div style="display:flex;flex-direction:column;gap:6px;margin-bottom:10px;">
              ${subtasks.length === 0 ? `<div style="font-size:12px;color:var(--ax-subtle);">No subtasks yet.</div>` : subtasks.map((st) => {
                const sm = memberMap.get(st.assignee_id);
                return `
                  <div class="chk-row">
                    <div style="min-width:0;flex:1;">
                      <button type="button" class="btn-icon" data-open-subtask="${esc(st.id)}" style="padding:0;font-size:13px;font-weight:600;color:var(--ax-charcoal);text-align:left;">${esc(st.title)}</button>
                      <div class="mono" style="font-size:11px;color:var(--ax-subtle);">${esc(st.status)} &middot; ${st.progress}% &middot; ${st.estimated_hours}h &middot; ${esc(sm ? sm.name : "")}</div>
                    </div>
                    <span class="mono" style="font-size:12px;font-weight:700;color:var(--ax-maroon);">${st.progress}%</span>
                  </div>
                `;
              }).join("")}
            </div>
            ${can(ws, "task.create", t.project_id) ? `
              <form id="tm-subtask-form" style="display:grid;grid-template-columns:1fr 130px 76px auto;gap:6px;">
                <input id="tm-sub-title" class="input" required placeholder="Add child subtask..." style="padding:7px 9px;font-size:12.5px;" />
                <select id="tm-sub-assignee" class="select" style="padding:7px 8px;font-size:12px;">
                  ${ws.team.map((m) => `<option value="${esc(m.id)}" ${m.id === ws.currentUser.id ? "selected" : ""}>${esc(m.name.split(" ")[0])}</option>`).join("")}
                </select>
                <input id="tm-sub-hours" class="input mono" type="number" min="0.5" step="0.5" value="4" style="padding:7px 8px;font-size:12px;" title="Est hours" />
                <button type="submit" class="btn btn-soft" style="padding:7px 11px;font-size:12px;">+ Subtask</button>
              </form>
            ` : ""}
          </div>

          <div style="padding-top:12px;border-top:1px solid var(--ax-divider);">
            <div style="font-size:13px;font-weight:700;margin-bottom:8px;">Tick-Box Checklist &middot; ${checklist.filter((c) => c.is_done).length}/${checklist.length}</div>
            <div style="display:flex;flex-direction:column;gap:6px;margin-bottom:10px;">
              ${checklist.length === 0 ? `<div style="font-size:12px;color:var(--ax-subtle);">No checklist items yet.</div>` : checklist.map((ci) => {
                const cm = memberMap.get(ci.assignee_id);
                return `
                  <div class="chk-row ${ci.is_done ? "done" : ""}">
                    <label style="display:flex;align-items:center;gap:8px;flex:1;min-width:0;cursor:pointer;">
                      <input type="checkbox" class="tm-chk-toggle" data-chk-id="${esc(ci.id)}" ${ci.is_done ? "checked" : ""} ${canEdit ? "" : "disabled"} style="accent-color:var(--ax-maroon);" />
                      <span class="chk-title truncate" style="font-size:13px;font-weight:500;">${esc(ci.title)}</span>
                    </label>
                    <div style="display:flex;align-items:center;gap:8px;flex-shrink:0;">
                      ${cm ? `<span class="meta-pill">${esc(cm.initials)}</span>` : ""}
                      ${ci.due_date ? `<span class="mono" style="font-size:11px;color:var(--ax-subtle);">${esc(ci.due_date)}</span>` : ""}
                      ${canEdit ? `<button type="button" class="btn-icon tm-chk-del" data-chk-id="${esc(ci.id)}" style="color:var(--ax-red);">&times;</button>` : ""}
                    </div>
                  </div>
                `;
              }).join("")}
            </div>
            ${canEdit ? `
              <form id="tm-chk-form" style="display:grid;grid-template-columns:1fr 120px 130px auto;gap:6px;">
                <input id="tm-chk-title" class="input" required placeholder="Add checklist item..." style="padding:7px 9px;font-size:12.5px;" />
                <select id="tm-chk-assignee" class="select" style="padding:7px 8px;font-size:12px;">
                  <option value="">Assignee</option>
                  ${ws.team.map((m) => `<option value="${esc(m.id)}">${esc(m.name.split(" ")[0])}</option>`).join("")}
                </select>
                <input id="tm-chk-due" class="input mono" type="date" style="padding:7px 8px;font-size:12px;" />
                <button type="submit" class="btn btn-primary" style="padding:7px 11px;font-size:12px;">+ Item</button>
              </form>
            ` : ""}
          </div>
        </div>
      `;
    } else if (tab === "comments" && t) {
      const comments = details ? details.comments : [];
      const memberMap = new Map(ws.team.map((m) => [m.id, m]));
      const proj = ws.projects.find((p) => p.id === t.project_id);
      const visibleMemberIds = new Set(proj ? (proj.member_ids || []) : []);
      const mentionable = ws.team.filter((m) => m.workspace_role === "admin" || visibleMemberIds.has(m.id));
      bodyHtml = `
        <div style="padding:20px 24px;display:flex;flex-direction:column;gap:14px;">
          <div style="font-size:12px;color:var(--ax-subtle);">
            Use <span class="mono">@login_id</span> to notify teammates with access to this project:
            ${mentionable.map((m) => `<button type="button" class="meta-pill" data-insert-mention="${esc(m.login_id)}" style="border:none;cursor:pointer;margin-left:4px;">@${esc(m.login_id)}</button>`).join("")}
          </div>
          <div style="display:flex;flex-direction:column;gap:10px;max-height:300px;overflow-y:auto;">
            ${!details ? `<div style="font-size:12px;color:var(--ax-subtle);">Loading comments...</div>` : comments.length === 0 ? `<div style="font-size:12.5px;color:var(--ax-subtle);padding:14px;text-align:center;">No comments on this task yet.</div>` : comments.map((c) => {
              const au = memberMap.get(c.author_id);
              const isOwn = c.author_id === ws.currentUser.id;
              return `
                <div class="cmt-item">
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                    <div style="display:flex;align-items:center;gap:8px;font-size:12px;">
                      <span class="avatar" style="width:22px;height:22px;font-size:9.5px;background:${esc(au ? au.avatar_bg : "#57534E")};">${esc(au ? au.initials : "?")}</span>
                      <strong>${esc(au ? au.name : c.author_id)}</strong>
                      <span class="mono" style="color:var(--ax-faint);">${esc((c.created_at || "").replace("T", " ").slice(0, 16))}</span>
                      ${c.source === "email" ? `<span class="meta-pill">via Email</span>` : ""}
                      ${c.edited_at ? `<span class="meta-pill">edited</span>` : ""}
                    </div>
                    <div style="display:flex;gap:4px;">
                      ${isOwn ? `<button type="button" class="btn-icon tm-cmt-edit" data-cmt-id="${esc(c.id)}" data-cmt-body="${esc(c.body)}" style="font-size:11px;">Edit</button>` : ""}
                      ${(isOwn || canDel) ? `<button type="button" class="btn-icon tm-cmt-del" data-cmt-id="${esc(c.id)}" style="color:var(--ax-red);">&times;</button>` : ""}
                    </div>
                  </div>
                  <div style="font-size:13px;line-height:1.5;color:var(--ax-charcoal);">${highlightMentions(esc, c.body)}</div>
                </div>
              `;
            }).join("")}
          </div>
          ${canComment ? `
            <form id="tm-cmt-form" style="display:flex;flex-direction:column;gap:8px;padding-top:10px;border-top:1px solid var(--ax-divider);">
              <textarea id="tm-cmt-body" class="textarea" rows="2" required placeholder="Write a comment... mention teammates with @login_id"></textarea>
              <div style="display:flex;justify-content:flex-end;">
                <button type="submit" class="btn btn-primary" style="padding:7px 14px;font-size:12px;">Post Comment</button>
              </div>
            </form>
          ` : `<div style="font-size:12px;color:var(--ax-subtle);">Read-only access: commenting is disabled.</div>`}
        </div>
      `;
    } else if (tab === "attachments" && t) {
      const atts = details ? details.attachments : [];
      bodyHtml = `
        <div style="padding:20px 24px;display:flex;flex-direction:column;gap:14px;">
          <div style="font-size:12px;color:var(--ax-subtle);">
            Files are stored outside SQLite, validated by size (max 10 MB) and allowlisted types, and scanned for malware/EICAR before storage.
          </div>
          <div style="display:flex;flex-direction:column;gap:8px;">
            ${!details ? `<div style="font-size:12px;color:var(--ax-subtle);">Loading attachments...</div>` : atts.length === 0 ? `<div style="font-size:12.5px;color:var(--ax-subtle);padding:14px;text-align:center;">No files attached yet.</div>` : atts.map((a) => `
              <div class="att-chip">
                <div style="min-width:0;flex:1;">
                  <div class="truncate" style="font-size:13px;font-weight:600;">${esc(a.original_name)}</div>
                  <div class="mono" style="font-size:11px;color:var(--ax-subtle);">${formatBytes(a.size_bytes)} &middot; ${esc(a.mime_type)}</div>
                </div>
                <div style="display:flex;align-items:center;gap:8px;flex-shrink:0;">
                  <span class="scan-badge">${esc(a.scan_status)}</span>
                  <button type="button" class="btn btn-ghost tm-att-dl" data-att-id="${esc(a.id)}" data-att-name="${esc(a.original_name)}" style="padding:5px 10px;font-size:11.5px;">Download</button>
                  ${(a.uploader_id === ws.currentUser.id || canDel) ? `<button type="button" class="btn-icon tm-att-del" data-att-id="${esc(a.id)}" style="color:var(--ax-red);">&times;</button>` : ""}
                </div>
              </div>
            `).join("")}
          </div>
          ${canUpload ? `
            <form id="tm-att-form" style="padding:12px;border:1px dashed var(--ax-border);border-radius:10px;background:var(--ax-canvas);display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
              <input id="tm-att-file" type="file" required style="font-size:12px;" />
              <button type="submit" class="btn btn-primary" style="padding:7px 14px;font-size:12px;">Upload &amp; Scan</button>
            </form>
          ` : ""}
        </div>
      `;
    } else if (tab === "links" && t) {
      const gits = details ? details.git_links : [];
      const exts = details ? details.external_links : [];
      const calUrl = details ? details.google_calendar_url : "#";
      bodyHtml = `
        <div style="padding:20px 24px;display:flex;flex-direction:column;gap:16px;">
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <a class="btn btn-soft" href="${esc(calUrl)}" target="_blank" rel="noopener noreferrer" style="text-decoration:none;">Add to Google Calendar</a>
            <button type="button" id="tm-btn-ics" class="btn btn-ghost">Download .ics Event</button>
          </div>
          <div>
            <div style="font-size:13px;font-weight:700;margin-bottom:8px;">GitHub / GitLab Commits &amp; Pull Requests (${gits.length})</div>
            <div style="display:flex;flex-direction:column;gap:6px;margin-bottom:10px;">
              ${gits.length === 0 ? `<div style="font-size:12px;color:var(--ax-subtle);">No Git links yet. Mention <span class="mono">${esc(t.id)}</span> in commit/PR messages or link manually below.</div>` : gits.map((g) => `
                <div class="att-chip">
                  <div style="min-width:0;flex:1;">
                    <div class="truncate" style="font-size:12.5px;font-weight:600;"><span class="meta-pill">${esc(g.provider.toUpperCase())} ${esc(g.link_type.toUpperCase())}</span> ${esc(g.ref_id)} &middot; ${esc(g.title)}</div>
                    <div class="mono" style="font-size:11px;color:var(--ax-subtle);">${esc(g.repo)} &middot; ${esc(g.status)}</div>
                  </div>
                  ${g.url ? `<a href="${esc(g.url)}" target="_blank" rel="noopener noreferrer" class="btn btn-ghost" style="padding:4px 9px;font-size:11px;text-decoration:none;">Open</a>` : ""}
                  <button type="button" class="btn-icon tm-git-del" data-git-id="${esc(g.id)}" style="color:var(--ax-red);">&times;</button>
                </div>
              `).join("")}
            </div>
            ${canEdit ? `
              <form id="tm-git-form" style="display:grid;grid-template-columns:100px 90px 1fr 1fr auto;gap:6px;">
                <select id="tm-git-prov" class="select" style="padding:6px 8px;font-size:12px;"><option value="github">GitHub</option><option value="gitlab">GitLab</option></select>
                <input id="tm-git-ref" class="input mono" required placeholder="#145" style="padding:6px 8px;font-size:12px;" />
                <input id="tm-git-title" class="input" required placeholder="PR or commit title..." style="padding:6px 8px;font-size:12px;" />
                <input id="tm-git-url" class="input" placeholder="https://..." style="padding:6px 8px;font-size:12px;" />
                <button type="submit" class="btn btn-soft" style="padding:6px 10px;font-size:12px;">+ Link</button>
              </form>
            ` : ""}
          </div>
          <div style="padding-top:12px;border-top:1px solid var(--ax-divider);">
            <div style="font-size:13px;font-weight:700;margin-bottom:8px;">Google Drive &amp; External Links (${exts.length})</div>
            <div style="display:flex;flex-direction:column;gap:6px;margin-bottom:10px;">
              ${exts.length === 0 ? `<div style="font-size:12px;color:var(--ax-subtle);">No Drive documents linked yet.</div>` : exts.map((x) => `
                <div class="att-chip">
                  <div style="min-width:0;flex:1;">
                    <div class="truncate" style="font-size:12.5px;font-weight:600;"><span class="meta-pill">Google Drive</span> ${esc(x.title)}</div>
                    <div class="truncate mono" style="font-size:11px;color:var(--ax-subtle);">${esc(x.url)}</div>
                  </div>
                  <a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer" class="btn btn-ghost" style="padding:4px 9px;font-size:11px;text-decoration:none;">Open</a>
                  <button type="button" class="btn-icon tm-ext-del" data-ext-id="${esc(x.id)}" style="color:var(--ax-red);">&times;</button>
                </div>
              `).join("")}
            </div>
            ${canEdit ? `
              <form id="tm-ext-form" style="display:grid;grid-template-columns:1fr 1fr auto;gap:6px;">
                <input id="tm-ext-title" class="input" required placeholder="Google Doc / Sheet title..." style="padding:6px 8px;font-size:12px;" />
                <input id="tm-ext-url" class="input" required placeholder="https://drive.google.com/..." style="padding:6px 8px;font-size:12px;" />
                <button type="submit" class="btn btn-soft" style="padding:6px 10px;font-size:12px;">+ Drive</button>
              </form>
            ` : ""}
          </div>
        </div>
      `;
    }

    return `
      <div class="modal-backdrop" id="task-modal-bg">
        <div class="modal-box ${t ? "wide" : ""}">
          <div class="panel-head">
            <h3 style="font-size:16px;font-weight:700;">${t ? esc(t.title) + ' <span class="mono" style="font-size:12px;color:var(--ax-subtle);font-weight:500;">' + esc(t.id) + "</span>" : "Create New Task"}</h3>
            <button type="button" class="btn-icon" id="btn-close-task-modal" style="font-size:18px;">&times;</button>
          </div>
          ${tabsHtml}
          ${bodyHtml}
        </div>
      </div>
    `;
  }

  async function loadTaskDetails(ctx, taskId) {
    try {
      const det = await ctx.apiFetch("/api/tasks/" + taskId + "/details");
      if (ctx.state.taskModal && ctx.state.taskModal.task && ctx.state.taskModal.task.id === taskId) {
        ctx.state.taskModal.details = det;
        ctx.state.taskModal.task = Object.assign({}, ctx.state.taskModal.task, det.task);
        ctx.render();
      }
    } catch (err) {
      ctx.showToast(err.message);
    }
  }

  function bindTaskModalEvents(ctx, root, ws) {
    const { state, apiFetch, showToast, render, getAuthToken } = ctx;
    const applyRes = ctx.applyWriteResponse || ((r) => { if (r && r.workspace) state.workspace = r.workspace; return state.workspace; });
    if (!state.taskModal) return;
    const t = state.taskModal.task;

    root.querySelectorAll("[data-tm-tab]").forEach((btn) => {
      btn.onclick = () => {
        state.taskModal.tab = btn.getAttribute("data-tm-tab");
        render();
        if (t && !state.taskModal.details) loadTaskDetails(ctx, t.id);
      };
    });

    if (t && !state.taskModal.details && state.taskModal.tab && state.taskModal.tab !== "overview") {
      loadTaskDetails(ctx, t.id);
    }

    // Subtask creation & click-through
    const subForm = document.getElementById("tm-subtask-form");
    if (subForm && t) {
      subForm.onsubmit = async (e) => {
        e.preventDefault();
        try {
          const res = await apiFetch("/api/tasks/" + t.id + "/subtasks", {
            method: "POST",
            body: JSON.stringify({
              title: document.getElementById("tm-sub-title").value.trim(),
              assignee_id: document.getElementById("tm-sub-assignee").value,
              estimated_hours: Number(document.getElementById("tm-sub-hours").value) || 4,
              start_date: t.start_date,
              due_date: t.due_date
            })
          });
          applyRes(res, { entity: "task" });
          state.taskModal.task = (state.workspace.tasks || []).find((x) => x.id === t.id) || t;
          await loadTaskDetails(ctx, t.id);
          showToast("Subtask added");
        } catch (err) { showToast(err.message); }
      };
    }

    root.querySelectorAll("[data-open-subtask]").forEach((b) => {
      b.onclick = () => {
        const subId = b.getAttribute("data-open-subtask");
        const st = ws.tasks.find((x) => x.id === subId);
        if (st) {
          state.taskModal = { task: st, tab: "overview", details: null };
          render();
        }
      };
    });

    // Checklist add / toggle / delete
    const chkForm = document.getElementById("tm-chk-form");
    if (chkForm && t) {
      chkForm.onsubmit = async (e) => {
        e.preventDefault();
        try {
          const res = await apiFetch("/api/tasks/" + t.id + "/checklist", {
            method: "POST",
            body: JSON.stringify({
              title: document.getElementById("tm-chk-title").value.trim(),
              assignee_id: document.getElementById("tm-chk-assignee").value || null,
              due_date: document.getElementById("tm-chk-due").value || null
            })
          });
          applyRes(res, { entity: "task" });
          state.taskModal.details = res.details;
          state.taskModal.task = (state.workspace.tasks || []).find((x) => x.id === t.id) || t;
          showToast("Checklist item added");
          render();
        } catch (err) { showToast(err.message); }
      };
    }

    root.querySelectorAll(".tm-chk-toggle").forEach((chk) => {
      chk.onchange = async () => {
        const cid = chk.getAttribute("data-chk-id");
        try {
          const res = await apiFetch("/api/checklist/" + cid, {
            method: "PATCH",
            body: JSON.stringify({ is_done: chk.checked })
          });
          applyRes(res, { entity: "task" });
          state.taskModal.details = res.details;
          state.taskModal.task = (state.workspace.tasks || []).find((x) => x.id === t.id) || t;
          render();
        } catch (err) { showToast(err.message); }
      };
    });

    root.querySelectorAll(".tm-chk-del").forEach((btn) => {
      btn.onclick = async () => {
        try {
          const res = await apiFetch("/api/checklist/" + btn.getAttribute("data-chk-id"), { method: "DELETE" });
          applyRes(res, { entity: "task" });
          state.taskModal.details = res.details;
          state.taskModal.task = (state.workspace.tasks || []).find((x) => x.id === t.id) || t;
          render();
        } catch (err) { showToast(err.message); }
      };
    });

    // Comments & @mentions
    root.querySelectorAll("[data-insert-mention]").forEach((btn) => {
      btn.onclick = () => {
        const ta = document.getElementById("tm-cmt-body");
        if (!ta) return;
        const tok = "@" + btn.getAttribute("data-insert-mention") + " ";
        ta.value = (ta.value ? ta.value + " " : "") + tok;
        ta.focus();
      };
    });

    const cmtForm = document.getElementById("tm-cmt-form");
    if (cmtForm && t) {
      cmtForm.onsubmit = async (e) => {
        e.preventDefault();
        try {
          const res = await apiFetch("/api/tasks/" + t.id + "/comments", {
            method: "POST",
            body: JSON.stringify({ body: document.getElementById("tm-cmt-body").value.trim() })
          });
          applyRes(res, { entity: "task" });
          state.taskModal.details = res.details;
          if (res.ignored_mentions && res.ignored_mentions.length) {
            showToast("Posted (ignored mentions without project access: @" + res.ignored_mentions.join(", @") + ")");
          } else {
            showToast("Comment posted");
          }
          render();
        } catch (err) { showToast(err.message); }
      };
    }

    root.querySelectorAll(".tm-cmt-edit").forEach((btn) => {
      btn.onclick = async () => {
        const cid = btn.getAttribute("data-cmt-id");
        const nextText = window.prompt("Edit your comment:", btn.getAttribute("data-cmt-body") || "");
        if (!nextText || !nextText.trim()) return;
        try {
          const res = await apiFetch("/api/comments/" + cid, { method: "PATCH", body: JSON.stringify({ body: nextText.trim() }) });
          applyRes(res, { entity: "task" });
          state.taskModal.details = res.details;
          showToast("Comment updated");
          render();
        } catch (err) { showToast(err.message); }
      };
    });

    root.querySelectorAll(".tm-cmt-del").forEach((btn) => {
      btn.onclick = async () => {
        try {
          const res = await apiFetch("/api/comments/" + btn.getAttribute("data-cmt-id"), { method: "DELETE" });
          applyRes(res, { entity: "task" });
          state.taskModal.details = res.details;
          showToast("Comment removed");
          render();
        } catch (err) { showToast(err.message); }
      };
    });

    // File attachments (multipart FormData)
    const attForm = document.getElementById("tm-att-form");
    if (attForm && t) {
      attForm.onsubmit = async (e) => {
        e.preventDefault();
        const fileEl = document.getElementById("tm-att-file");
        if (!fileEl || !fileEl.files || !fileEl.files[0]) return;
        const fd = new FormData();
        fd.append("task_id", t.id);
        fd.append("project_id", t.project_id);
        fd.append("file", fileEl.files[0]);
        try {
          const headers = {};
          const tok = getAuthToken();
          if (tok) headers["Authorization"] = "Bearer " + tok;
          if (ws.currentWorkspace) headers["X-Workspace-Id"] = ws.currentWorkspace.id;
          const resp = await fetch("/api/attachments", { method: "POST", headers, body: fd });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok) throw new Error(data.error || "Upload failed");
          applyRes(data, { entity: "task" });
          await loadTaskDetails(ctx, t.id);
          showToast("Uploaded & virus-scanned: " + data.attachment.original_name);
        } catch (err) { showToast(err.message); }
      };
    }

    root.querySelectorAll(".tm-att-dl").forEach((btn) => {
      btn.onclick = async () => {
        try {
          const headers = {};
          const tok = getAuthToken();
          if (tok) headers["Authorization"] = "Bearer " + tok;
          if (ws.currentWorkspace) headers["X-Workspace-Id"] = ws.currentWorkspace.id;
          const resp = await fetch("/api/attachments/" + btn.getAttribute("data-att-id") + "/download", { headers });
          if (!resp.ok) {
            const errData = await resp.json().catch(() => ({}));
            throw new Error(errData.error || "Download denied");
          }
          const blob = await resp.blob();
          const url = URL.createObjectURL(blob);
          const a = document.createElement("a");
          a.href = url;
          a.download = btn.getAttribute("data-att-name") || "attachment";
          a.click();
          URL.revokeObjectURL(url);
        } catch (err) { showToast(err.message); }
      };
    });

    root.querySelectorAll(".tm-att-del").forEach((btn) => {
      btn.onclick = async () => {
        try {
          const res = await apiFetch("/api/attachments/" + btn.getAttribute("data-att-id"), { method: "DELETE" });
          applyRes(res, { entity: "task" });
          state.taskModal.details = res.details;
          showToast("Attachment deleted");
          render();
        } catch (err) { showToast(err.message); }
      };
    });

    // Git & Google links
    const btnIcs = document.getElementById("tm-btn-ics");
    if (btnIcs && t) {
      btnIcs.onclick = async () => {
        const headers = {};
        const tok = getAuthToken();
        if (tok) headers["Authorization"] = "Bearer " + tok;
        const resp = await fetch("/api/tasks/" + t.id + "/calendar.ics", { headers });
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = t.id + ".ics";
        a.click();
        URL.revokeObjectURL(url);
      };
    }

    const gitForm = document.getElementById("tm-git-form");
    if (gitForm && t) {
      gitForm.onsubmit = async (e) => {
        e.preventDefault();
        try {
          const res = await apiFetch("/api/tasks/" + t.id + "/git-links", {
            method: "POST",
            body: JSON.stringify({
              provider: document.getElementById("tm-git-prov").value,
              link_type: "pr",
              ref_id: document.getElementById("tm-git-ref").value.trim(),
              title: document.getElementById("tm-git-title").value.trim(),
              url: document.getElementById("tm-git-url").value.trim()
            })
          });
          state.taskModal.details = res.details;
          showToast("Git link attached");
          render();
        } catch (err) { showToast(err.message); }
      };
    }

    root.querySelectorAll(".tm-git-del").forEach((b) => {
      b.onclick = async () => {
        await apiFetch("/api/git-links/" + b.getAttribute("data-git-id"), { method: "DELETE" });
        await loadTaskDetails(ctx, t.id);
      };
    });

    const extForm = document.getElementById("tm-ext-form");
    if (extForm && t) {
      extForm.onsubmit = async (e) => {
        e.preventDefault();
        try {
          const res = await apiFetch("/api/tasks/" + t.id + "/external-links", {
            method: "POST",
            body: JSON.stringify({
              provider: "google",
              link_type: "drive",
              title: document.getElementById("tm-ext-title").value.trim(),
              url: document.getElementById("tm-ext-url").value.trim()
            })
          });
          state.taskModal.details = res.details;
          showToast("Google Drive link attached");
          render();
        } catch (err) { showToast(err.message); }
      };
    }

    root.querySelectorAll(".tm-ext-del").forEach((b) => {
      b.onclick = async () => {
        await apiFetch("/api/external-links/" + b.getAttribute("data-ext-id"), { method: "DELETE" });
        await loadTaskDetails(ctx, t.id);
      };
    });
  }

  // ==================== NOTIFICATIONS DRAWER (F8) ====================

  function renderNotificationsDrawer(ctx, ws) {
    const { state, esc } = ctx;
    if (!state.notifDrawerOpen) return "";
    const notifs = ws.notifications || [];
    const prefs = ws.notificationPreferences || [];
    const deliveries = ws.notificationDeliveries || [];
    const unsubAll = prefs.some((p) => p.unsubscribed_all);
    const tab = state.notifTab || "feed";

    return `
      <div class="drawer-backdrop" id="notif-drawer-bg">
        <div class="drawer-panel wide">
          <div class="panel-head">
            <div>
              <h2 style="font-size:15.5px;font-weight:700;">Notifications &amp; Delivery Center</h2>
              <p style="font-size:11.5px;color:var(--ax-subtle);">In-app alerts, email outbox with retries, and browser Web Push</p>
            </div>
            <button type="button" id="btn-close-notif-drawer" class="btn-icon" style="font-size:18px;">&times;</button>
          </div>
          <div class="modal-tabs">
            <button type="button" class="modal-tab ${tab === "feed" ? "active" : ""}" data-notif-tab="feed">Inbox (${ws.unreadNotificationCount || 0})</button>
            <button type="button" class="modal-tab ${tab === "prefs" ? "active" : ""}" data-notif-tab="prefs">Preferences &amp; Opt-Out</button>
            <button type="button" class="modal-tab ${tab === "deliveries" ? "active" : ""}" data-notif-tab="deliveries">Delivery &amp; Retries (${deliveries.length})</button>
          </div>
          <div class="drawer-body">
            ${tab === "feed" ? `
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                <div style="display:flex;gap:8px;">
                  <button type="button" id="btn-notif-mark-all" class="btn btn-ghost" style="padding:6px 10px;font-size:12px;">Mark All Read</button>
                  <button type="button" id="btn-notif-due-sweep" class="btn btn-soft" style="padding:6px 10px;font-size:12px;">Check Due Soon</button>
                </div>
                <button type="button" id="btn-notif-enable-push" class="btn btn-primary" style="padding:6px 10px;font-size:12px;">Enable Browser Push</button>
              </div>
              ${notifs.length === 0 ? `<div style="padding:28px;text-align:center;color:var(--ax-subtle);font-size:13px;">No notifications yet.</div>` : notifs.map((n) => `
                <div class="notif-item ${n.is_read ? "" : "unread"}">
                  <div style="display:flex;justify-content:space-between;gap:8px;font-size:12px;">
                    <span class="badge-role">${esc(n.event_type)}</span>
                    <span class="mono" style="color:var(--ax-faint);">${esc((n.created_at || "").replace("T", " ").slice(0, 16))}</span>
                  </div>
                  <div style="font-size:13.5px;font-weight:700;">${esc(n.title)}</div>
                  <div style="font-size:12.5px;color:var(--ax-muted);">${esc(n.body)}</div>
                </div>
              `).join("")}
            ` : tab === "prefs" ? `
              <form id="notif-prefs-form" style="display:flex;flex-direction:column;gap:12px;">
                <label style="display:flex;align-items:center;gap:8px;padding:10px 12px;border:1px solid var(--ax-border);border-radius:8px;background:#FEF2F2;font-size:12.5px;font-weight:600;color:var(--ax-red);">
                  <input type="checkbox" id="notif-unsub-all" ${unsubAll ? "checked" : ""} />
                  Opt out of all email &amp; push notifications in this workspace
                </label>
                <table class="ax-table">
                  <thead><tr><th>Event</th><th class="num-right">In-App</th><th class="num-right">Email</th><th class="num-right">Web Push</th></tr></thead>
                  <tbody>
                    ${prefs.map((p) => `
                      <tr data-pref-ev="${esc(p.event_type)}">
                        <td style="font-size:12.5px;font-weight:600;">${esc(p.event_type.replace("_", " "))}</td>
                        <td class="num-right"><input type="checkbox" class="np-inapp" ${p.in_app ? "checked" : ""} /></td>
                        <td class="num-right"><input type="checkbox" class="np-email" ${p.email ? "checked" : ""} /></td>
                        <td class="num-right"><input type="checkbox" class="np-push" ${p.push ? "checked" : ""} /></td>
                      </tr>
                    `).join("")}
                  </tbody>
                </table>
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                  <button type="button" id="btn-notif-test-push" class="btn btn-ghost">Send Test Push &amp; Email</button>
                  <button type="submit" class="btn btn-primary">Save Preferences</button>
                </div>
              </form>
            ` : `
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <span style="font-size:12px;color:var(--ax-subtle);">Delivery attempts &amp; exponential retry backoff queue</span>
                <button type="button" id="btn-notif-retry-now" class="btn btn-soft" style="padding:6px 10px;font-size:12px;">Process Retries Now</button>
              </div>
              ${deliveries.length === 0 ? `<div style="font-size:12.5px;color:var(--ax-subtle);">No delivery records yet.</div>` : deliveries.map((d) => `
                <div class="att-chip">
                  <div>
                    <div style="font-size:12.5px;font-weight:600;">${esc(d.channel.toUpperCase())} &middot; <span class="mono">${esc(d.status)}</span></div>
                    <div class="mono" style="font-size:11px;color:var(--ax-subtle);">Attempts ${d.attempts}/${d.max_attempts}${d.last_error ? " · " + esc(d.last_error) : ""}</div>
                  </div>
                  <span class="mono" style="font-size:11px;color:var(--ax-faint);">${esc((d.created_at || "").slice(11, 16))}</span>
                </div>
              `).join("")}
            `}
          </div>
        </div>
      </div>
    `;
  }

  function bindNotificationDrawerEvents(ctx, root, ws) {
    const { state, apiFetch, showToast, render } = ctx;
    const applyRes = ctx.applyWriteResponse || ((r) => { if (r && r.workspace) state.workspace = r.workspace; return state.workspace; });
    const bg = document.getElementById("notif-drawer-bg");
    if (bg) bg.onclick = (e) => { if (e.target === bg) { state.notifDrawerOpen = false; render(); } };
    const closeBtn = document.getElementById("btn-close-notif-drawer");
    if (closeBtn) closeBtn.onclick = () => { state.notifDrawerOpen = false; render(); };

    root.querySelectorAll("[data-notif-tab]").forEach((b) => {
      b.onclick = () => { state.notifTab = b.getAttribute("data-notif-tab"); render(); };
    });

    const markAll = document.getElementById("btn-notif-mark-all");
    if (markAll) markAll.onclick = async () => {
      const res = await apiFetch("/api/notifications/mark-read", { method: "POST", body: JSON.stringify({}) });
      applyRes(res);
      render();
    };

    const dueSweep = document.getElementById("btn-notif-due-sweep");
    if (dueSweep) dueSweep.onclick = async () => {
      const res = await apiFetch("/api/notifications/due-soon-sweep", { method: "POST", body: JSON.stringify({ reference_date: ctx.TODAY_STR }) });
      applyRes(res);
      showToast("Due-soon sweep created " + res.created_count + " notification(s)");
      render();
    };

    const enPush = document.getElementById("btn-notif-enable-push");
    if (enPush) enPush.onclick = async () => {
      try {
        if ("serviceWorker" in navigator) {
          await navigator.serviceWorker.register("/sw.js").catch(() => null);
        }
        if ("Notification" in window && Notification.permission !== "granted") {
          await Notification.requestPermission().catch(() => "default");
        }
        await apiFetch("/api/notifications/push-subscribe", {
          method: "POST",
          body: JSON.stringify({ endpoint: "browser://local/" + ws.currentUser.id })
        });
        showToast("Browser Web Push enabled for this device");
      } catch (err) { showToast(err.message); }
    };

    const testPush = document.getElementById("btn-notif-test-push");
    if (testPush) testPush.onclick = async () => {
      const res = await apiFetch("/api/notifications/test-push", { method: "POST", body: JSON.stringify({}) });
      applyRes(res);
      if ("Notification" in window && Notification.permission === "granted") {
        try { new Notification("Axitex Project Hub", { body: "Test Web Push notification delivered!" }); } catch (_) {}
      }
      showToast("Test push & email queued");
      render();
    };

    const retryNow = document.getElementById("btn-notif-retry-now");
    if (retryNow) retryNow.onclick = async () => {
      const res = await apiFetch("/api/notifications/process-retries", { method: "POST", body: JSON.stringify({ force: true }) });
      applyRes(res);
      showToast("Processed " + res.stats.processed + " delivery item(s)");
      render();
    };

    const prefsForm = document.getElementById("notif-prefs-form");
    if (prefsForm) {
      prefsForm.onsubmit = async (e) => {
        e.preventDefault();
        const rows = Array.from(prefsForm.querySelectorAll("[data-pref-ev]")).map((tr) => ({
          event_type: tr.getAttribute("data-pref-ev"),
          in_app: tr.querySelector(".np-inapp").checked,
          email: tr.querySelector(".np-email").checked,
          push: tr.querySelector(".np-push").checked
        }));
        const unsub = document.getElementById("notif-unsub-all").checked;
        const res = await apiFetch("/api/notifications/preferences", {
          method: "PUT",
          body: JSON.stringify({ preferences: rows, unsubscribed_all: unsub })
        });
        applyRes(res);
        showToast("Notification preferences saved");
        render();
      };
    }
  }

  // ==================== AUTOMATIONS VIEW (F4) ====================

  function renderAutomationsView(ctx, ws) {
    const { esc } = ctx;
    const rules = ws.automations || [];
    const runs = ws.automationRuns || [];
    const canManage = can(ws, "automation.manage");
    return `
      <div class="stack-24">
        <div class="panel panel-pad" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
          <div>
            <div style="font-size:12px;font-weight:700;color:var(--ax-maroon);">F4 &middot; Workflow Automations</div>
            <h2 style="font-size:18px;font-weight:700;margin-top:2px;">When X Happens, Do Y Rules Engine</h2>
            <p style="font-size:12.5px;color:var(--ax-subtle);margin-top:3px;">Auto-advance tasks when checklists complete, assign reviewers on In Review, alert on overdue tasks, and create recurring tasks.</p>
          </div>
          <button type="button" id="btn-run-scheduled-auto" class="btn btn-primary">Run Overdue &amp; Recurring Sweep</button>
        </div>

        <div class="grid-12">
          <div class="panel col-7" style="overflow:hidden;">
            <div class="panel-head"><h3 style="font-size:15px;font-weight:700;">Active Rules (${rules.length})</h3></div>
            <div>
              ${rules.map((r) => `
                <div style="padding:14px 20px;border-bottom:1px solid var(--ax-divider);display:flex;justify-content:space-between;align-items:center;gap:12px;">
                  <div style="min-width:0;flex:1;">
                    <div style="font-size:13.5px;font-weight:700;">${esc(r.name)}</div>
                    <div style="font-size:12px;color:var(--ax-subtle);margin-top:2px;">${esc(r.description || "")}</div>
                    <div class="mono" style="font-size:11px;color:var(--ax-maroon);margin-top:4px;">WHEN ${esc(r.trigger_type)} &rarr; DO ${esc(r.action_type)} &middot; Runs: ${r.run_count || 0}</div>
                  </div>
                  <div style="display:flex;align-items:center;gap:8px;">
                    <button type="button" class="btn ${r.enabled ? "btn-soft" : "btn-ghost"} btn-auto-toggle" data-rule-id="${esc(r.id)}" data-enabled="${r.enabled ? "1" : "0"}" ${canManage ? "" : "disabled"} style="padding:5px 10px;font-size:11.5px;">${r.enabled ? "Enabled" : "Paused"}</button>
                    ${canManage ? `<button type="button" class="btn-icon btn-auto-del" data-rule-id="${esc(r.id)}" style="color:var(--ax-red);">&times;</button>` : ""}
                  </div>
                </div>
              `).join("")}
            </div>
          </div>

          <div class="panel panel-pad col-5" style="display:flex;flex-direction:column;gap:16px;">
            <h3 style="font-size:15px;font-weight:700;">Create Automation Rule</h3>
            ${canManage ? `
              <form id="auto-create-form" class="stack-16" style="gap:10px;">
                <div><label class="label">Rule Name</label><input id="auto-name" class="input" required placeholder="e.g., Assign QA Lead on In Review" /></div>
                <div>
                  <label class="label">When (Trigger)</label>
                  <select id="auto-trigger" class="select">
                    <option value="checklist_completed">Checklist Completed (100%)</option>
                    <option value="status_changed">Task Status Changed to In Review</option>
                    <option value="task_overdue">Task Overdue (Due Date Passed)</option>
                    <option value="recurring_schedule">Recurring Weekly Schedule</option>
                  </select>
                </div>
                <div>
                  <label class="label">Do (Action)</label>
                  <select id="auto-action" class="select">
                    <option value="move_status">Move Task to In Review</option>
                    <option value="assign_reviewer">Assign Reviewer</option>
                    <option value="send_notification">Send Overdue / Alert Notification</option>
                    <option value="create_task">Create Recurring Task</option>
                  </select>
                </div>
                <div>
                  <label class="label">Target Member / Reviewer (if applicable)</label>
                  <select id="auto-member" class="select">
                    ${ws.team.map((m) => `<option value="${esc(m.id)}">${esc(m.name)}</option>`).join("")}
                  </select>
                </div>
                  <button type="submit" class="btn btn-primary">+ Create Rule</button>
              </form>
            ` : `<div style="font-size:12.5px;color:var(--ax-subtle);">Automation management requires Admin or Project Manager permissions.</div>`}

            <div style="padding-top:12px;border-top:1px solid var(--ax-divider);">
              <div style="font-size:13px;font-weight:700;margin-bottom:8px;">Recent Execution Log</div>
              <div style="display:flex;flex-direction:column;gap:6px;max-height:220px;overflow-y:auto;">
                ${runs.length === 0 ? `<div style="font-size:12px;color:var(--ax-subtle);">No runs logged yet.</div>` : runs.map((rn) => `
                  <div style="font-size:11.5px;padding:7px 9px;background:var(--ax-canvas);border-radius:7px;border:1px solid var(--ax-border);">
                    <div style="font-weight:600;">${esc(rn.detail)}</div>
                    <div class="mono" style="font-size:10.5px;color:var(--ax-faint);">${esc(rn.created_at)}</div>
                  </div>
                `).join("")}
              </div>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  function bindAutomationsEvents(ctx, root, ws) {
    const { state, apiFetch, showToast, render, TODAY_STR } = ctx;
    const applyRes = ctx.applyWriteResponse || ((r) => { if (r && r.workspace) state.workspace = r.workspace; return state.workspace; });
    const btnSweep = document.getElementById("btn-run-scheduled-auto");
    if (btnSweep) btnSweep.onclick = async () => {
      try {
        const res = await apiFetch("/api/automations/run-scheduled", { method: "POST", body: JSON.stringify({ reference_date: TODAY_STR }) });
        applyRes(res);
        showToast("Executed " + res.count + " scheduled automation(s)");
        render();
      } catch (err) { showToast(err.message); }
    };

    root.querySelectorAll(".btn-auto-toggle").forEach((b) => {
      b.onclick = async () => {
        const cur = b.getAttribute("data-enabled") === "1";
        const res = await apiFetch("/api/automations/" + b.getAttribute("data-rule-id"), { method: "PATCH", body: JSON.stringify({ enabled: !cur }) });
        applyRes(res);
        render();
      };
    });

    root.querySelectorAll(".btn-auto-del").forEach((b) => {
      b.onclick = async () => {
        const res = await apiFetch("/api/automations/" + b.getAttribute("data-rule-id"), { method: "DELETE" });
        applyRes(res);
        showToast("Automation removed");
        render();
      };
    });

    const form = document.getElementById("auto-create-form");
    if (form) {
      form.onsubmit = async (e) => {
        e.preventDefault();
        const ttype = document.getElementById("auto-trigger").value;
        const atype = document.getElementById("auto-action").value;
        const mid = document.getElementById("auto-member").value;
        const tcfg = ttype === "status_changed" ? { to_status: "in_review" } : (ttype === "recurring_schedule" ? { cadence: "weekly", next_run_date: TODAY_STR } : {});
        const acfg = atype === "move_status" ? { target_status: "in_review" } : (atype === "assign_reviewer" ? { member_id: mid } : (atype === "create_task" ? { title_template: document.getElementById("auto-name").value.trim(), assignee_id: mid } : { target: "assignee", message: "Automated alert" }));
        try {
          const res = await apiFetch("/api/automations", {
            method: "POST",
            body: JSON.stringify({ name: document.getElementById("auto-name").value.trim(), trigger_type: ttype, trigger_config: tcfg, action_type: atype, action_config: acfg })
          });
          applyRes(res);
          showToast("Automation rule created");
          render();
        } catch (err) { showToast(err.message); }
      };
    }
  }

  // ==================== INTEGRATIONS & MAIL VIEW (F6 & F9) ====================

  function renderIntegrationsView(ctx, ws) {
    const { esc } = ctx;
    const canInt = can(ws, "integration.manage");
    const canReports = can(ws, "reports.send");
    const ints = ws.integrations || [];
    const tokens = ws.apiTokens || [];
    const webhooks = ws.webhooks || [];
    const whDeliveries = ws.webhookDeliveries || [];
    const outbox = ws.emailOutbox || [];
    const inbound = ws.mailInboundLog || [];
    const slackCfg = ints.find((i) => i.provider === "slack") || { config: {}, enabled: false };
    const teamsCfg = ints.find((i) => i.provider === "teams") || { config: {}, enabled: false };

    return `
      <div class="stack-24">
        <div class="panel panel-pad">
          <div style="font-size:12px;font-weight:700;color:var(--ax-maroon);">F6 &amp; F9 &middot; Integrations, Public API &amp; Mail Automation</div>
          <h2 style="font-size:18px;font-weight:700;margin-top:2px;">Connected Tools, Email Intake, API Tokens &amp; Webhooks</h2>
        </div>

        <div class="grid-12">
          <div class="panel panel-pad col-6 stack-16">
            <h3 style="font-size:15px;font-weight:700;">Slack &amp; Microsoft Teams Alerts</h3>
            <form id="int-chat-form" class="stack-16" style="gap:10px;">
              <div>
                <label class="label">Slack Incoming Webhook URL</label>
                <input id="int-slack-url" class="input mono" value="${esc((slackCfg.config && slackCfg.config.webhook_url) || "")}" placeholder="https://hooks.slack.com/services/... (or mock://slack)" ${canInt ? "" : "disabled"} />
              </div>
              <div>
                <label class="label">Microsoft Teams Webhook URL</label>
                <input id="int-teams-url" class="input mono" value="${esc((teamsCfg.config && teamsCfg.config.webhook_url) || "")}" placeholder="https://outlook.office.com/webhook/... (or mock://teams)" ${canInt ? "" : "disabled"} />
              </div>
              ${canInt ? `
                <div style="display:flex;gap:8px;">
                  <button type="submit" class="btn btn-primary">Save Chat Webhooks</button>
                  <button type="button" id="btn-test-slack" class="btn btn-ghost">Test Alert</button>
                </div>
              ` : ""}
            </form>

            <div style="padding-top:12px;border-top:1px solid var(--ax-divider);">
              <h4 style="font-size:13.5px;font-weight:700;margin-bottom:6px;">GitHub / GitLab Webhook Endpoint</h4>
              <div class="formula-box mono" style="font-size:11.5px;">POST /api/webhooks/git/github<br/>POST /api/webhooks/git/gitlab</div>
              <p style="font-size:12px;color:var(--ax-subtle);margin-top:6px;">Include task IDs like <span class="mono">t-204</span> in commit messages or PR titles to auto-link commits &amp; PRs.</p>
            </div>
          </div>

          <div class="panel panel-pad col-6 stack-16">
            <h3 style="font-size:15px;font-weight:700;">Mail Integration (F9)</h3>
            <div class="formula-box">
              <strong>Project Inbound Email Addresses:</strong><br/>
              ${ws.projects.map((p) => `<div class="mono" style="font-size:11.5px;">${esc(p.code)}: ${esc(p.inbound_email || "")}</div>`).join("")}
            </div>
            <form id="mail-inbound-form" class="stack-16" style="gap:8px;">
              <div style="font-size:12.5px;font-weight:700;">Test Inbound Email (Create Task or Reply to Comment)</div>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <input id="mi-from" class="input" required value="${esc(ws.currentUser.email)}" placeholder="From email" />
                <input id="mi-to" class="input mono" required value="${esc(ws.projects[0] ? ws.projects[0].inbound_email : "proj+ax-201@axitex.local")}" placeholder="proj+ax-201@... or reply+t-204-..." />
              </div>
              <input id="mi-subj" class="input" required placeholder="Subject (becomes Task title or reply)" />
              <textarea id="mi-body" class="textarea" rows="2" placeholder="Email body..."></textarea>
              <button type="submit" class="btn btn-soft">Process Inbound Email</button>
            </form>
            ${canReports ? `
              <form id="mail-report-form" class="mail-report-form" style="padding-top:10px;border-top:1px solid var(--ax-divider);">
                <input id="mr-recip" class="input" required value="${esc(ws.currentUser.email)}" placeholder="Report recipient email(s)" />
                <button type="submit" class="btn btn-primary">Email Status Report</button>
              </form>
            ` : ""}
          </div>
        </div>

        <div class="grid-12">
          <div class="panel panel-pad col-6 stack-16">
            <h3 style="font-size:15px;font-weight:700;">Public REST API Tokens (<span class="mono">/api/v1/*</span>)</h3>
            ${ctx.state.lastCreatedApiToken ? `
              <div class="alert-ok mono" style="word-break:break-all;">New API Token (copy now): <strong>${esc(ctx.state.lastCreatedApiToken)}</strong></div>
            ` : ""}
            ${canInt ? `
              <form id="api-tok-form" class="enterprise-action-form">
                <input id="tok-name" class="input" required placeholder="Token name (e.g., CI/CD Sync)" />
                <button type="submit" class="btn btn-primary">Generate Token</button>
              </form>
            ` : ""}
            <div style="display:flex;flex-direction:column;gap:6px;">
              ${tokens.length === 0 ? `<div style="font-size:12px;color:var(--ax-subtle);">No API tokens created in this workspace.</div>` : tokens.map((tk) => `
                <div class="att-chip">
                  <div>
                    <div style="font-size:12.5px;font-weight:600;">${esc(tk.name)} ${tk.revoked ? '<span style="color:var(--ax-red);">(Revoked)</span>' : ""}</div>
                    <div class="mono" style="font-size:11px;color:var(--ax-subtle);">${esc(tk.token_prefix)}... &middot; scopes: ${esc((tk.scopes || []).join(", "))}</div>
                  </div>
                  ${!tk.revoked && canInt ? `<button type="button" class="btn btn-ghost btn-tok-revoke" data-tok-id="${esc(tk.id)}" style="padding:4px 9px;font-size:11.5px;color:var(--ax-red);">Revoke</button>` : ""}
                </div>
              `).join("")}
            </div>
          </div>

          <div class="panel panel-pad col-6 stack-16">
            <h3 style="font-size:15px;font-weight:700;">Outbound Webhooks (HMAC-SHA256)</h3>
            ${canInt ? `
              <form id="wh-create-form" class="enterprise-action-form enterprise-webhook-form">
                <input id="wh-name" class="input" required placeholder="Hook name" />
                <input id="wh-url" class="input mono" required placeholder="https://... (or mock://hook)" />
                <button type="submit" class="btn btn-primary">+ Webhook</button>
              </form>
            ` : ""}
            <div style="display:flex;flex-direction:column;gap:6px;">
              ${webhooks.length === 0 ? `<div style="font-size:12px;color:var(--ax-subtle);">No outbound webhooks registered.</div>` : webhooks.map((wh) => `
                <div class="att-chip">
                  <div style="min-width:0;flex:1;">
                    <div style="font-size:12.5px;font-weight:600;">${esc(wh.name)}</div>
                    <div class="mono truncate" style="font-size:11px;color:var(--ax-subtle);">${esc(wh.url)}</div>
                  </div>
                  ${canInt ? `<button type="button" class="btn-icon btn-wh-del" data-wh-id="${esc(wh.id)}" style="color:var(--ax-red);">&times;</button>` : ""}
                </div>
              `).join("")}
            </div>
            ${whDeliveries.length ? `<div class="mono" style="font-size:11px;color:var(--ax-subtle);">Recent webhook deliveries: ${whDeliveries.slice(0, 3).map((d) => esc(d.event_type + ":" + d.status)).join(" | ")}</div>` : ""}
            ${(outbox.length || inbound.length) ? `<div class="mono" style="font-size:11px;color:var(--ax-subtle);">Mail Outbox: ${outbox.length} sent &middot; Inbound processed: ${inbound.length}</div>` : ""}
          </div>
        </div>
      </div>
    `;
  }

  function bindIntegrationsEvents(ctx, root) {
    const { state, apiFetch, showToast, render } = ctx;
    const chatForm = document.getElementById("int-chat-form");
    if (chatForm) {
      chatForm.onsubmit = async (e) => {
        e.preventDefault();
        const sUrl = document.getElementById("int-slack-url").value.trim();
        const tUrl = document.getElementById("int-teams-url").value.trim();
        await apiFetch("/api/integrations/slack", { method: "PUT", body: JSON.stringify({ name: "Slack Alerts", enabled: Boolean(sUrl), config: { webhook_url: sUrl } }) });
        const res = await apiFetch("/api/integrations/teams", { method: "PUT", body: JSON.stringify({ name: "Teams Alerts", enabled: Boolean(tUrl), config: { webhook_url: tUrl } }) });
        state.workspace = res.workspace;
        showToast("Chat webhooks saved");
        render();
      };
    }

    const testSlack = document.getElementById("btn-test-slack");
    if (testSlack) testSlack.onclick = async () => {
      const res = await apiFetch("/api/integrations/slack/test", { method: "POST", body: JSON.stringify({}) });
      showToast("Dispatched test alert to " + (res.results ? res.results.length : 0) + " channel(s)");
    };

    const miForm = document.getElementById("mail-inbound-form");
    if (miForm) miForm.onsubmit = async (e) => {
      e.preventDefault();
      try {
        const res = await apiFetch("/api/mail/inbound", {
          method: "POST",
          body: JSON.stringify({
            from_email: document.getElementById("mi-from").value.trim(),
            to_email: document.getElementById("mi-to").value.trim(),
            subject: document.getElementById("mi-subj").value.trim(),
            body_text: document.getElementById("mi-body").value.trim()
          })
        });
        state.workspace = res.workspace;
        showToast("Inbound email processed: " + res.action);
        render();
      } catch (err) { showToast(err.message); }
    };

    const mrForm = document.getElementById("mail-report-form");
    if (mrForm) mrForm.onsubmit = async (e) => {
      e.preventDefault();
      try {
        const res = await apiFetch("/api/mail/reports", {
          method: "POST",
          body: JSON.stringify({ recipients: document.getElementById("mr-recip").value, project_id: state.selectedProjectId })
        });
        state.workspace = res.workspace;
        showToast("Status report emailed");
        render();
      } catch (err) { showToast(err.message); }
    };

    const tokForm = document.getElementById("api-tok-form");
    if (tokForm) tokForm.onsubmit = async (e) => {
      e.preventDefault();
      const res = await apiFetch("/api/tokens", {
        method: "POST",
        body: JSON.stringify({ name: document.getElementById("tok-name").value.trim(), scopes: ["read", "write"] })
      });
      state.lastCreatedApiToken = res.raw_token;
      state.workspace = res.workspace;
      showToast("API token generated");
      render();
    };

    root.querySelectorAll(".btn-tok-revoke").forEach((b) => {
      b.onclick = async () => {
        const res = await apiFetch("/api/tokens/" + b.getAttribute("data-tok-id"), { method: "DELETE" });
        state.workspace = res.workspace;
        showToast("Token revoked");
        render();
      };
    });

    const whForm = document.getElementById("wh-create-form");
    if (whForm) whForm.onsubmit = async (e) => {
      e.preventDefault();
      const res = await apiFetch("/api/webhooks", {
        method: "POST",
        body: JSON.stringify({ name: document.getElementById("wh-name").value.trim(), url: document.getElementById("wh-url").value.trim() })
      });
      state.workspace = res.workspace;
      showToast("Outbound webhook added");
      render();
    };

    root.querySelectorAll(".btn-wh-del").forEach((b) => {
      b.onclick = async () => {
        const res = await apiFetch("/api/webhooks/" + b.getAttribute("data-wh-id"), { method: "DELETE" });
        state.workspace = res.workspace;
        render();
      };
    });
  }

  // ==================== ADMIN GOVERNANCE CONSOLE (F5, F7, F10) ====================

  function renderAdminConsole(ctx, ws) {
    const { state, esc, TODAY_STR } = ctx;
    const tab = state.adminTab || "members";
    const roles = ws.roles || [];
    const matrix = ws.permissionMatrix || {};
    const permCatalog = ws.permissionCatalog || [];
    const selProjId = state.configProjectId && ws.projects.some((p) => p.id === state.configProjectId)
      ? state.configProjectId
      : (ws.projects[0] ? ws.projects[0].id : "");
    const projFields = (ws.customFieldsByProject && ws.customFieldsByProject[selProjId]) || [];
    const projWf = (ws.workflowsByProject && ws.workflowsByProject[selProjId]) || { statuses: ws.defaultWorkflowStatuses || [], transitions: {}, required_fields: {} };
    const locks = ws.periodLocks || [];
    const archivedProjs = ws.archivedProjects || [];
    const ret = ws.retentionPolicy || { audit_days: 365, archive_days: 180, attachment_days: 365, notification_days: 90 };
    const regions = ws.regionalCalendars || [];
    const holidays = ws.holidays || [];
    const leaves = ws.leaves || [];
    const invites = ws.invites || [];
    const auditLogs = state.auditLogs || [];

    return `
      <div class="stack-24">
        <div class="panel panel-pad admin-console-head">
          <div>
            <div style="font-size:12px;font-weight:700;color:var(--ax-maroon);">Workspace Administration &amp; Governance</div>
            <h2 style="font-size:18px;font-weight:700;margin-top:3px;">${esc(ws.currentWorkspace ? ws.currentWorkspace.name : "Workspace")} &middot; Roles, Security, Retention &amp; Audit</h2>
          </div>
          <div class="seg-group admin-console-tabs">
            <button type="button" class="seg-btn ${tab === "members" ? "active" : ""}" data-admin-tab="members">Users &amp; Invites</button>
            <button type="button" class="seg-btn ${tab === "matrix" ? "active" : ""}" data-admin-tab="matrix">Permission Matrix</button>
            <button type="button" class="seg-btn ${tab === "workflows" ? "active" : ""}" data-admin-tab="workflows">Fields &amp; Workflows</button>
            <button type="button" class="seg-btn ${tab === "governance" ? "active" : ""}" data-admin-tab="governance">Locks, Archive &amp; Retention</button>
            <button type="button" class="seg-btn ${tab === "calendars" ? "active" : ""}" data-admin-tab="calendars">Calendars &amp; Leaves</button>
            <button type="button" class="seg-btn ${tab === "audit" ? "active" : ""}" data-admin-tab="audit">Audit Trail</button>
            <button type="button" class="seg-btn ${tab === "workspaces" ? "active" : ""}" data-admin-tab="workspaces">Workspaces</button>
          </div>
        </div>

        ${state.adminMsg ? `<div class="alert-ok">${esc(state.adminMsg)}</div>` : ""}
        ${state.adminErr ? `<div class="alert-err">${esc(state.adminErr)}</div>` : ""}

        ${tab === "members" ? `
          <div class="grid-12">
            <form id="admin-invite-form" class="panel panel-pad col-12" style="display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end;">
              <div><label class="label">Invite Name</label><input id="inv-u-name" class="input" required placeholder="Full Name" style="width:170px;" /></div>
              <div><label class="label">Login ID</label><input id="inv-u-login" class="input mono" required placeholder="login.id" style="width:150px;" /></div>
              <div><label class="label">Email</label><input id="inv-u-email" class="input" type="email" required placeholder="user@company.com" style="width:200px;" /></div>
              <div>
                <label class="label">Role</label>
                <select id="inv-u-role" class="select" style="width:165px;">
                  ${roles.map((r) => `<option value="${esc(r.id)}" ${r.id === "team_member" ? "selected" : ""}>${esc(r.label)}</option>`).join("")}
                </select>
              </div>
              <button type="submit" class="btn btn-primary">Generate Invite Token</button>
              ${state.lastInviteToken ? `<span class="mono" style="font-size:11.5px;background:#F3F0ED;padding:7px 10px;border-radius:6px;border:1px solid var(--ax-border);">Token: <strong>${esc(state.lastInviteToken)}</strong></span>` : ""}
            </form>
          </div>
          ${invites.length ? `
            <div class="panel panel-pad">
              <div style="font-size:13px;font-weight:700;margin-bottom:8px;">Pending &amp; Recent Invites (${invites.length})</div>
              <div style="display:flex;flex-wrap:wrap;gap:8px;">
                ${invites.slice(0, 6).map((iv) => `
                  <span class="att-chip mono" style="font-size:11.5px;">${esc(iv.login_id)} (${esc(iv.role_id)}) &middot; ${iv.accepted_at ? "Accepted" : "Pending until " + esc(iv.expires_at.slice(0, 10))}</span>
                `).join("")}
              </div>
            </div>
          ` : ""}
          <div class="panel" style="overflow:hidden;">
            ${ws.team.map((m) => {
              const curRole = m.workspace_role || (m.role_type === "admin" ? "admin" : "team_member");
              const isAdm = curRole === "admin";
              const isActive = m.is_active !== false && m.is_active !== 0;
              return `
                <div style="padding:20px 24px;border-bottom:1px solid var(--ax-divider);display:flex;flex-direction:column;gap:12px;opacity:${isActive ? "1" : "0.62"};">
                  <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;">
                    <div style="display:flex;align-items:center;gap:12px;">
                      <span class="avatar" style="width:38px;height:38px;font-size:12px;background:${esc(m.avatar_bg)};">${esc(m.initials)}</span>
                      <div>
                        <div style="font-size:14px;font-weight:700;">${esc(m.name)} <span class="badge-role">${esc(curRole)}</span> ${!isActive ? `<span class="badge-role" style="background:#FEE2E2;color:#991B1B;">Deactivated</span>` : ""}</div>
                        <div style="font-size:12px;color:var(--ax-subtle);">${esc(m.role)} &middot; <span class="mono">${esc(m.login_id)}</span> &middot; Region: <span class="mono">${esc(m.region_code || "GLOBAL")}</span></div>
                      </div>
                    </div>
                    <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
                      <select class="select admin-role-sel" data-member-id="${esc(m.id)}" style="width:170px;font-size:12px;padding:6px 9px;">
                        ${roles.map((r) => `<option value="${esc(r.id)}" ${curRole === r.id ? "selected" : ""}>${esc(r.label)}</option>`).join("")}
                      </select>
                      <form class="admin-pw-form" data-member-id="${esc(m.id)}" data-member-name="${esc(m.name)}" style="display:flex;gap:6px;">
                        <input class="input admin-pw-input" type="password" minlength="8" required placeholder="New password..." style="width:145px;font-size:12px;padding:6px 9px;" />
                        <button class="btn btn-primary" type="submit" style="padding:6px 11px;font-size:12px;">Set PW</button>
                      </form>
                      ${m.id !== ws.currentUser.id ? `
                        <button type="button" class="btn btn-ghost btn-user-status" data-member-id="${esc(m.id)}" data-next-active="${isActive ? "0" : "1"}" style="padding:6px 10px;font-size:12px;color:${isActive ? "var(--ax-red)" : "var(--ax-green)"};">
                          ${isActive ? "Deactivate" : "Reactivate"}
                        </button>
                      ` : ""}
                    </div>
                  </div>
                  <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:8px;">
                    ${ws.projects.map((p) => {
                      const assigned = isAdm || (m.assigned_project_ids || []).includes(p.id);
                      const prole = (m.project_roles && m.project_roles[p.id]) || "";
                      return `
                        <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;padding:7px 9px;border-radius:8px;border:1px solid var(--ax-border);background:var(--ax-canvas);font-size:12px;">
                          <label style="display:flex;align-items:center;gap:6px;min-width:0;cursor:pointer;">
                            <input type="checkbox" class="admin-proj-chk" data-member-id="${esc(m.id)}" data-proj-id="${esc(p.id)}" ${assigned ? "checked" : ""} ${isAdm ? "disabled" : ""} />
                            <span class="truncate"><span class="mono">${esc(p.code)}</span> ${esc(p.name)}</span>
                          </label>
                          ${!isAdm && assigned ? `
                            <select class="select admin-prole-sel" data-member-id="${esc(m.id)}" data-proj-id="${esc(p.id)}" style="width:105px;padding:3px 5px;font-size:11px;">
                              <option value="">Default</option>
                              ${roles.filter((r) => r.id !== "admin").map((r) => `<option value="${esc(r.id)}" ${prole === r.id ? "selected" : ""}>${esc(r.id)}</option>`).join("")}
                            </select>
                          ` : ""}
                        </div>
                      `;
                    }).join("")}
                  </div>
                </div>
              `;
            }).join("")}
          </div>
        ` : tab === "matrix" ? `
          <form id="perm-matrix-form" class="panel" style="overflow:hidden;">
            <div class="panel-head">
              <div>
                <h3 style="font-size:15px;font-weight:700;">Editable RBAC Permission Matrix</h3>
                <p style="font-size:12px;color:var(--ax-subtle);">Customize capabilities across all 5 roles in this workspace.</p>
              </div>
              <button type="submit" class="btn btn-primary">Save Permission Matrix</button>
            </div>
            <div class="table-wrap">
              <table class="ax-table perm-matrix-table">
                <thead>
                  <tr>
                    <th>Permission</th>
                    ${roles.map((r) => `<th style="text-align:center;">${esc(r.label)}</th>`).join("")}
                  </tr>
                </thead>
                <tbody>
                  ${permCatalog.map((perm) => `
                    <tr>
                      <td><strong>${esc(perm.label)}</strong> <span class="mono" style="font-size:11px;color:var(--ax-faint);">${esc(perm.key)}</span></td>
                      ${roles.map((r) => {
                        const checked = Boolean(matrix[r.id] && matrix[r.id][perm.key]);
                        const locked = r.id === "admin" && perm.key === "admin.manage_roles";
                        return `<td style="text-align:center;"><input type="checkbox" class="pmx-chk" data-role="${esc(r.id)}" data-perm="${esc(perm.key)}" ${checked ? "checked" : ""} ${locked ? "disabled" : ""} /></td>`;
                      }).join("")}
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          </form>
        ` : tab === "workflows" ? `
          <div class="grid-12">
            <div class="panel panel-pad col-6 stack-16">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                <h3 style="font-size:15px;font-weight:700;">Custom Fields (F5)</h3>
                <select id="cfg-proj-sel" class="select" style="width:210px;font-size:12px;">
                  ${ws.projects.map((p) => `<option value="${esc(p.id)}" ${selProjId === p.id ? "selected" : ""}>${esc(p.code)} &middot; ${esc(p.name)}</option>`).join("")}
                </select>
              </div>
              <div style="display:flex;flex-direction:column;gap:6px;">
                ${projFields.length === 0 ? `<div style="font-size:12px;color:var(--ax-subtle);">No custom fields defined for this project.</div>` : projFields.map((cf) => `
                  <div class="att-chip">
                    <div>
                      <div style="font-size:12.5px;font-weight:600;">${esc(cf.name)} <span class="meta-pill">${esc(cf.field_type)}</span> ${cf.required ? '<span class="meta-pill">Required</span>' : ""}</div>
                      <div class="mono" style="font-size:11px;color:var(--ax-subtle);">key: ${esc(cf.field_key)}${cf.options && cf.options.length ? " · options: " + esc(cf.options.join(", ")) : ""}</div>
                    </div>
                    <button type="button" class="btn-icon btn-cf-del" data-cf-id="${esc(cf.id)}" style="color:var(--ax-red);">&times;</button>
                  </div>
                `).join("")}
              </div>
              <form id="cf-create-form" class="stack-16" style="gap:8px;padding-top:10px;border-top:1px solid var(--ax-divider);">
                <div style="display:grid;grid-template-columns:1fr 120px;gap:8px;">
                  <input id="cf-name" class="input" required placeholder="Field name (e.g., QA Owner)" />
                  <select id="cf-type" class="select">
                    <option value="text">Text</option><option value="number">Number</option><option value="date">Date</option><option value="dropdown">Dropdown</option>
                  </select>
                </div>
                <input id="cf-opts" class="input" placeholder="Dropdown options (comma-separated, if dropdown)" />
                <label style="font-size:12px;display:inline-flex;gap:6px;align-items:center;"><input id="cf-req" type="checkbox" /> Always required on tasks</label>
                <button type="submit" class="btn btn-primary">+ Add Custom Field</button>
              </form>
            </div>

            <div class="panel panel-pad col-6 stack-16">
              <h3 style="font-size:15px;font-weight:700;">Custom Status Flow &amp; Rules (F5)</h3>
              <form id="wf-save-form" class="stack-16" style="gap:10px;">
                <div>
                  <label class="label">Statuses JSON (ordered Kanban columns)</label>
                  <textarea id="wf-statuses-json" class="textarea mono" rows="5" style="font-size:11.5px;">${esc(JSON.stringify(projWf.statuses || [], null, 2))}</textarea>
                </div>
                <div>
                  <label class="label">Allowed Transitions JSON (map status_key &rarr; [allowed_next])</label>
                  <textarea id="wf-transitions-json" class="textarea mono" rows="4" style="font-size:11.5px;">${esc(JSON.stringify(projWf.transitions || {}, null, 2))}</textarea>
                </div>
                <div>
                  <label class="label">Required Fields per Status JSON (map status_key &rarr; [field_keys])</label>
                  <textarea id="wf-req-json" class="textarea mono" rows="3" style="font-size:11.5px;">${esc(JSON.stringify(projWf.required_fields || {}, null, 2))}</textarea>
                </div>
                <button type="submit" class="btn btn-primary">Save Project Workflow</button>
              </form>
            </div>
          </div>
        ` : tab === "governance" ? `
          <div class="grid-12">
            <div class="panel panel-pad col-6 stack-16">
              <h3 style="font-size:15px;font-weight:700;">Timesheet Period Locks (#14)</h3>
              <form id="ts-lock-form" style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div><label class="label">Period Start</label><input id="lock-start" class="input mono" type="date" required value="${esc(addDaysIso(TODAY_STR, -14))}" /></div>
                <div><label class="label">Period End</label><input id="lock-end" class="input mono" type="date" required value="${esc(addDaysIso(TODAY_STR, -7))}" /></div>
                <div style="grid-column:span 2;display:flex;gap:8px;">
                  <input id="lock-reason" class="input" placeholder="Lock reason (e.g., Closed Payroll)" value="Closed billing period" />
                  <button type="submit" class="btn btn-primary">Lock Period</button>
                </div>
              </form>
              <div style="display:flex;flex-direction:column;gap:6px;">
                ${locks.length === 0 ? `<div style="font-size:12px;color:var(--ax-subtle);">No locked periods.</div>` : locks.map((lk) => `
                  <div class="att-chip">
                    <span class="mono" style="font-size:12px;">${esc(lk.period_start)} &rarr; ${esc(lk.period_end)} &middot; ${esc(lk.reason)}</span>
                    <button type="button" class="btn-icon btn-lock-del" data-lock-id="${esc(lk.id)}" style="color:var(--ax-red);">&times;</button>
                  </div>
                `).join("")}
              </div>
            </div>
            <div class="panel panel-pad col-6 stack-16">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <h3 style="font-size:15px;font-weight:700;">Data Retention Policy (#14)</h3>
                <button type="button" id="btn-apply-retention" class="btn btn-soft" style="padding:6px 10px;font-size:12px;">Run Retention Purge</button>
              </div>
              <form id="retention-form" style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
                <div><label class="label">Audit Log Days</label><input id="ret-audit" class="input mono" type="number" min="30" value="${Number(ret.audit_days || 365)}" /></div>
                <div><label class="label">Archived Project Days</label><input id="ret-archive" class="input mono" type="number" min="7" value="${Number(ret.archive_days || 180)}" /></div>
                <div><label class="label">Attachment Days</label><input id="ret-att" class="input mono" type="number" min="7" value="${Number(ret.attachment_days || 365)}" /></div>
                <div><label class="label">Notification Days</label><input id="ret-notif" class="input mono" type="number" min="7" value="${Number(ret.notification_days || 90)}" /></div>
                <div style="grid-column:span 2;"><button type="submit" class="btn btn-primary">Save Retention Policy</button></div>
              </form>
            </div>
            <div class="panel panel-pad col-6 stack-16">
              <h3 style="font-size:15px;font-weight:700;">Active Projects (Archive Instead of Delete)</h3>
              <div style="display:flex;flex-direction:column;gap:6px;">
                ${ws.projects.map((p) => `
                  <div class="att-chip">
                    <span><span class="mono">${esc(p.code)}</span> <strong>${esc(p.name)}</strong></span>
                    <button type="button" class="btn btn-ghost btn-proj-archive" data-proj-id="${esc(p.id)}" style="padding:4px 9px;font-size:11.5px;color:var(--ax-red);">Archive</button>
                  </div>
                `).join("")}
              </div>
            </div>
            <div class="panel panel-pad col-6 stack-16">
              <h3 style="font-size:15px;font-weight:700;">Archived Projects (${archivedProjs.length})</h3>
              <div style="display:flex;flex-direction:column;gap:6px;">
                ${archivedProjs.length === 0 ? `<div style="font-size:12px;color:var(--ax-subtle);">No archived projects.</div>` : archivedProjs.map((p) => `
                  <div class="att-chip">
                    <span><span class="mono">${esc(p.code)}</span> ${esc(p.name)} <span style="font-size:11px;color:var(--ax-subtle);">archived ${esc((p.archived_at || "").slice(0, 10))}</span></span>
                    <button type="button" class="btn btn-soft btn-proj-restore" data-proj-id="${esc(p.id)}" style="padding:4px 9px;font-size:11.5px;">Restore</button>
                  </div>
                `).join("")}
              </div>
            </div>
          </div>
        ` : tab === "calendars" ? `
          <div class="grid-12">
            <div class="panel panel-pad col-6 stack-16">
              <h3 style="font-size:15px;font-weight:700;">Regional Work Calendars &amp; Holidays (#21)</h3>
              <form id="holiday-form" style="display:grid;grid-template-columns:1fr 120px 1fr auto;gap:8px;align-items:end;">
                <div><label class="label">Holiday Name</label><input id="hol-name" class="input" required placeholder="e.g., Republic Day" /></div>
                <div><label class="label">Region</label><input id="hol-reg" class="input mono" value="GLOBAL" /></div>
                <div><label class="label">Date</label><input id="hol-date" class="input mono" type="date" required value="${esc(TODAY_STR)}" /></div>
                <button type="submit" class="btn btn-primary">Add</button>
              </form>
              <div style="display:flex;flex-direction:column;gap:6px;">
                ${holidays.length === 0 ? `<div style="font-size:12px;color:var(--ax-subtle);">No holidays configured.</div>` : holidays.map((h) => `
                  <div class="att-chip">
                    <span class="mono" style="font-size:12px;">${esc(h.holiday_date)} &middot; [${esc(h.region_code)}] ${esc(h.name)}</span>
                    <button type="button" class="btn-icon btn-hol-del" data-hol-id="${esc(h.id)}" style="color:var(--ax-red);">&times;</button>
                  </div>
                `).join("")}
              </div>
              <div style="font-size:12px;color:var(--ax-subtle);padding-top:6px;border-top:1px solid var(--ax-divider);">
                Active Regions: ${regions.map((r) => `<span class="badge-role mono">${esc(r.region_code)} (${esc(r.work_days)})</span>`).join(" ") || "Default Mon–Fri"}
              </div>
            </div>
            <div class="panel panel-pad col-6 stack-16">
              <h3 style="font-size:15px;font-weight:700;">Approved Team Leaves (Capacity Subtracted)</h3>
              <form id="leave-form" style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label class="label">Member</label>
                  <select id="lv-member" class="select">${ws.team.map((m) => `<option value="${esc(m.id)}">${esc(m.name)}</option>`).join("")}</select>
                </div>
                <div><label class="label">Hours/Day</label><input id="lv-hrs" class="input mono" type="number" step="0.5" min="1" max="12" value="8" /></div>
                <div><label class="label">Start Date</label><input id="lv-start" class="input mono" type="date" required value="${esc(TODAY_STR)}" /></div>
                <div><label class="label">End Date</label><input id="lv-end" class="input mono" type="date" required value="${esc(TODAY_STR)}" /></div>
                <div style="grid-column:span 2;display:flex;gap:8px;">
                  <input id="lv-notes" class="input" placeholder="Leave type / reason" value="Annual Leave" />
                  <button type="submit" class="btn btn-primary">Record Leave</button>
                </div>
              </form>
              <div style="display:flex;flex-direction:column;gap:6px;">
                ${leaves.length === 0 ? `<div style="font-size:12px;color:var(--ax-subtle);">No recorded leaves.</div>` : leaves.map((lv) => {
                  const mm = ws.team.find((x) => x.id === lv.member_id);
                  return `
                    <div class="att-chip">
                      <span class="mono" style="font-size:11.5px;">${esc(mm ? mm.name : lv.member_id)} &middot; ${esc(lv.start_date)}..${esc(lv.end_date)} (${Number(lv.hours_per_day).toFixed(1)}h/d)</span>
                      <button type="button" class="btn-icon btn-lv-del" data-lv-id="${esc(lv.id)}" style="color:var(--ax-red);">&times;</button>
                    </div>
                  `;
                }).join("")}
              </div>
            </div>
          </div>
        ` : tab === "audit" ? `
          <div class="panel" style="overflow:hidden;">
            <div class="panel-head">
              <div>
                <h3 style="font-size:15px;font-weight:700;">Immutable Security &amp; Compliance Audit Log (#13)</h3>
                <p style="font-size:12px;color:var(--ax-subtle);">UTC timestamps, before/after state diffs, logins, failures, exports, and Estimate Ai calls. Protected against edit or delete.</p>
              </div>
              <div style="display:flex;gap:8px;align-items:center;">
                <input id="audit-action-filter" class="input mono" placeholder="Filter action (e.g., auth.)" value="${esc(state.auditFilter || "")}" style="width:180px;padding:6px 10px;font-size:12px;" />
                <button type="button" id="btn-audit-refresh" class="btn btn-primary" style="padding:6px 12px;font-size:12px;">Load Logs</button>
                <button type="button" id="btn-audit-export" class="btn btn-ghost" style="padding:6px 12px;font-size:12px;">Export CSV</button>
              </div>
            </div>
            <div class="table-wrap">
              <table class="ax-table">
                <thead><tr><th>UTC Time</th><th>Actor</th><th>Event Type</th><th>Action &amp; Diff</th><th>Target</th><th>Status</th></tr></thead>
                <tbody>
                  ${auditLogs.length === 0 ? `<tr><td colspan="6" style="text-align:center;padding:24px;color:var(--ax-subtle);">Click "Load Logs" to inspect the immutable audit trail.</td></tr>` : auditLogs.map((a) => `
                    <tr>
                      <td class="mono" style="font-size:11px;white-space:nowrap;">${esc(a.created_at)}</td>
                      <td style="font-size:12px;">${esc(a.actor_login || a.actor_id || "system")}</td>
                      <td class="mono" style="font-size:11.5px;font-weight:600;">${esc(a.event_type)}</td>
                      <td style="font-size:12px;">${esc(a.action)}${a.before_json || a.after_json ? `<div class="mono" style="font-size:10.5px;color:var(--ax-subtle);margin-top:2px;">Before: ${esc(a.before_json || "{}")} &rarr; After: ${esc(a.after_json || "{}")}</div>` : ""}</td>
                      <td class="mono" style="font-size:11px;">${esc(a.target_type || "")} ${esc(a.target_id || "")}</td>
                      <td><span class="badge-role">${esc(a.status || "success")}</span></td>
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          </div>
        ` : `
          <div class="grid-12">
            <div class="panel panel-pad col-6 stack-16">
              <h3 style="font-size:15px;font-weight:700;">Invite or Create Member in Current Workspace</h3>
              <form id="ws-add-member-form" class="stack-16" style="gap:10px;">
                <div>
                  <label class="label">Add Existing Account</label>
                  <select id="wsm-existing" class="select">
                    <option value="">-- Or create new user below --</option>
                    ${(ws.allAccounts || []).map((a) => `<option value="${esc(a.id)}">${esc(a.name)} (${esc(a.login_id)})</option>`).join("")}
                  </select>
                </div>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                  <input id="wsm-login" class="input mono" placeholder="New Login ID (if creating)" />
                  <input id="wsm-name" class="input" placeholder="Full Name (if creating)" />
                </div>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                  <input id="wsm-email" class="input" placeholder="Email address" />
                  <input id="wsm-pw" class="input" type="password" placeholder="Initial password (8+ chars)" />
                </div>
                <div>
                  <label class="label">Workspace Role</label>
                  <select id="wsm-role" class="select">
                    ${roles.map((r) => `<option value="${esc(r.id)}" ${r.id === "team_member" ? "selected" : ""}>${esc(r.label)}</option>`).join("")}
                  </select>
                </div>
                <button type="submit" class="btn btn-primary">Add to Workspace</button>
              </form>
            </div>

            <div class="panel panel-pad col-6 stack-16">
              <h3 style="font-size:15px;font-weight:700;">Your Workspaces (${(ws.workspaces || []).length})</h3>
              <div style="display:flex;flex-direction:column;gap:8px;">
                ${(ws.workspaces || []).map((w) => `
                  <div class="att-chip">
                    <div>
                      <div style="font-size:13.5px;font-weight:700;">${esc(w.name)} <span class="badge-role">${esc(w.role_id)}</span></div>
                      <div class="mono" style="font-size:11px;color:var(--ax-subtle);">${esc(w.client_name)} &middot; domain: ${esc(w.mail_domain)}</div>
                    </div>
                    ${w.id === ws.currentWorkspace.id ? `<span class="scan-badge">Active</span>` : `<button type="button" class="btn btn-ghost btn-ws-switch-inline" data-ws-id="${esc(w.id)}" style="padding:5px 10px;font-size:12px;">Switch</button>`}
                  </div>
                `).join("")}
              </div>
              <button type="button" id="btn-open-new-ws-modal" class="btn btn-soft">+ Create New Client Workspace</button>
            </div>
          </div>
        `}
      </div>
    `;
  }

  function bindAdminEnterpriseEvents(ctx, root, ws) {
    const { state, apiFetch, showToast, render, getAuthToken } = ctx;
    const applyRes = ctx.applyWriteResponse || ((r) => { if (r && r.workspace) state.workspace = r.workspace; return state.workspace; });

    root.querySelectorAll("[data-admin-tab]").forEach((b) => {
      b.onclick = async () => {
        state.adminTab = b.getAttribute("data-admin-tab");
        if (state.adminTab === "audit") {
          try {
            const res = await apiFetch("/api/audit-logs?limit=50");
            state.auditLogs = res.logs || [];
          } catch (_) {}
        }
        render();
      };
    });

    const invForm = document.getElementById("admin-invite-form");
    if (invForm) invForm.onsubmit = async (e) => {
      e.preventDefault();
      try {
        const res = await apiFetch("/api/admin/users/invite", {
          method: "POST",
          body: JSON.stringify({
            name: document.getElementById("inv-u-name").value.trim(),
            login_id: document.getElementById("inv-u-login").value.trim(),
            email: document.getElementById("inv-u-email").value.trim(),
            role_id: document.getElementById("inv-u-role").value
          })
        });
        state.lastInviteToken = res.invite_token;
        applyRes(res);
        state.adminMsg = "Invite created. Share token with the user to activate their account.";
        render();
      } catch (err) { state.adminErr = err.message; render(); }
    };

    root.querySelectorAll(".btn-user-status").forEach((b) => {
      b.onclick = async () => {
        const mid = b.getAttribute("data-member-id");
        const nextActive = b.getAttribute("data-next-active") === "1";
        try {
          const res = await apiFetch("/api/admin/users/" + mid + "/status", {
            method: "PATCH",
            body: JSON.stringify({ is_active: nextActive })
          });
          applyRes(res);
          showToast(nextActive ? "User reactivated" : "User deactivated");
          render();
        } catch (err) { showToast(err.message); }
      };
    });

    const lockForm = document.getElementById("ts-lock-form");
    if (lockForm) lockForm.onsubmit = async (e) => {
      e.preventDefault();
      try {
        const res = await apiFetch("/api/timesheets/locks", {
          method: "POST",
          body: JSON.stringify({
            period_start: document.getElementById("lock-start").value,
            period_end: document.getElementById("lock-end").value,
            reason: document.getElementById("lock-reason").value.trim()
          })
        });
        applyRes(res);
        showToast("Timesheet period locked");
        render();
      } catch (err) { showToast(err.message); }
    };

    root.querySelectorAll(".btn-lock-del").forEach((b) => {
      b.onclick = async () => {
        const res = await apiFetch("/api/timesheets/locks/" + b.getAttribute("data-lock-id"), { method: "DELETE" });
        applyRes(res);
        showToast("Period lock removed");
        render();
      };
    });

    const retForm = document.getElementById("retention-form");
    if (retForm) retForm.onsubmit = async (e) => {
      e.preventDefault();
      const res = await apiFetch("/api/admin/retention", {
        method: "PUT",
        body: JSON.stringify({
          audit_days: Number(document.getElementById("ret-audit").value),
          archive_days: Number(document.getElementById("ret-archive").value),
          attachment_days: Number(document.getElementById("ret-att").value),
          notification_days: Number(document.getElementById("ret-notif").value)
        })
      });
      applyRes(res);
      showToast("Retention policy saved");
      render();
    };

    const btnRetApply = document.getElementById("btn-apply-retention");
    if (btnRetApply) btnRetApply.onclick = async () => {
      const res = await apiFetch("/api/admin/retention/apply", { method: "POST", body: JSON.stringify({}) });
      applyRes(res);
      showToast("Retention sweep complete");
      render();
    };

    root.querySelectorAll(".btn-proj-archive").forEach((b) => {
      b.onclick = async () => {
        const res = await apiFetch("/api/projects/" + b.getAttribute("data-proj-id") + "/archive", { method: "POST", body: JSON.stringify({}) });
        applyRes(res);
        showToast("Project archived (timesheets preserved)");
        render();
      };
    });

    root.querySelectorAll(".btn-proj-restore").forEach((b) => {
      b.onclick = async () => {
        const res = await apiFetch("/api/projects/" + b.getAttribute("data-proj-id") + "/restore", { method: "POST", body: JSON.stringify({}) });
        applyRes(res);
        showToast("Project restored");
        render();
      };
    });

    const holForm = document.getElementById("holiday-form");
    if (holForm) holForm.onsubmit = async (e) => {
      e.preventDefault();
      const res = await apiFetch("/api/calendars/holidays", {
        method: "POST",
        body: JSON.stringify({
          name: document.getElementById("hol-name").value.trim(),
          region_code: document.getElementById("hol-reg").value.trim(),
          holiday_date: document.getElementById("hol-date").value
        })
      });
      applyRes(res);
      showToast("Holiday added");
      render();
    };

    root.querySelectorAll(".btn-hol-del").forEach((b) => {
      b.onclick = async () => {
        const res = await apiFetch("/api/calendars/holidays/" + b.getAttribute("data-hol-id"), { method: "DELETE" });
        applyRes(res);
        render();
      };
    });

    const lvForm = document.getElementById("leave-form");
    if (lvForm) lvForm.onsubmit = async (e) => {
      e.preventDefault();
      const res = await apiFetch("/api/calendars/leaves", {
        method: "POST",
        body: JSON.stringify({
          member_id: document.getElementById("lv-member").value,
          hours_per_day: Number(document.getElementById("lv-hrs").value) || 8,
          start_date: document.getElementById("lv-start").value,
          end_date: document.getElementById("lv-end").value,
          notes: document.getElementById("lv-notes").value.trim(),
          status: "approved"
        })
      });
      applyRes(res);
      showToast("Approved leave recorded");
      render();
    };

    root.querySelectorAll(".btn-lv-del").forEach((b) => {
      b.onclick = async () => {
        const res = await apiFetch("/api/calendars/leaves/" + b.getAttribute("data-lv-id"), { method: "DELETE" });
        applyRes(res);
        render();
      };
    });

    const btnAuditRef = document.getElementById("btn-audit-refresh");
    if (btnAuditRef) btnAuditRef.onclick = async () => {
      const f = (document.getElementById("audit-action-filter").value || "").trim();
      state.auditFilter = f;
      const res = await apiFetch("/api/audit-logs?limit=50" + (f ? "&event_type=" + encodeURIComponent(f) : ""));
      state.auditLogs = res.logs || [];
      render();
    };

    const btnAuditExp = document.getElementById("btn-audit-export");
    if (btnAuditExp) btnAuditExp.onclick = async () => {
      const headers = {};
      const tok = getAuthToken();
      if (tok) headers["Authorization"] = "Bearer " + tok;
      if (ws.currentWorkspace) headers["X-Workspace-Id"] = ws.currentWorkspace.id;
      const resp = await fetch("/api/audit-logs/export", { headers });
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = "axitex-audit-log.csv"; a.click();
      URL.revokeObjectURL(url);
    };

    root.querySelectorAll(".admin-role-sel").forEach((sel) => {
      sel.onchange = async () => {
        try {
          const res = await apiFetch("/api/admin/users/" + sel.getAttribute("data-member-id") + "/role", {
            method: "PUT", body: JSON.stringify({ role_id: sel.value })
          });
          state.workspace = res.workspace;
          state.adminMsg = "Updated workspace role.";
          render();
        } catch (err) { state.adminErr = err.message; render(); }
      };
    });

    root.querySelectorAll(".admin-prole-sel").forEach((sel) => {
      sel.onchange = async () => {
        const mid = sel.getAttribute("data-member-id");
        const pid = sel.getAttribute("data-proj-id");
        const mem = ws.team.find((m) => m.id === mid);
        if (!mem) return;
        const proles = Object.assign({}, mem.project_roles || {});
        if (sel.value) proles[pid] = sel.value;
        else delete proles[pid];
        const res = await apiFetch("/api/admin/users/" + mid + "/projects", {
          method: "PUT", body: JSON.stringify({ project_ids: mem.assigned_project_ids || [], project_roles: proles })
        });
        state.workspace = res.workspace;
        showToast("Updated per-project role");
        render();
      };
    });

    const pmxForm = document.getElementById("perm-matrix-form");
    if (pmxForm) {
      pmxForm.onsubmit = async (e) => {
        e.preventDefault();
        const matrix = {};
        pmxForm.querySelectorAll(".pmx-chk").forEach((chk) => {
          const r = chk.getAttribute("data-role");
          const p = chk.getAttribute("data-perm");
          if (!matrix[r]) matrix[r] = {};
          matrix[r][p] = chk.checked;
        });
        try {
          const res = await apiFetch("/api/admin/permissions", { method: "PUT", body: JSON.stringify({ matrix }) });
          state.workspace = res.workspace;
          state.adminMsg = "Permission matrix saved.";
          showToast("Permission matrix updated");
          render();
        } catch (err) { state.adminErr = err.message; render(); }
      };
    }

    const cfgSel = document.getElementById("cfg-proj-sel");
    if (cfgSel) cfgSel.onchange = (e) => { state.configProjectId = e.target.value; render(); };

    const cfForm = document.getElementById("cf-create-form");
    if (cfForm) cfForm.onsubmit = async (e) => {
      e.preventDefault();
      const pid = document.getElementById("cfg-proj-sel").value;
      try {
        const res = await apiFetch("/api/projects/" + pid + "/custom-fields", {
          method: "POST",
          body: JSON.stringify({
            name: document.getElementById("cf-name").value.trim(),
            field_type: document.getElementById("cf-type").value,
            options: document.getElementById("cf-opts").value,
            required: document.getElementById("cf-req").checked
          })
        });
        state.workspace = res.workspace;
        showToast("Custom field added");
        render();
      } catch (err) { showToast(err.message); }
    };

    root.querySelectorAll(".btn-cf-del").forEach((b) => {
      b.onclick = async () => {
        const res = await apiFetch("/api/custom-fields/" + b.getAttribute("data-cf-id"), { method: "DELETE" });
        state.workspace = res.workspace;
        render();
      };
    });

    const wfForm = document.getElementById("wf-save-form");
    if (wfForm) wfForm.onsubmit = async (e) => {
      e.preventDefault();
      const pid = document.getElementById("cfg-proj-sel").value;
      try {
        const statuses = JSON.parse(document.getElementById("wf-statuses-json").value);
        const transitions = JSON.parse(document.getElementById("wf-transitions-json").value);
        const required_fields = JSON.parse(document.getElementById("wf-req-json").value);
        const res = await apiFetch("/api/projects/" + pid + "/workflow", {
          method: "PUT",
          body: JSON.stringify({ statuses, transitions, required_fields })
        });
        state.workspace = res.workspace;
        showToast("Project workflow saved");
        render();
      } catch (err) { showToast(err.message); }
    };

    const wsmForm = document.getElementById("ws-add-member-form");
    if (wsmForm) wsmForm.onsubmit = async (e) => {
      e.preventDefault();
      try {
        const res = await apiFetch("/api/workspaces/current/members", {
          method: "POST",
          body: JSON.stringify({
            member_id: document.getElementById("wsm-existing").value || undefined,
            login_id: document.getElementById("wsm-login").value.trim(),
            name: document.getElementById("wsm-name").value.trim(),
            email: document.getElementById("wsm-email").value.trim(),
            password: document.getElementById("wsm-pw").value,
            role_id: document.getElementById("wsm-role").value
          })
        });
        state.workspace = res.workspace;
        showToast("Member added to workspace");
        render();
      } catch (err) { showToast(err.message); }
    };

    root.querySelectorAll(".btn-ws-switch-inline").forEach((b) => {
      b.onclick = async () => {
        const res = await apiFetch("/api/workspaces/switch", { method: "POST", body: JSON.stringify({ workspace_id: b.getAttribute("data-ws-id") }) });
        state.workspace = res.workspace;
        state.selectedProjectId = "all";
        showToast("Switched workspace");
        render();
      };
    });

    const btnNewWs = document.getElementById("btn-open-new-ws-modal");
    if (btnNewWs) btnNewWs.onclick = () => { state.newWorkspaceModal = true; render(); };
  }

  function renderNewWorkspaceModal(ctx) {
    if (!ctx.state.newWorkspaceModal) return "";
    return `
      <div class="modal-backdrop" id="new-ws-modal-bg">
        <div class="modal-box">
          <div class="panel-head">
            <h3 style="font-size:16px;font-weight:700;">Create Isolated Tenant Workspace (F10)</h3>
            <button type="button" class="btn-icon" id="btn-close-new-ws" style="font-size:18px;">&times;</button>
          </div>
          <form id="new-ws-form" style="padding:20px 24px;display:flex;flex-direction:column;gap:12px;">
            <div><label class="label">Workspace Name</label><input id="nws-name" class="input" required placeholder="e.g., Meridian Enterprise Delivery" /></div>
            <div><label class="label">Client / Organization</label><input id="nws-client" class="input" placeholder="e.g., Meridian Corp" /></div>
            <div style="display:grid;grid-template-columns:1fr 120px;gap:10px;">
              <div><label class="label">Inbound Mail Domain</label><input id="nws-domain" class="input mono" value="client.axitex.local" /></div>
              <div><label class="label">Accent Color</label><input id="nws-color" class="input" type="color" value="#8B1E20" /></div>
            </div>
            <div style="display:flex;justify-content:flex-end;gap:8px;padding-top:10px;border-top:1px solid var(--ax-divider);">
              <button type="button" id="btn-cancel-new-ws" class="btn btn-ghost">Cancel</button>
              <button type="submit" class="btn btn-primary">Create &amp; Switch</button>
            </div>
          </form>
        </div>
      </div>
    `;
  }

  return {
    can,
    getStatusesForProject,
    renderTaskModal,
    bindTaskModalEvents,
    renderNotificationsDrawer,
    bindNotificationDrawerEvents,
    renderAutomationsView,
    bindAutomationsEvents,
    renderIntegrationsView,
    bindIntegrationsEvents,
    renderAdminConsole,
    bindAdminEnterpriseEvents,
    renderNewWorkspaceModal
  };
})();
"""
