/* ============================================================================
 * Label Studio Enterprise Features — Dashboard SPA
 * ----------------------------------------------------------------------------
 * Single-file React app. No build step. Loaded by dashboard.html via <script>.
 *
 * Panels:
 *   - Overview     project info + progress
 *   - Members      list + add + pause/unpause + caps
 *   - Workflow     edit ProjectWorkflowSettings
 *   - Assignments  list + bulk assign
 *   - Agreement    compute + display Cohen's / Fleiss' / IoU
 *   - Comments     project-scoped comment viewer
 *   - Audit Log    filterable, paginated
 *   - History      annotation-history lookup by ID
 *   - Workspaces   list + create + manage members + add projects
 *
 * All panels talk to /api/enterprise/... endpoints from the sidecar app.
 * ========================================================================== */

(function () {
  "use strict";

  const { useState, useEffect, useCallback, useMemo, useRef } = React;
  const html = htm.bind(React.createElement);

  const BOOT = window.LS_ENTERPRISE_BOOTSTRAP || {};
  const PROJECT_ID = BOOT.projectId;
  const PROJECT_TITLE = BOOT.projectTitle || "Project";
  const API_BASE = BOOT.apiBase || "/api/enterprise";
  const LS_API_BASE = BOOT.lsApiBase || "/api";
  const LS_BASE = BOOT.labelStudioBase || "";

  // ===========================================================================
  // API client
  // ===========================================================================

  function getCsrf() {
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    return (m && m[1]) || BOOT.csrfToken || "";
  }

  async function apiCall(method, path, body) {
    const url = path.startsWith("http") ? path : path.startsWith("/") ? path : `${API_BASE}/${path}`;
    const opts = {
      method,
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCsrf(),
      },
    };
    if (body !== undefined) opts.body = JSON.stringify(body);
    const r = await fetch(url, opts);
    if (r.status === 204) return null;
    let payload = null;
    try { payload = await r.json(); } catch (e) { /* non-json */ }
    if (!r.ok) {
      const err = new Error(`HTTP ${r.status}${payload && payload.detail ? `: ${payload.detail}` : ""}`);
      err.status = r.status;
      err.payload = payload;
      throw err;
    }
    return payload;
  }

  const api = {
    get:    (p)    => apiCall("GET",    p),
    post:   (p, b) => apiCall("POST",   p, b),
    patch:  (p, b) => apiCall("PATCH",  p, b),
    put:    (p, b) => apiCall("PUT",    p, b),
    del:    (p)    => apiCall("DELETE", p),
  };

  // Build URLs scoped to the current project.
  const proj = {
    members:      ()           => `${API_BASE}/projects/${PROJECT_ID}/members/`,
    member:       (id)         => `${API_BASE}/projects/${PROJECT_ID}/members/${id}/`,
    pause:        (id)         => `${API_BASE}/projects/${PROJECT_ID}/members/${id}/pause/`,
    unpause:      (id)         => `${API_BASE}/projects/${PROJECT_ID}/members/${id}/unpause/`,
    workflow:     ()           => `${API_BASE}/projects/${PROJECT_ID}/workflow/`,
    assignments:  ()           => `${API_BASE}/projects/${PROJECT_ID}/assignments/`,
    bulkAssign:   ()           => `${API_BASE}/projects/${PROJECT_ID}/assignments/bulk/`,
    progress:     ()           => `${API_BASE}/projects/${PROJECT_ID}/progress/`,
    agreement:    (iou)        => `${API_BASE}/projects/${PROJECT_ID}/agreement/${iou ? `?iou_threshold=${iou}` : ""}`,
    comments:       (qs)         => `${API_BASE}/projects/${PROJECT_ID}/comments/${qs ? `?${qs}` : ""}`,
    comment:        (id)         => `${API_BASE}/projects/${PROJECT_ID}/comments/${id}/`,
    markResolved:   (id)         => `${API_BASE}/projects/${PROJECT_ID}/comments/${id}/mark-resolved/`,
    audit:          (qs)         => `${API_BASE}/projects/${PROJECT_ID}/audit/${qs ? `?${qs}` : ""}`,
    nextReview:     ()           => `${API_BASE}/projects/${PROJECT_ID}/next-review/`,
    reviewAnnotation:(id)        => `${API_BASE}/annotations/${id}/review/`,
  };

  // ===========================================================================
  // Hooks
  // ===========================================================================

  function useFetch(url, deps) {
    const [state, setState] = useState({ data: null, loading: true, error: null });
    const reload = useCallback(() => {
      setState((s) => ({ ...s, loading: true, error: null }));
      api.get(url)
        .then((data) => setState({ data, loading: false, error: null }))
        .catch((error) => setState({ data: null, loading: false, error }));
    }, [url]);
    // eslint-disable-next-line
    useEffect(() => { reload(); }, deps || [url]);
    return [state, reload];
  }

  function useToast() {
    const [toast, setToast] = useState(null);
    const show = useCallback((message, kind = "info") => {
      setToast({ message, kind, at: Date.now() });
      setTimeout(() => setToast((t) => (t && t.at && Date.now() - t.at >= 3000 ? null : t)), 3100);
    }, []);
    return [toast, show];
  }

  // ===========================================================================
  // Small UI primitives
  // ===========================================================================

  function Button({ children, onClick, variant = "primary", disabled, type = "button", title }) {
    const styles = {
      primary:  "bg-blue-600 hover:bg-blue-700 text-white",
      ghost:    "bg-transparent hover:bg-slate-100 text-slate-700",
      danger:   "bg-red-600 hover:bg-red-700 text-white",
      neutral:  "bg-slate-200 hover:bg-slate-300 text-slate-800",
      outline:  "border border-slate-300 hover:bg-slate-50 text-slate-700",
    };
    return html`
      <button type=${type} onClick=${onClick} disabled=${disabled} title=${title}
              class="${styles[variant]} px-3 py-1.5 rounded-md text-sm font-medium
                     disabled:opacity-50 disabled:cursor-not-allowed transition">
        ${children}
      </button>`;
  }

  function Card({ title, action, children }) {
    return html`
      <div class="bg-white rounded-lg shadow-sm border border-slate-200">
        ${title || action
          ? html`<div class="flex items-center justify-between px-5 py-3 border-b border-slate-100">
                   <h3 class="text-sm font-semibold text-slate-700">${title}</h3>
                   <div>${action}</div>
                 </div>`
          : null}
        <div class="p-5">${children}</div>
      </div>`;
  }

  function Modal({ open, onClose, title, children, footer }) {
    if (!open) return null;
    return html`
      <div class="fixed inset-0 z-50 flex items-center justify-center bg-black/40"
           onClick=${onClose}>
        <div class="bg-white rounded-lg shadow-xl max-w-lg w-full mx-4 max-h-[90vh] flex flex-col"
             onClick=${(e) => e.stopPropagation()}>
          <div class="flex items-center justify-between px-5 py-3 border-b">
            <h3 class="text-base font-semibold">${title}</h3>
            <button onClick=${onClose} class="text-slate-400 hover:text-slate-700 text-xl leading-none">×</button>
          </div>
          <div class="px-5 py-4 overflow-auto scroll-thin">${children}</div>
          ${footer ? html`<div class="px-5 py-3 border-t bg-slate-50 flex gap-2 justify-end">${footer}</div>` : null}
        </div>
      </div>`;
  }

  function TextInput({ value, onChange, placeholder, type = "text", disabled }) {
    return html`
      <input type=${type} value=${value || ""} placeholder=${placeholder}
             disabled=${disabled}
             onChange=${(e) => onChange(e.target.value)}
             class="w-full border border-slate-300 rounded-md px-2.5 py-1.5 text-sm
                    focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent
                    disabled:bg-slate-50 disabled:text-slate-500" />`;
  }

  function Select({ value, onChange, options, disabled }) {
    return html`
      <select value=${value} onChange=${(e) => onChange(e.target.value)} disabled=${disabled}
              class="w-full border border-slate-300 rounded-md px-2.5 py-1.5 text-sm bg-white
                     focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent">
        ${options.map((o) => html`<option key=${o.value} value=${o.value}>${o.label}</option>`)}
      </select>`;
  }

  function Field({ label, children, hint }) {
    return html`
      <div class="mb-3">
        <label class="block text-xs font-medium text-slate-600 mb-1">${label}</label>
        ${children}
        ${hint ? html`<p class="text-xs text-slate-500 mt-1">${hint}</p>` : null}
      </div>`;
  }

  function Spinner() {
    return html`<span class="spinner" aria-label="loading"/>`;
  }

  function ErrorBlock({ error }) {
    if (!error) return null;
    return html`
      <div class="bg-red-50 border border-red-200 text-red-800 rounded-md px-3 py-2 text-sm">
        ${error.message || String(error)}
      </div>`;
  }

  function Empty({ children }) {
    return html`<div class="text-sm text-slate-500 italic py-4">${children}</div>`;
  }

  function Toast({ toast }) {
    if (!toast) return null;
    const colors = {
      info:    "bg-slate-800 text-white",
      success: "bg-emerald-600 text-white",
      error:   "bg-red-600 text-white",
    };
    return html`
      <div class="fixed bottom-6 right-6 ${colors[toast.kind] || colors.info} px-4 py-2 rounded-md shadow-lg text-sm z-50">
        ${toast.message}
      </div>`;
  }

  function Badge({ children, color = "slate" }) {
    const c = {
      slate:   "bg-slate-100 text-slate-700",
      blue:    "bg-blue-100 text-blue-700",
      green:   "bg-emerald-100 text-emerald-700",
      red:     "bg-red-100 text-red-700",
      amber:   "bg-amber-100 text-amber-800",
      purple:  "bg-purple-100 text-purple-700",
    }[color] || "bg-slate-100 text-slate-700";
    return html`<span class="${c} px-2 py-0.5 rounded text-xs font-medium">${children}</span>`;
  }

  function fmtDate(s) {
    if (!s) return "—";
    try {
      const d = new Date(s);
      return d.toLocaleString();
    } catch (e) { return s; }
  }

  // ===========================================================================
  // OVERVIEW PANEL
  // ===========================================================================

  function OverviewPanel() {
    const [progress] = useFetch(proj.progress());
    const [members] = useFetch(proj.members());
    const [workflow] = useFetch(proj.workflow());

    return html`
      <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
        <${Card} title="Project">
          <dl class="space-y-1.5 text-sm">
            <div class="flex justify-between"><dt class="text-slate-500">ID</dt><dd>${PROJECT_ID}</dd></div>
            <div class="flex justify-between"><dt class="text-slate-500">Title</dt><dd class="font-medium truncate ml-2">${PROJECT_TITLE}</dd></div>
            <div class="flex justify-between"><dt class="text-slate-500">Annotators per task</dt>
              <dd>${workflow.loading ? html`<${Spinner}/>` : workflow.data && workflow.data.annotators_per_task}</dd></div>
            <div class="flex justify-between"><dt class="text-slate-500">Require review</dt>
              <dd>${workflow.loading ? "" : workflow.data && (workflow.data.require_review ? "Yes" : "No")}</dd></div>
            <div class="flex justify-between"><dt class="text-slate-500">Auto-pause at</dt>
              <dd>${workflow.loading ? "" : (workflow.data && workflow.data.auto_pause_at_annotations) || "—"}</dd></div>
          </dl>
        </${Card}>

        <${Card} title="Progress">
          ${progress.loading ? html`<${Spinner}/>` : progress.error
            ? html`<${ErrorBlock} error=${progress.error}/>`
            : html`
              <dl class="space-y-1.5 text-sm">
                ${Object.entries(progress.data || {}).map(([k, v]) => html`
                  <div class="flex justify-between" key=${k}>
                    <dt class="text-slate-500 capitalize">${k.replace(/_/g, " ")}</dt>
                    <dd class="font-medium">${typeof v === "number" ? v.toLocaleString() : String(v)}</dd>
                  </div>`)}
              </dl>`}
        </${Card}>

        <${Card} title="Members">
          ${members.loading ? html`<${Spinner}/>` : html`
            <div class="text-sm">
              <div class="flex justify-between mb-2">
                <span class="text-slate-500">Total</span>
                <span class="font-medium">${(members.data || []).length}</span>
              </div>
              ${["manager", "reviewer", "annotator"].map((role) => {
                const n = (members.data || []).filter((m) => m.role === role).length;
                return html`
                  <div class="flex justify-between" key=${role}>
                    <span class="text-slate-500 capitalize">${role}s</span>
                    <span>${n}</span>
                  </div>`;
              })}
              <div class="flex justify-between mt-2 pt-2 border-t">
                <span class="text-slate-500">Paused</span>
                <span class="text-amber-700">${(members.data || []).filter((m) => m.is_paused).length}</span>
              </div>
            </div>`}
        </${Card}>
      </div>`;
  }

  // ===========================================================================
  // MEMBERS PANEL
  // ===========================================================================

  function MembersPanel({ showToast }) {
    const [state, reload] = useFetch(proj.members());
    const [showAdd, setShowAdd] = useState(false);
    const [editing, setEditing] = useState(null);

    const addMember = useCallback(async (form) => {
      try {
        await api.post(proj.members(), form);
        showToast("Member added", "success");
        setShowAdd(false);
        reload();
      } catch (e) {
        showToast(e.message, "error");
      }
    }, [reload, showToast]);

    const removeMember = useCallback(async (m) => {
      if (!confirm(`Remove ${m.user_username || m.user} from this project?`)) return;
      try {
        await api.del(proj.member(m.id));
        showToast("Member removed", "success");
        reload();
      } catch (e) { showToast(e.message, "error"); }
    }, [reload, showToast]);

    const togglePause = useCallback(async (m) => {
      try {
        if (m.is_paused) {
          await api.post(proj.unpause(m.id), {});
          showToast("Unpaused", "success");
        } else {
          const reason = prompt("Reason for pausing (optional):", "") || "";
          await api.post(proj.pause(m.id), { reason });
          showToast("Paused", "success");
        }
        reload();
      } catch (e) { showToast(e.message, "error"); }
    }, [reload, showToast]);

    const saveEdit = useCallback(async (form) => {
      try {
        await api.patch(proj.member(editing.id), {
          role: form.role,
          max_annotations: form.max_annotations === "" ? null : Number(form.max_annotations),
        });
        showToast("Saved", "success");
        setEditing(null);
        reload();
      } catch (e) { showToast(e.message, "error"); }
    }, [editing, reload, showToast]);

    return html`
      <${Card} title="Members"
        action=${html`<${Button} onClick=${() => setShowAdd(true)}>+ Add member</${Button}>`}>
        ${state.loading ? html`<${Spinner}/>` : state.error
          ? html`<${ErrorBlock} error=${state.error}/>`
          : (state.data || []).length === 0
          ? html`<${Empty}>No members yet. Add one above.</${Empty}>`
          : html`
            <table class="w-full text-sm">
              <thead>
                <tr class="text-left text-xs uppercase tracking-wide text-slate-500 border-b">
                  <th class="py-2 pr-3">User</th>
                  <th class="py-2 pr-3">Role</th>
                  <th class="py-2 pr-3">Status</th>
                  <th class="py-2 pr-3">Cap</th>
                  <th class="py-2 pr-3">Joined</th>
                  <th class="py-2 pr-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                ${(state.data || []).map((m) => html`
                  <tr class="border-b last:border-0" key=${m.id}>
                    <td class="py-2 pr-3">
                      <div class="font-medium">${m.user_username || `user#${m.user}`}</div>
                      <div class="text-slate-500 text-xs">${m.user_email || ""}</div>
                    </td>
                    <td class="py-2 pr-3">
                      <${Badge} color=${m.role === "manager" ? "purple" : m.role === "reviewer" ? "blue" : "slate"}>
                        ${m.role}
                      </${Badge}>
                    </td>
                    <td class="py-2 pr-3">
                      ${m.is_paused
                        ? html`<${Badge} color="amber">paused</${Badge}>
                               <div class="text-xs text-slate-500 mt-0.5 truncate max-w-xs" title=${m.paused_reason}>${m.paused_reason || ""}</div>`
                        : html`<${Badge} color="green">active</${Badge}>`}
                    </td>
                    <td class="py-2 pr-3 text-slate-700">${m.max_annotations || "—"}</td>
                    <td class="py-2 pr-3 text-slate-500 text-xs">${fmtDate(m.created_at)}</td>
                    <td class="py-2 pr-3 text-right space-x-1 whitespace-nowrap">
                      <${Button} variant="ghost" onClick=${() => togglePause(m)}>
                        ${m.is_paused ? "Unpause" : "Pause"}
                      </${Button}>
                      <${Button} variant="ghost" onClick=${() => setEditing(m)}>Edit</${Button}>
                      <${Button} variant="ghost" onClick=${() => removeMember(m)}>Remove</${Button}>
                    </td>
                  </tr>`)}
              </tbody>
            </table>`}
      </${Card}>

      <${AddMemberModal} open=${showAdd} onClose=${() => setShowAdd(false)} onSubmit=${addMember}/>
      <${EditMemberModal} member=${editing} onClose=${() => setEditing(null)} onSubmit=${saveEdit}/>`;
  }

  function AddMemberModal({ open, onClose, onSubmit }) {
    const [user, setUser] = useState("");
    const [role, setRole] = useState("annotator");
    const [cap, setCap] = useState("");
    const [search, setSearch] = useState("");
    const [users, setUsers] = useState([]);
    const [loadingUsers, setLoadingUsers] = useState(false);

    useEffect(() => {
      if (open) { setUser(""); setRole("annotator"); setCap(""); setSearch(""); }
    }, [open]);

    // Fetch user list when modal opens
    useEffect(() => {
      if (!open) return;
      setLoadingUsers(true);
      api.get(`${LS_API_BASE}/users/`)
        .then((data) => setUsers(Array.isArray(data) ? data : (data.results || [])))
        .catch(() => setUsers([]))
        .finally(() => setLoadingUsers(false));
    }, [open]);

    const filtered = useMemo(() => {
      if (!search) return users;
      const q = search.toLowerCase();
      return users.filter((u) =>
        (u.username || "").toLowerCase().includes(q) ||
        (u.email || "").toLowerCase().includes(q) ||
        String(u.id).includes(q)
      );
    }, [users, search]);

    const selectedUser = users.find((u) => String(u.id) === String(user));

    const submit = () => onSubmit({
      user: Number(user),
      role,
      max_annotations: cap === "" ? null : Number(cap),
    });

    return html`
      <${Modal} open=${open} onClose=${onClose} title="Add project member"
        footer=${html`
          <${Button} variant="ghost" onClick=${onClose}>Cancel</${Button}>
          <${Button} onClick=${submit} disabled=${!user}>Add</${Button}>`}>
        <${Field} label="Search users">
          <${TextInput} value=${search} onChange=${setSearch} placeholder="name, email or ID…"/>
        </${Field}>
        ${loadingUsers
          ? html`<${Spinner}/>`
          : html`
            <div class="border border-slate-200 rounded-md mb-3 max-h-40 overflow-y-auto scroll-thin">
              ${filtered.length === 0
                ? html`<div class="px-3 py-2 text-sm text-slate-400 italic">No users found.</div>`
                : filtered.map((u) => html`
                    <div key=${u.id}
                         class="px-3 py-2 text-sm cursor-pointer flex items-center justify-between
                                hover:bg-slate-50 ${String(u.id) === String(user) ? "bg-blue-50 text-blue-700 font-medium" : ""}"
                         onClick=${() => setUser(String(u.id))}>
                      <span>${u.username || u.email || `user#${u.id}`}</span>
                      <span class="text-xs text-slate-400">${u.email || ""} #${u.id}</span>
                    </div>`)}
            </div>`}
        ${selectedUser
          ? html`<div class="mb-3 text-xs bg-blue-50 border border-blue-200 text-blue-700 px-3 py-1.5 rounded">
                   Selected: <strong>${selectedUser.username || selectedUser.email}</strong> (ID ${selectedUser.id})
                 </div>`
          : user
          ? html`<div class="mb-3 text-xs text-slate-500">User ID: ${user}</div>`
          : null}
        <${Field} label="Role">
          <${Select} value=${role} onChange=${setRole} options=${[
            { value: "annotator", label: "Annotator" },
            { value: "reviewer",  label: "Reviewer" },
            { value: "manager",   label: "Manager" },
          ]}/>
        </${Field}>
        <${Field} label="Annotation cap (optional)" hint="Hard limit on annotations this user may submit. Leave blank for unlimited.">
          <${TextInput} value=${cap} onChange=${setCap} type="number" placeholder="—"/>
        </${Field}>
      </${Modal}>`;
  }

  function EditMemberModal({ member, onClose, onSubmit }) {
    const [role, setRole] = useState("");
    const [cap, setCap] = useState("");
    useEffect(() => {
      if (member) {
        setRole(member.role);
        setCap(member.max_annotations == null ? "" : String(member.max_annotations));
      }
    }, [member]);

    if (!member) return null;
    const submit = () => onSubmit({ role, max_annotations: cap });

    return html`
      <${Modal} open=${!!member} onClose=${onClose}
        title=${`Edit ${member.user_username || `user#${member.user}`}`}
        footer=${html`
          <${Button} variant="ghost" onClick=${onClose}>Cancel</${Button}>
          <${Button} onClick=${submit}>Save</${Button}>`}>
        <${Field} label="Role">
          <${Select} value=${role} onChange=${setRole} options=${[
            { value: "annotator", label: "Annotator" },
            { value: "reviewer",  label: "Reviewer" },
            { value: "manager",   label: "Manager" },
          ]}/>
        </${Field}>
        <${Field} label="Annotation cap" hint="Leave blank for unlimited.">
          <${TextInput} value=${cap} onChange=${setCap} type="number"/>
        </${Field}>
      </${Modal}>`;
  }

  // ===========================================================================
  // WORKFLOW PANEL
  // ===========================================================================

  function WorkflowPanel({ showToast }) {
    const [state, reload] = useFetch(proj.workflow());
    const [form, setForm] = useState({});
    const [saving, setSaving] = useState(false);

    useEffect(() => {
      if (state.data) {
        setForm({
          annotators_per_task: state.data.annotators_per_task,
          require_explicit_assignment: state.data.require_explicit_assignment,
          require_review: state.data.require_review,
          block_self_review: state.data.block_self_review,
          auto_pause_at_annotations: state.data.auto_pause_at_annotations || "",
        });
      }
    }, [state.data]);

    const save = async () => {
      setSaving(true);
      try {
        const payload = { ...form };
        payload.annotators_per_task = Number(payload.annotators_per_task);
        payload.auto_pause_at_annotations =
          payload.auto_pause_at_annotations === "" ? null : Number(payload.auto_pause_at_annotations);
        await api.patch(proj.workflow(), payload);
        showToast("Workflow saved", "success");
        reload();
      } catch (e) { showToast(e.message, "error"); }
      finally { setSaving(false); }
    };

    if (state.loading) return html`<${Card}><${Spinner}/></${Card}>`;
    if (state.error) return html`<${Card}><${ErrorBlock} error=${state.error}/></${Card}>`;

    return html`
      <${Card} title="Workflow settings">
        <div class="max-w-md space-y-2">
          <${Field} label="Annotators per task"
            hint="Each task is considered complete when this many distinct annotators have submitted on it.">
            <${TextInput} value=${form.annotators_per_task} type="number"
              onChange=${(v) => setForm((f) => ({ ...f, annotators_per_task: v }))}/>
          </${Field}>
          <${Field} label="Require explicit assignment"
            hint="If on, annotators only see tasks where they have an Assignment row.">
            <${Select} value=${String(form.require_explicit_assignment)}
              onChange=${(v) => setForm((f) => ({ ...f, require_explicit_assignment: v === "true" }))}
              options=${[{ value: "false", label: "Off" }, { value: "true", label: "On" }]}/>
          </${Field}>
          <${Field} label="Require review"
            hint="When on, annotations enter a reviewer queue before being considered final.">
            <${Select} value=${String(form.require_review)}
              onChange=${(v) => setForm((f) => ({ ...f, require_review: v === "true" }))}
              options=${[{ value: "false", label: "Off" }, { value: "true", label: "On" }]}/>
          </${Field}>
          <${Field} label="Block self-review"
            hint="Reviewers cannot review their own annotations.">
            <${Select} value=${String(form.block_self_review)}
              onChange=${(v) => setForm((f) => ({ ...f, block_self_review: v === "true" }))}
              options=${[{ value: "true", label: "On (recommended)" }, { value: "false", label: "Off" }]}/>
          </${Field}>
          <${Field} label="Auto-pause at"
            hint="Pause an annotator after they submit this many annotations on this project. Useful for QA gating new annotators. Blank = disabled.">
            <${TextInput} value=${form.auto_pause_at_annotations} type="number"
              onChange=${(v) => setForm((f) => ({ ...f, auto_pause_at_annotations: v }))}/>
          </${Field}>
          <div class="pt-2">
            <${Button} onClick=${save} disabled=${saving}>${saving ? "Saving…" : "Save"}</${Button}>
          </div>
        </div>
      </${Card}>`;
  }

  // ===========================================================================
  // ASSIGNMENTS PANEL
  // ===========================================================================

  function AssignmentsPanel({ showToast }) {
    const [state, reload] = useFetch(proj.assignments());
    const [showBulk, setShowBulk] = useState(false);

    const submitBulk = async (form) => {
      try {
        const r = await api.post(proj.bulkAssign(), {
          task_ids: form.task_ids.split(/[\s,]+/).filter(Boolean).map(Number),
          user_ids: form.user_ids.split(/[\s,]+/).filter(Boolean).map(Number),
          role: form.role,
        });
        showToast(`Created ${r.created_or_existed} assignments (${r.valid_tasks} valid tasks)`, "success");
        setShowBulk(false);
        reload();
      } catch (e) { showToast(e.message, "error"); }
    };

    return html`
      <${Card} title="Assignments"
        action=${html`<${Button} onClick=${() => setShowBulk(true)}>Bulk assign</${Button}>`}>
        ${state.loading ? html`<${Spinner}/>` : state.error
          ? html`<${ErrorBlock} error=${state.error}/>`
          : (state.data || []).length === 0
          ? html`<${Empty}>No assignments yet.</${Empty}>`
          : html`
            <div class="overflow-x-auto scroll-thin">
              <table class="w-full text-sm">
                <thead>
                  <tr class="text-left text-xs uppercase tracking-wide text-slate-500 border-b">
                    <th class="py-2 pr-3">Task</th>
                    <th class="py-2 pr-3">User</th>
                    <th class="py-2 pr-3">Role</th>
                    <th class="py-2 pr-3">Assigned</th>
                    <th class="py-2 pr-3">Completed</th>
                  </tr>
                </thead>
                <tbody>
                  ${(state.data || []).map((a) => html`
                    <tr class="border-b last:border-0" key=${a.id}>
                      <td class="py-2 pr-3 font-mono text-xs">#${a.task}</td>
                      <td class="py-2 pr-3">user#${a.user}</td>
                      <td class="py-2 pr-3"><${Badge} color="slate">${a.role}</${Badge}></td>
                      <td class="py-2 pr-3 text-slate-500 text-xs">${fmtDate(a.assigned_at)}</td>
                      <td class="py-2 pr-3 text-xs">${a.completed_at
                        ? html`<${Badge} color="green">done</${Badge}> <span class="text-slate-500 ml-1">${fmtDate(a.completed_at)}</span>`
                        : html`<${Badge} color="slate">open</${Badge}>`}</td>
                    </tr>`)}
                </tbody>
              </table>
            </div>`}
      </${Card}>
      <${BulkAssignModal} open=${showBulk} onClose=${() => setShowBulk(false)} onSubmit=${submitBulk}/>`;
  }

  function BulkAssignModal({ open, onClose, onSubmit }) {
    const [taskIds, setTaskIds] = useState("");
    const [userIds, setUserIds] = useState("");
    const [role, setRole] = useState("annotator");
    useEffect(() => { if (open) { setTaskIds(""); setUserIds(""); setRole("annotator"); } }, [open]);

    return html`
      <${Modal} open=${open} onClose=${onClose} title="Bulk assign tasks to users"
        footer=${html`
          <${Button} variant="ghost" onClick=${onClose}>Cancel</${Button}>
          <${Button} disabled=${!taskIds || !userIds}
            onClick=${() => onSubmit({ task_ids: taskIds, user_ids: userIds, role })}>
            Assign
          </${Button}>`}>
        <${Field} label="Task IDs" hint="Comma- or space-separated. Invalid IDs are silently skipped.">
          <${TextInput} value=${taskIds} onChange=${setTaskIds} placeholder="100, 101, 102"/>
        </${Field}>
        <${Field} label="User IDs" hint="Each user gets all the listed tasks. Idempotent — re-submit is safe.">
          <${TextInput} value=${userIds} onChange=${setUserIds} placeholder="5, 6"/>
        </${Field}>
        <${Field} label="Role">
          <${Select} value=${role} onChange=${setRole} options=${[
            { value: "annotator", label: "Annotator" },
            { value: "reviewer",  label: "Reviewer" },
          ]}/>
        </${Field}>
      </${Modal}>`;
  }

  // ===========================================================================
  // AGREEMENT PANEL
  // ===========================================================================

  function AgreementPanel() {
    const [iou, setIou] = useState("0.5");
    const [state, setState] = useState({ data: null, loading: false, error: null });

    const compute = useCallback(async () => {
      setState({ data: null, loading: true, error: null });
      try {
        const data = await api.get(proj.agreement(iou));
        setState({ data, loading: false, error: null });
      } catch (e) {
        setState({ data: null, loading: false, error: e });
      }
    }, [iou]);

    useEffect(() => { compute(); }, []);

    const interpret = (k) => {
      if (k == null || isNaN(k)) return null;
      if (k < 0)    return { label: "worse than chance", color: "red" };
      if (k < 0.21) return { label: "slight",            color: "red" };
      if (k < 0.41) return { label: "fair",              color: "amber" };
      if (k < 0.61) return { label: "moderate",          color: "amber" };
      if (k < 0.81) return { label: "substantial",       color: "green" };
      return                   { label: "almost perfect",color: "green" };
    };

    return html`
      <${Card} title="Inter-rater agreement"
        action=${html`
          <div class="flex items-center gap-2">
            <label class="text-xs text-slate-500">IoU threshold</label>
            <input type="number" step="0.05" min="0" max="1" value=${iou}
              onChange=${(e) => setIou(e.target.value)}
              class="border border-slate-300 rounded px-2 py-1 text-sm w-20"/>
            <${Button} onClick=${compute} disabled=${state.loading}>
              ${state.loading ? "Computing…" : "Recompute"}
            </${Button}>
          </div>`}>
        ${state.loading ? html`<${Spinner}/>` : state.error
          ? html`<${ErrorBlock} error=${state.error}/>`
          : !state.data
          ? html`<${Empty}>Click "Recompute" to start.</${Empty}>`
          : html`
            <div class="space-y-4">
              <div class="text-sm">
                <span class="text-slate-500">Metric:</span>
                <${Badge} color="blue">
                  ${state.data.kind === "cohen"  ? "Cohen's κ (2 raters)"
                    : state.data.kind === "fleiss" ? "Fleiss' κ (N raters)"
                    : state.data.kind === "iou"    ? "Span IoU (TimeSeriesLabels)"
                    : "—"}
                </${Badge}>
                <span class="ml-3 text-slate-500">Tasks evaluated:</span>
                <span class="font-medium">${state.data.n_tasks_evaluated}</span>
              </div>

              ${state.data.kind === "none"
                ? html`<div class="bg-amber-50 text-amber-800 border border-amber-200 rounded p-3 text-sm">
                         ${state.data.result.reason}
                       </div>`
                : null}

              ${(state.data.kind === "cohen" || state.data.kind === "fleiss") && state.data.result.kappa != null
                ? (() => {
                    const k = state.data.result.kappa;
                    const interp = interpret(k);
                    return html`
                      <div class="grid grid-cols-2 md:grid-cols-4 gap-3">
                        <div class="bg-slate-50 border rounded p-3">
                          <div class="text-xs text-slate-500">Kappa</div>
                          <div class="text-2xl font-semibold">${k.toFixed(3)}</div>
                          ${interp ? html`<div class="mt-1"><${Badge} color=${interp.color}>${interp.label}</${Badge}></div>` : null}
                        </div>
                        <div class="bg-slate-50 border rounded p-3">
                          <div class="text-xs text-slate-500">Items</div>
                          <div class="text-xl font-semibold">${state.data.result.n_items}</div>
                        </div>
                        <div class="bg-slate-50 border rounded p-3">
                          <div class="text-xs text-slate-500">Categories</div>
                          <div class="text-xl font-semibold">${state.data.result.n_categories}</div>
                        </div>
                        ${state.data.kind === "fleiss"
                          ? html`<div class="bg-slate-50 border rounded p-3">
                                   <div class="text-xs text-slate-500">Raters per item</div>
                                   <div class="text-xl font-semibold">${state.data.result.n_raters_per_item}</div>
                                 </div>`
                          : null}
                      </div>`;
                  })()
                : null}

              ${state.data.kind === "iou"
                ? html`
                  <div class="grid grid-cols-2 md:grid-cols-3 gap-3">
                    <div class="bg-slate-50 border rounded p-3">
                      <div class="text-xs text-slate-500">Mean IoU (matched pairs)</div>
                      <div class="text-2xl font-semibold">${(state.data.result.mean_iou_across_tasks || 0).toFixed(3)}</div>
                    </div>
                    <div class="bg-slate-50 border rounded p-3">
                      <div class="text-xs text-slate-500">Match rate</div>
                      <div class="text-2xl font-semibold">${((state.data.result.mean_match_rate || 0) * 100).toFixed(1)}%</div>
                    </div>
                    <div class="bg-slate-50 border rounded p-3">
                      <div class="text-xs text-slate-500">IoU threshold</div>
                      <div class="text-xl font-semibold">${state.data.result.iou_threshold}</div>
                    </div>
                  </div>
                  <div class="text-xs text-slate-500">
                    Mean IoU is the average of matched span pairs only — it tells you how
                    closely annotators line up <em>when they agree something is there</em>.
                    Match rate tells you how often they agree something is there at all.
                    See docs/AGREEMENT_METRICS.md for interpretation guidance.
                  </div>`
                : null}
            </div>`}
      </${Card}>`;
  }

  // ===========================================================================
  // COMMENTS PANEL
  // ===========================================================================

  function CommentsPanel({ showToast }) {
    const [filter, setFilter] = useState({ parent_kind: "", parent_id: "" });
    const queryString = useMemo(() => {
      const p = new URLSearchParams();
      if (filter.parent_kind) p.set("parent_kind", filter.parent_kind);
      if (filter.parent_id)   p.set("parent_id", filter.parent_id);
      return p.toString();
    }, [filter]);
    const [state, reload] = useFetch(proj.comments(queryString), [queryString]);

    const [body, setBody] = useState("");
    const [parentKind, setParentKind] = useState("task");
    const [parentId, setParentId] = useState("");
    const [posting, setPosting] = useState(false);

    const post = async () => {
      setPosting(true);
      try {
        await api.post(proj.comments(), {
          parent_kind: parentKind,
          parent_id: Number(parentId),
          body,
        });
        showToast("Comment posted", "success");
        setBody("");
        reload();
      } catch (e) { showToast(e.message, "error"); }
      finally { setPosting(false); }
    };

    const resolve = async (c) => {
      try {
        await api.post(proj.markResolved(c.id), {});
        reload();
      } catch (e) { showToast(e.message, "error"); }
    };

    return html`
      <div class="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div class="lg:col-span-2">
          <${Card} title="Comments"
            action=${html`
              <div class="flex gap-2 items-center">
                <${Select} value=${filter.parent_kind} onChange=${(v) => setFilter((f) => ({ ...f, parent_kind: v }))}
                  options=${[
                    { value: "", label: "All kinds" },
                    { value: "task", label: "Task" },
                    { value: "annotation", label: "Annotation" },
                  ]}/>
                <${TextInput} value=${filter.parent_id} type="number" placeholder="Parent ID"
                  onChange=${(v) => setFilter((f) => ({ ...f, parent_id: v }))}/>
              </div>`}>
            ${state.loading ? html`<${Spinner}/>` : state.error
              ? html`<${ErrorBlock} error=${state.error}/>`
              : (state.data || []).length === 0
              ? html`<${Empty}>No comments matching filter.</${Empty}>`
              : html`
                <div class="space-y-3 max-h-[600px] overflow-auto scroll-thin pr-1">
                  ${(state.data || []).map((c) => html`
                    <div class="border rounded-md p-3 ${c.resolved_at ? "bg-slate-50 opacity-75" : "bg-white"}" key=${c.id}>
                      <div class="flex items-center justify-between mb-1">
                        <div class="flex items-center gap-2">
                          <span class="text-sm font-medium">${c.author_username || `user#${c.author}`}</span>
                          <${Badge} color="slate">${c.parent_kind} #${c.parent_id}</${Badge}>
                          ${c.resolved_at ? html`<${Badge} color="green">resolved</${Badge}>` : null}
                        </div>
                        <div class="flex items-center gap-2">
                          <span class="text-xs text-slate-400">${fmtDate(c.created_at)}</span>
                          ${!c.resolved_at
                            ? html`<${Button} variant="ghost" onClick=${() => resolve(c)}>Resolve</${Button}>`
                            : null}
                        </div>
                      </div>
                      <div class="text-sm whitespace-pre-wrap">${c.body}</div>
                    </div>`)}
                </div>`}
          </${Card}>
        </div>

        <${Card} title="New comment">
          <${Field} label="Parent kind">
            <${Select} value=${parentKind} onChange=${setParentKind} options=${[
              { value: "task", label: "Task" },
              { value: "annotation", label: "Annotation" },
            ]}/>
          </${Field}>
          <${Field} label="Parent ID">
            <${TextInput} value=${parentId} onChange=${setParentId} type="number"/>
          </${Field}>
          <${Field} label="Body">
            <textarea value=${body} onChange=${(e) => setBody(e.target.value)} rows="5"
              class="w-full border border-slate-300 rounded-md px-2.5 py-1.5 text-sm
                     focus:outline-none focus:ring-2 focus:ring-blue-500"/>
          </${Field}>
          <${Button} onClick=${post} disabled=${!body || !parentId || posting}>
            ${posting ? "Posting…" : "Post comment"}
          </${Button}>
        </${Card}>
      </div>`;
  }

  // ===========================================================================
  // AUDIT LOG PANEL
  // ===========================================================================

  function AuditPanel() {
    const [filter, setFilter] = useState({ action: "", actor: "", since: "" });
    const [offset, setOffset] = useState(0);
    const limit = 50;
    const [expanded, setExpanded] = useState(null);

    const queryString = useMemo(() => {
      const p = new URLSearchParams();
      if (filter.action) p.set("action", filter.action);
      if (filter.actor)  p.set("actor", filter.actor);
      if (filter.since)  p.set("since", new Date(filter.since).toISOString());
      p.set("limit", String(limit));
      p.set("offset", String(offset));
      return p.toString();
    }, [filter, offset]);

    const [state] = useFetch(proj.audit(queryString), [queryString]);

    const ACTIONS = [
      "", "project.created", "project.updated", "project.deleted",
      "member.added", "member.removed", "member.paused", "member.unpaused",
      "workflow.updated", "assignment.created",
      "annotation.created", "annotation.updated", "annotation.deleted",
      "review.submitted", "auth.login", "auth.logout",
    ];

    return html`
      <${Card} title="Audit log"
        action=${html`<span class="text-xs text-slate-500">${state.data ? `${state.data.total.toLocaleString()} events` : ""}</span>`}>
        <div class="grid grid-cols-1 md:grid-cols-4 gap-2 mb-3">
          <${Select} value=${filter.action} onChange=${(v) => { setFilter((f) => ({ ...f, action: v })); setOffset(0); }}
            options=${ACTIONS.map((a) => ({ value: a, label: a || "All actions" }))}/>
          <${TextInput} value=${filter.actor} type="number" placeholder="Actor user ID"
            onChange=${(v) => { setFilter((f) => ({ ...f, actor: v })); setOffset(0); }}/>
          <${TextInput} value=${filter.since} type="datetime-local" placeholder="Since"
            onChange=${(v) => { setFilter((f) => ({ ...f, since: v })); setOffset(0); }}/>
          <${Button} variant="outline" onClick=${() => { setFilter({ action: "", actor: "", since: "" }); setOffset(0); }}>
            Clear
          </${Button}>
        </div>

        ${state.loading ? html`<${Spinner}/>` : state.error
          ? html`<${ErrorBlock} error=${state.error}/>`
          : !state.data || state.data.results.length === 0
          ? html`<${Empty}>No matching events.</${Empty}>`
          : html`
            <div class="overflow-x-auto scroll-thin">
              <table class="w-full text-sm">
                <thead>
                  <tr class="text-left text-xs uppercase tracking-wide text-slate-500 border-b">
                    <th class="py-2 pr-3">Time</th>
                    <th class="py-2 pr-3">Actor</th>
                    <th class="py-2 pr-3">Action</th>
                    <th class="py-2 pr-3">Target</th>
                    <th class="py-2 pr-3">IP</th>
                    <th class="py-2 pr-3"></th>
                  </tr>
                </thead>
                <tbody>
                  ${state.data.results.map((e) => html`
                    <${React.Fragment} key=${e.id}>
                      <tr class="border-b last:border-0">
                        <td class="py-2 pr-3 text-xs text-slate-500 whitespace-nowrap">${fmtDate(e.timestamp)}</td>
                        <td class="py-2 pr-3">${e.actor_username || (e.actor != null ? `user#${e.actor}` : "system")}</td>
                        <td class="py-2 pr-3"><code class="text-xs">${e.action}</code></td>
                        <td class="py-2 pr-3 text-xs">${e.target_kind ? `${e.target_kind} #${e.target_id || "?"}` : "—"}</td>
                        <td class="py-2 pr-3 font-mono text-xs text-slate-500">${e.ip_address || "—"}</td>
                        <td class="py-2 pr-3 text-right">
                          <${Button} variant="ghost"
                            onClick=${() => setExpanded(expanded === e.id ? null : e.id)}>
                            ${expanded === e.id ? "Hide" : "Payload"}
                          </${Button}>
                        </td>
                      </tr>
                      ${expanded === e.id
                        ? html`<tr key=${`${e.id}-x`}><td colspan="6" class="pb-3 px-3">
                                  <pre class="json-pre">${JSON.stringify(e.payload, null, 2)}</pre>
                                </td></tr>`
                        : null}
                    </${React.Fragment}>`)}
                </tbody>
              </table>
            </div>

            <div class="flex items-center justify-between mt-3 pt-3 border-t">
              <div class="text-xs text-slate-500">
                Showing ${offset + 1}–${Math.min(offset + state.data.results.length, state.data.total)}
                of ${state.data.total.toLocaleString()}
              </div>
              <div class="flex gap-2">
                <${Button} variant="outline" disabled=${offset === 0}
                  onClick=${() => setOffset(Math.max(0, offset - limit))}>
                  Previous
                </${Button}>
                <${Button} variant="outline" disabled=${offset + limit >= state.data.total}
                  onClick=${() => setOffset(offset + limit)}>
                  Next
                </${Button}>
              </div>
            </div>`}
      </${Card}>`;
  }

  // ===========================================================================
  // ANNOTATION HISTORY PANEL
  // ===========================================================================

  function HistoryPanel() {
    const [annotationId, setAnnotationId] = useState("");
    const [state, setState] = useState({ data: null, loading: false, error: null });

    const fetch_ = async () => {
      if (!annotationId) return;
      setState({ data: null, loading: true, error: null });
      try {
        const data = await api.get(`${API_BASE}/annotations/${Number(annotationId)}/history/`);
        setState({ data, loading: false, error: null });
      } catch (e) { setState({ data: null, loading: false, error: e }); }
    };

    return html`
      <${Card} title="Annotation history">
        <div class="flex gap-2 items-end mb-4">
          <div class="flex-1 max-w-xs">
            <${Field} label="Annotation ID">
              <${TextInput} value=${annotationId} onChange=${setAnnotationId} type="number" placeholder="e.g. 553"/>
            </${Field}>
          </div>
          <${Button} onClick=${fetch_} disabled=${!annotationId || state.loading}>
            ${state.loading ? "Loading…" : "Lookup"}
          </${Button}>
        </div>

        ${state.error
          ? html`<${ErrorBlock} error=${state.error}/>`
          : state.data == null
          ? html`<${Empty}>Enter an annotation ID and click Lookup.</${Empty}>`
          : state.data.length === 0
          ? html`<${Empty}>No history rows for this annotation.</${Empty}>`
          : html`
            <ol class="relative border-l-2 border-slate-200 ml-3 space-y-4">
              ${state.data.map((h) => html`
                <li class="ml-4" key=${h.id}>
                  <div class="absolute -left-[7px] w-3 h-3 rounded-full
                              ${h.change_kind === "create" ? "bg-emerald-500"
                                : h.change_kind === "update" ? "bg-blue-500" : "bg-purple-500"}"></div>
                  <div class="flex items-center gap-2 text-sm">
                    <${Badge} color=${h.change_kind === "create" ? "green" : h.change_kind === "update" ? "blue" : "purple"}>
                      ${h.change_kind}
                    </${Badge}>
                    <span class="text-slate-500 text-xs">${fmtDate(h.captured_at)}</span>
                    <span class="text-xs">${h.captured_by_username ? `by ${h.captured_by_username}` : ""}</span>
                  </div>
                  ${(h.previous_result || []).length > 0
                    ? html`<details class="mt-1.5">
                             <summary class="text-xs text-slate-600 cursor-pointer">previous_result (${h.previous_result.length} item${h.previous_result.length === 1 ? "" : "s"})</summary>
                             <pre class="json-pre mt-1.5">${JSON.stringify(h.previous_result, null, 2)}</pre>
                           </details>`
                    : html`<div class="text-xs text-slate-400 mt-1">empty previous_result</div>`}
                </li>`)}
            </ol>`}
      </${Card}>`;
  }

  // ===========================================================================
  // WORKSPACES PANEL
  // ===========================================================================

  function WorkspacesPanel({ showToast }) {
    const [state, reload] = useFetch(`${API_BASE}/workspaces/`);
    const [showCreate, setShowCreate] = useState(false);
    const [selected, setSelected] = useState(null);

    const create = async ({ title, description }) => {
      try {
        await api.post(`${API_BASE}/workspaces/`, { title, description });
        showToast("Workspace created", "success");
        setShowCreate(false);
        reload();
      } catch (e) { showToast(e.message, "error"); }
    };

    return html`
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <${Card} title="Workspaces"
          action=${html`<${Button} onClick=${() => setShowCreate(true)}>+ New</${Button}>`}>
          ${state.loading ? html`<${Spinner}/>` : state.error
            ? html`<${ErrorBlock} error=${state.error}/>`
            : (state.data || []).length === 0
            ? html`<${Empty}>No workspaces yet.</${Empty}>`
            : html`
              <ul class="divide-y">
                ${(state.data || []).map((w) => html`
                  <li class="py-2.5 cursor-pointer hover:bg-slate-50 px-2 -mx-2 rounded ${selected && selected.id === w.id ? "bg-blue-50" : ""}"
                      key=${w.id} onClick=${() => setSelected(w)}>
                    <div class="flex items-center justify-between">
                      <div>
                        <div class="font-medium">${w.title}</div>
                        ${w.description ? html`<div class="text-xs text-slate-500 mt-0.5">${w.description}</div>` : null}
                      </div>
                      <${Badge} color="slate">${w.project_count} project${w.project_count === 1 ? "" : "s"}</${Badge}>
                    </div>
                  </li>`)}
              </ul>`}
        </${Card}>

        ${selected
          ? html`<${WorkspaceDetail} workspace=${selected} showToast=${showToast}/>`
          : html`<${Card}>
                   <${Empty}>Select a workspace on the left to manage its members and projects.</${Empty}>
                 </${Card}>`}
      </div>

      <${CreateWorkspaceModal} open=${showCreate} onClose=${() => setShowCreate(false)} onSubmit=${create}/>`;
  }

  function CreateWorkspaceModal({ open, onClose, onSubmit }) {
    const [title, setTitle] = useState("");
    const [description, setDescription] = useState("");
    useEffect(() => { if (open) { setTitle(""); setDescription(""); } }, [open]);

    return html`
      <${Modal} open=${open} onClose=${onClose} title="Create workspace"
        footer=${html`
          <${Button} variant="ghost" onClick=${onClose}>Cancel</${Button}>
          <${Button} disabled=${!title} onClick=${() => onSubmit({ title, description })}>Create</${Button}>`}>
        <${Field} label="Title">
          <${TextInput} value=${title} onChange=${setTitle}/>
        </${Field}>
        <${Field} label="Description">
          <${TextInput} value=${description} onChange=${setDescription}/>
        </${Field}>
      </${Modal}>`;
  }

  function WorkspaceDetail({ workspace, showToast }) {
    const [members, reloadMembers] = useFetch(`${API_BASE}/workspaces/${workspace.id}/members/`, [workspace.id]);
    const [projects, reloadProjects] = useFetch(`${API_BASE}/workspaces/${workspace.id}/projects/`, [workspace.id]);

    const [memUserId, setMemUserId] = useState("");
    const [memIsAdmin, setMemIsAdmin] = useState(false);
    const [memCanCreate, setMemCanCreate] = useState(false);

    const [projId, setProjId] = useState("");

    const addMember = async () => {
      try {
        await api.post(`${API_BASE}/workspaces/${workspace.id}/members/`, {
          user: Number(memUserId),
          is_admin: memIsAdmin,
          can_create_projects: memCanCreate,
        });
        showToast("Member added", "success");
        setMemUserId("");
        reloadMembers();
      } catch (e) { showToast(e.message, "error"); }
    };

    const addProject = async () => {
      try {
        await api.post(`${API_BASE}/workspaces/${workspace.id}/projects/`, { project: Number(projId) });
        showToast("Project linked", "success");
        setProjId("");
        reloadProjects();
      } catch (e) { showToast(e.message, "error"); }
    };

    return html`
      <div class="space-y-4">
        <${Card} title=${workspace.title}>
          <p class="text-sm text-slate-600">${workspace.description || "No description."}</p>
        </${Card}>

        <${Card} title="Members">
          ${members.loading ? html`<${Spinner}/>` : html`
            <ul class="divide-y mb-3">
              ${(members.data || []).map((m) => html`
                <li class="py-2 flex items-center justify-between" key=${m.id}>
                  <div>
                    <span class="text-sm font-medium">${m.user_email || `user#${m.user}`}</span>
                    ${m.is_admin ? html`<${Badge} color="purple">admin</${Badge}>` : null}
                    ${m.can_create_projects ? html`<${Badge} color="blue">can create projects</${Badge}>` : null}
                  </div>
                  <span class="text-xs text-slate-400">${fmtDate(m.created_at)}</span>
                </li>`)}
              ${(members.data || []).length === 0
                ? html`<li class="py-2 text-sm text-slate-500 italic">No members yet.</li>`
                : null}
            </ul>
            <div class="flex gap-2 items-end">
              <div class="flex-1">
                <${Field} label="User ID"><${TextInput} value=${memUserId} type="number" onChange=${setMemUserId}/></${Field}>
              </div>
              <label class="flex items-center gap-1.5 text-xs">
                <input type="checkbox" checked=${memIsAdmin} onChange=${(e) => setMemIsAdmin(e.target.checked)}/> admin
              </label>
              <label class="flex items-center gap-1.5 text-xs">
                <input type="checkbox" checked=${memCanCreate} onChange=${(e) => setMemCanCreate(e.target.checked)}/> can create
              </label>
              <${Button} disabled=${!memUserId} onClick=${addMember}>Add</${Button}>
            </div>`}
        </${Card}>

        <${Card} title="Projects in this workspace">
          ${projects.loading ? html`<${Spinner}/>` : html`
            <ul class="divide-y mb-3">
              ${(projects.data || []).map((p) => html`
                <li class="py-2 text-sm" key=${p.id}>Project #${p.project} <span class="text-xs text-slate-400 ml-2">added ${fmtDate(p.added_at)}</span></li>`)}
              ${(projects.data || []).length === 0
                ? html`<li class="py-2 text-sm text-slate-500 italic">No projects linked yet.</li>`
                : null}
            </ul>
            <div class="flex gap-2 items-end">
              <div class="flex-1 max-w-xs">
                <${Field} label="Project ID"><${TextInput} value=${projId} type="number" onChange=${setProjId}/></${Field}>
              </div>
              <${Button} disabled=${!projId} onClick=${addProject}>Link</${Button}>
            </div>
            <p class="text-xs text-slate-500 mt-2">Linking a project moves it from any other workspace it was in.</p>`}
        </${Card}>
      </div>`;
  }

  // ===========================================================================
  // REVIEW QUEUE PANEL
  // ===========================================================================

  function ReviewPanel({ showToast }) {
    const [queue, setQueue] = useState(null);   // {annotation_id, task_id, annotator_id}
    const [loading, setLoading] = useState(false);
    const [comment, setComment] = useState("");
    const [submitting, setSubmitting] = useState(false);
    const [lastDone, setLastDone] = useState(null);  // {status, annotation_id}
    const [members] = useFetch(proj.members());

    const memberMap = useMemo(() => {
      const m = {};
      (members.data || []).forEach((mb) => { m[mb.user] = mb; });
      return m;
    }, [members.data]);

    const fetchNext = async () => {
      setLoading(true);
      setQueue(null);
      setLastDone(null);
      setComment("");
      try {
        const data = await api.get(proj.nextReview());
        setQueue(data && data.annotation_id ? data : null);
      } catch (e) {
        if (e.status === 404 || e.status === 204) {
          setQueue(null);
        } else {
          showToast(e.message, "error");
        }
      } finally {
        setLoading(false);
      }
    };

    const submitReview = async (reviewStatus) => {
      if (!queue) return;
      setSubmitting(true);
      try {
        const body = { status: reviewStatus };
        if (comment.trim()) body.comment = comment.trim();
        await api.post(proj.reviewAnnotation(queue.annotation_id), body);
        showToast(`Annotation #${queue.annotation_id} ${reviewStatus}`, "success");
        setLastDone({ status: reviewStatus, annotation_id: queue.annotation_id, task_id: queue.task_id });
        setQueue(null);
        setComment("");
      } catch (e) {
        showToast(e.message, "error");
      } finally {
        setSubmitting(false);
      }
    };

    const annotatorMember = queue ? memberMap[queue.annotator_id] : null;
    const annotatorLabel = annotatorMember
      ? (annotatorMember.user_username || annotatorMember.user_email || `user#${queue.annotator_id}`)
      : queue
      ? `user#${queue.annotator_id}`
      : "";

    return html`
      <div class="space-y-4">
        <${Card} title="Review queue"
          action=${html`
            <${Button} onClick=${fetchNext} disabled=${loading || submitting}>
              ${loading ? "Loading…" : "Get next to review"}
            </${Button}>`}>

          ${!queue && !lastDone && !loading
            ? html`<${Empty}>Click "Get next to review" to pull the next annotation waiting for a decision.</${Empty}>`
            : null}

          ${loading ? html`<div class="py-6 flex justify-center"><${Spinner}/></div>` : null}

          ${lastDone && !queue && !loading
            ? html`
              <div class="flex flex-wrap items-center gap-3 bg-emerald-50 border border-emerald-200
                          rounded-md px-4 py-3 text-sm text-emerald-800">
                <span>
                  ✓ Annotation <strong>#${lastDone.annotation_id}</strong> marked
                  <${Badge} color=${lastDone.status === "accepted" ? "green" : "red"}>
                    ${lastDone.status}
                  </${Badge}>
                </span>
                <${Button} onClick=${fetchNext}>Review next</${Button}>
              </div>`
            : null}

          ${queue
            ? html`
              <div class="space-y-4">
                <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div class="bg-slate-50 border rounded-md p-3">
                    <div class="text-xs text-slate-500 mb-1">Task
                      ${queue.pending_count > 1
                        ? html`<span class="ml-1 text-amber-600 font-semibold">(${queue.pending_count} pending)</span>`
                        : null}
                    </div>
                    <div class="font-semibold text-xl">#${queue.task_id}</div>
                    <a href="${LS_BASE}/projects/${PROJECT_ID}/data?task=${queue.task_id}"
                       target="_blank" rel="noopener"
                       class="text-xs text-blue-600 hover:underline mt-1 block">
                      Open in Label Studio →
                    </a>
                  </div>
                  <div class="bg-slate-50 border rounded-md p-3">
                    <div class="text-xs text-slate-500 mb-1">Annotation</div>
                    <div class="font-semibold text-xl">#${queue.annotation_id}</div>
                  </div>
                  <div class="bg-slate-50 border rounded-md p-3">
                    <div class="text-xs text-slate-500 mb-1">Annotated by</div>
                    <div class="font-semibold text-base truncate" title=${annotatorLabel}>
                      ${annotatorLabel}
                    </div>
                    ${annotatorMember && annotatorMember.user_email
                      ? html`<div class="text-xs text-slate-500">${annotatorMember.user_email}</div>`
                      : null}
                  </div>
                </div>

                <${Field} label="Review comment (optional)"
                  hint="This note will be saved with the review record.">
                  <textarea value=${comment} rows="3"
                    onChange=${(e) => setComment(e.target.value)}
                    placeholder="Add feedback for the annotator…"
                    class="w-full border border-slate-300 rounded-md px-2.5 py-1.5 text-sm
                           focus:outline-none focus:ring-2 focus:ring-blue-500"/>
                </${Field}>

                <div class="flex gap-2">
                  <${Button} variant="primary" disabled=${submitting}
                    onClick=${() => submitReview("accepted")}>
                    ✓ Accept
                  </${Button}>
                  <${Button} variant="danger" disabled=${submitting}
                    onClick=${() => submitReview("rejected")}>
                    ✗ Reject
                  </${Button}>
                  <${Button} variant="ghost" disabled=${submitting}
                    onClick=${() => { setQueue(null); setComment(""); }}>
                    Skip (put back later)
                  </${Button}>
                </div>
              </div>`
            : null}
        </${Card}>

        <${Card} title="Recent review decisions">
          <${AuditReviewList}/>
        </${Card}>
      </div>`;
  }

  function AuditReviewList() {
    const [state] = useFetch(proj.audit("action=review.submitted&limit=20"));
    if (state.loading) return html`<${Spinner}/>`;
    if (state.error)   return html`<${ErrorBlock} error=${state.error}/>`;
    const rows = (state.data && state.data.results) || [];
    if (rows.length === 0) return html`<${Empty}>No reviews submitted yet for this project.</${Empty}>`;

    return html`
      <table class="w-full text-sm">
        <thead>
          <tr class="text-left text-xs uppercase tracking-wide text-slate-500 border-b">
            <th class="py-2 pr-3">Time</th>
            <th class="py-2 pr-3">Reviewer</th>
            <th class="py-2 pr-3">Annotation</th>
            <th class="py-2 pr-3">Decision</th>
          </tr>
        </thead>
        <tbody>
          ${rows.map((e) => {
            const decision = e.payload && e.payload.status;
            return html`
              <tr class="border-b last:border-0" key=${e.id}>
                <td class="py-2 pr-3 text-xs text-slate-500 whitespace-nowrap">${fmtDate(e.timestamp)}</td>
                <td class="py-2 pr-3">${e.actor_username || `user#${e.actor}`}</td>
                <td class="py-2 pr-3 font-mono text-xs">${e.target_kind} #${e.target_id}</td>
                <td class="py-2 pr-3">
                  ${decision
                    ? html`<${Badge} color=${decision === "accepted" ? "green" : decision === "rejected" ? "red" : "slate"}>
                             ${decision}
                           </${Badge}>`
                    : html`<${Badge} color="slate">submitted</${Badge}>`}
                </td>
              </tr>`;
          })}
        </tbody>
      </table>`;
  }

  // ===========================================================================
  // MAIN APP
  // ===========================================================================

  function App() {
    const [tab, setTab] = useState("overview");
    const [toast, showToast] = useToast();

    const tabs = [
      { id: "overview",     label: "Overview",     panel: () => html`<${OverviewPanel}/>` },
      { id: "members",      label: "Members",      panel: () => html`<${MembersPanel} showToast=${showToast}/>` },
      { id: "workflow",     label: "Workflow",     panel: () => html`<${WorkflowPanel} showToast=${showToast}/>` },
      { id: "assignments",  label: "Assignments",  panel: () => html`<${AssignmentsPanel} showToast=${showToast}/>` },
      { id: "review",       label: "Review Queue", panel: () => html`<${ReviewPanel} showToast=${showToast}/>` },
      { id: "agreement",    label: "Agreement",    panel: () => html`<${AgreementPanel}/>` },
      { id: "comments",     label: "Comments",     panel: () => html`<${CommentsPanel} showToast=${showToast}/>` },
      { id: "history",      label: "History",      panel: () => html`<${HistoryPanel}/>` },
      { id: "audit",        label: "Audit",        panel: () => html`<${AuditPanel}/>` },
      { id: "workspaces",   label: "Workspaces",   panel: () => html`<${WorkspacesPanel} showToast=${showToast}/>` },
    ];

    return html`
      <div class="min-h-screen bg-slate-50">
        <header class="bg-white border-b border-slate-200">
          <div class="max-w-7xl mx-auto px-4 py-3 flex items-center justify-between">
            <div>
              <div class="text-xs text-slate-500 uppercase tracking-wide">Workflow</div>
              <h1 class="text-lg font-semibold text-slate-800 truncate">${PROJECT_TITLE}</h1>
            </div>
            <div class="flex items-center gap-3">
              <a href="${LS_BASE}/projects/${PROJECT_ID}/data" class="text-sm text-slate-600 hover:text-slate-900">
                ← Back to project
              </a>
              <span class="text-xs text-slate-400">${BOOT.currentUser.username || "—"}</span>
            </div>
          </div>
          <nav class="max-w-7xl mx-auto px-4 flex gap-1 -mb-px overflow-x-auto scroll-thin">
            ${tabs.map((t) => html`
              <button key=${t.id} onClick=${() => setTab(t.id)}
                class="px-3 py-2 text-sm font-medium whitespace-nowrap border-b-2 transition
                       ${tab === t.id
                         ? "border-blue-600 text-blue-700"
                         : "border-transparent text-slate-500 hover:text-slate-800 hover:border-slate-300"}">
                ${t.label}
              </button>`)}
          </nav>
        </header>

        <main class="max-w-7xl mx-auto px-4 py-6">
          ${(tabs.find((t) => t.id === tab) || tabs[0]).panel()}
        </main>

        <${Toast} toast=${toast}/>
      </div>`;
  }

  ReactDOM.createRoot(document.getElementById("root")).render(html`<${App}/>`);
})();
