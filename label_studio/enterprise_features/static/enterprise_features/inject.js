/* ============================================================================
 * Label Studio — Enterprise Features dashboard injector
 * ----------------------------------------------------------------------------
 * Adds two floating UI elements on project pages:
 *
 *  1. "⚙ Workflow Dashboard" button (bottom-right) — opens the dashboard.
 *
 *  2. "⚡ Quick Review" panel (bottom-left) — for reviewers/managers to
 *     accept or reject the next queued annotation without leaving LS.
 *     The panel polls /api/enterprise/projects/<id>/next-review/ once per
 *     page load (and when the user clicks "Next"). It does NOT poll
 *     continuously to avoid hammering the server.
 *
 * Why floating elements instead of editing LS's React tree: LS is a SPA —
 * anything mounted inside React gets overwritten on rerender. Fixed-position
 * elements outside the React root are robust to both rerenders and git pulls.
 * ========================================================================== */

(function () {
  "use strict";

  const FAB_ID    = "ls-enterprise-fab";
  const REVIEW_ID = "ls-enterprise-review";

  // -------------------------------------------------------------------------
  // Helpers
  // -------------------------------------------------------------------------

  function detectProjectId() {
    const m = window.location.pathname.match(/^\/projects\/(\d+)(?:\/|$)/);
    return m ? Number(m[1]) : null;
  }

  function getCsrf() {
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : "";
  }

  async function apiFetch(method, url, body) {
    const opts = {
      method,
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": getCsrf() },
    };
    if (body !== undefined) opts.body = JSON.stringify(body);
    const r = await fetch(url, opts);
    if (r.status === 204) return null;
    return r.json();
  }

  function removeEl(id) {
    const el = document.getElementById(id);
    if (el) el.remove();
  }

  // -------------------------------------------------------------------------
  // 1. Workflow Dashboard FAB (bottom-right)
  // -------------------------------------------------------------------------

  function ensureButton(projectId) {
    let fab = document.getElementById(FAB_ID);

    if (projectId == null) {
      if (fab) fab.remove();
      return;
    }

    const dashboardUrl = `/enterprise/dashboard/${projectId}/`;

    if (fab) {
      if (fab.getAttribute("href") !== dashboardUrl) fab.setAttribute("href", dashboardUrl);
      return;
    }

    fab = document.createElement("a");
    fab.id = FAB_ID;
    fab.href = dashboardUrl;
    fab.target = "_blank";
    fab.rel = "noopener";
    fab.title = "Open the project workflow dashboard (members, agreement, audit log…)";
    fab.innerHTML = "⚙&nbsp; Workflow Dashboard";
    Object.assign(fab.style, {
      position: "fixed", bottom: "28px", right: "28px", zIndex: "99999",
      display: "flex", alignItems: "center", gap: "6px",
      padding: "12px 20px", background: "#2563eb", color: "#fff",
      fontSize: "14px", fontWeight: "600", fontFamily: "system-ui, sans-serif",
      textDecoration: "none", borderRadius: "10px",
      boxShadow: "0 4px 16px rgba(37,99,235,0.45)",
      letterSpacing: "0.01em",
      transition: "background 0.15s, transform 0.1s, box-shadow 0.15s",
      cursor: "pointer", userSelect: "none",
    });
    fab.addEventListener("mouseenter", () => {
      fab.style.background = "#1d4ed8";
      fab.style.boxShadow  = "0 6px 20px rgba(37,99,235,0.55)";
      fab.style.transform  = "translateY(-2px)";
    });
    fab.addEventListener("mouseleave", () => {
      fab.style.background = "#2563eb";
      fab.style.boxShadow  = "0 4px 16px rgba(37,99,235,0.45)";
      fab.style.transform  = "";
    });
    document.body.appendChild(fab);
  }

  // -------------------------------------------------------------------------
  // 2. Quick Review panel (bottom-left)
  // -------------------------------------------------------------------------

  // State shared across renders (survives React rerenders since it's JS closure).
  const reviewState = {
    projectId:    null,
    queue:        null,   // {annotation_id, task_id, annotator_id} | null | "empty"
    loading:      false,
    submitting:   false,
    comment:      "",
    collapsed:    true,   // panel starts collapsed
    lastResult:   null,   // {status, annotation_id} after a decision
  };

  function renderReviewPanel(projectId) {
    // Remove stale panel if project changed.
    const existing = document.getElementById(REVIEW_ID);
    if (reviewState.projectId !== projectId) {
      if (existing) existing.remove();
      reviewState.projectId = projectId;
      reviewState.queue     = null;
      reviewState.loading   = false;
      reviewState.collapsed = true;
      reviewState.lastResult = null;
    }

    if (projectId == null) { if (existing) existing.remove(); return; }

    // Build the panel.
    let panel = document.getElementById(REVIEW_ID);
    if (!panel) {
      panel = document.createElement("div");
      panel.id = REVIEW_ID;
      Object.assign(panel.style, {
        position: "fixed", bottom: "28px", left: "28px", zIndex: "99998",
        fontFamily: "system-ui, sans-serif", fontSize: "13px",
        maxWidth: "340px", width: "340px",
      });
      document.body.appendChild(panel);
    }

    panel.innerHTML = buildPanelHTML();
    attachPanelEvents(panel, projectId);
  }

  function buildPanelHTML() {
    const s = reviewState;
    const collapsed = s.collapsed;

    // Collapsed: just the toggle button.
    if (collapsed) {
      const hasPending = s.queue && s.queue !== "empty";
      const dot = hasPending
        ? `<span style="width:8px;height:8px;border-radius:50%;background:#f59e0b;display:inline-block;margin-right:5px;"></span>`
        : "";
      return `
        <button id="lse-review-toggle" style="
          padding:10px 16px;background:#0f766e;color:#fff;border:none;border-radius:10px;
          font-size:13px;font-weight:600;cursor:pointer;display:flex;align-items:center;gap:4px;
          box-shadow:0 4px 14px rgba(15,118,110,0.4);white-space:nowrap;
          transition:background 0.15s,transform 0.1s;">
          ${dot}⚡ Quick Review
        </button>`;
    }

    // Expanded panel.
    let body = "";

    if (s.loading) {
      body = `<div style="padding:16px;text-align:center;color:#64748b;">Loading queue…</div>`;
    } else if (s.queue === "empty") {
      body = `<div style="padding:16px;color:#64748b;">
        <div style="font-style:italic;margin-bottom:8px;">✓ No annotations waiting for your review right now.</div>
        <div style="font-size:11px;line-height:1.5;margin-bottom:12px;">
          Either the queue is empty, or remaining annotations were submitted
          by you (self-review is blocked).
        </div>
        <button id="lse-review-fetch" style="${btnStyle("#0f766e")}">
          ↻ Check again
        </button>
      </div>`;
    } else if (s.lastResult && !s.queue) {
      const col = s.lastResult.status === "accepted" ? "#059669" : "#dc2626";
      body = `
        <div style="padding:12px 16px;background:#f0fdf4;border-bottom:1px solid #d1fae5;color:#065f46;font-size:12px;">
          ✓ Annotation #${s.lastResult.annotation_id} marked
          <strong style="color:${col}">${s.lastResult.status}</strong>
        </div>
        <div style="padding:12px 16px;">
          <button id="lse-review-next" style="${btnStyle("#0f766e")}">Get next →</button>
        </div>`;
    } else if (s.queue) {
      const q = s.queue;
      body = `
        <div style="padding:12px 16px;border-bottom:1px solid #e2e8f0;">
          <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-bottom:10px;">
            <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:8px;">
              <div style="font-size:10px;color:#94a3b8;margin-bottom:2px;">TASK</div>
              <div style="font-weight:700;font-size:15px;">#${q.task_id}${q.pending_count > 1 ? `<span style="font-size:10px;font-weight:400;color:#94a3b8;margin-left:4px;">(${q.pending_count} pending)</span>` : ''}</div>
              <a href="/projects/${reviewState.projectId}/data?task=${q.task_id}" target="_blank"
                 style="font-size:10px;color:#2563eb;text-decoration:none;">Open →</a>
            </div>
            <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:8px;">
              <div style="font-size:10px;color:#94a3b8;margin-bottom:2px;">ANNOTATION</div>
              <div style="font-weight:700;font-size:15px;">#${q.annotation_id}</div>
            </div>
            <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:8px;">
              <div style="font-size:10px;color:#94a3b8;margin-bottom:2px;">BY</div>
              <div style="font-weight:600;font-size:12px;word-break:break-all;">user#${q.annotator_id}</div>
            </div>
          </div>
          <textarea id="lse-review-comment" placeholder="Comment (optional)…" rows="2" style="
            width:100%;box-sizing:border-box;border:1px solid #cbd5e1;border-radius:6px;
            padding:6px 8px;font-size:12px;font-family:inherit;resize:vertical;
            outline:none;">${escapeHtml(s.comment)}</textarea>
        </div>
        <div style="padding:10px 16px;display:flex;gap:8px;align-items:center;">
          <button id="lse-review-accept" ${s.submitting ? "disabled" : ""} style="${btnStyle("#059669")}">
            ✓ Accept
          </button>
          <button id="lse-review-reject" ${s.submitting ? "disabled" : ""} style="${btnStyle("#dc2626")}">
            ✗ Reject
          </button>
          <button id="lse-review-skip" ${s.submitting ? "disabled" : ""} style="${btnStyle("#64748b","ghost")}">
            Skip
          </button>
        </div>`;
    } else {
      // Queue not fetched yet.
      body = `
        <div style="padding:12px 16px;">
          <button id="lse-review-fetch" style="${btnStyle("#0f766e")}">Get next to review</button>
        </div>`;
    }

    return `
      <div style="background:#fff;border:1px solid #e2e8f0;border-radius:12px;
                  box-shadow:0 4px 20px rgba(0,0,0,0.12);overflow:hidden;">
        <div style="display:flex;align-items:center;justify-content:space-between;
                    padding:10px 14px;background:#0f766e;color:#fff;">
          <span style="font-weight:700;font-size:13px;">⚡ Quick Review</span>
          <div style="display:flex;gap:8px;align-items:center;">
            <button id="lse-review-fetch-hdr" title="Refresh queue" style="
              background:transparent;border:none;color:#fff;cursor:pointer;font-size:14px;
              opacity:0.8;padding:0;">↻</button>
            <button id="lse-review-toggle" title="Collapse" style="
              background:transparent;border:none;color:#fff;cursor:pointer;font-size:16px;
              line-height:1;padding:0;">×</button>
          </div>
        </div>
        ${body}
      </div>`;
  }

  function btnStyle(bg, variant) {
    if (variant === "ghost") {
      return `background:transparent;border:1px solid #cbd5e1;color:#475569;
              padding:6px 12px;border-radius:6px;font-size:12px;font-weight:600;
              cursor:pointer;font-family:inherit;`;
    }
    return `background:${bg};color:#fff;border:none;padding:6px 12px;border-radius:6px;
            font-size:12px;font-weight:600;cursor:pointer;font-family:inherit;
            transition:opacity 0.1s;`;
  }

  function escapeHtml(s) {
    return String(s || "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
  }

  function attachPanelEvents(panel, projectId) {
    const s = reviewState;

    const on = (id, ev, fn) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener(ev, fn);
    };

    // Toggle collapse/expand.  When expanding after being empty, auto-fetch
    // so a new annotation submitted since the last check surfaces immediately.
    on("lse-review-toggle", "click", () => {
      const wasCollapsed = s.collapsed;
      s.collapsed = !s.collapsed;
      renderReviewPanel(projectId);
      if (wasCollapsed && (s.queue === "empty" || s.queue === null)) {
        // Kick off a fresh fetch so the user sees new work without clicking twice.
        document.getElementById("lse-review-fetch") &&
          document.getElementById("lse-review-fetch").click();
      }
    });

    // Fetch next (header refresh button or initial "Get next" button).
    const doFetch = async () => {
      s.loading = true;
      s.queue   = null;
      s.lastResult = null;
      renderReviewPanel(projectId);
      try {
        const data = await apiFetch("GET", `/api/enterprise/projects/${projectId}/next-review/`);
        s.queue = (data && data.annotation_id) ? data : "empty";
      } catch (e) {
        s.queue = "empty";
      }
      s.loading = false;
      renderReviewPanel(projectId);
    };
    on("lse-review-fetch",     "click", doFetch);
    on("lse-review-fetch-hdr", "click", doFetch);
    on("lse-review-next",      "click", doFetch);

    // Keep comment in sync.
    const commentEl = document.getElementById("lse-review-comment");
    if (commentEl) {
      commentEl.addEventListener("input", () => { s.comment = commentEl.value; });
    }

    // Submit review.
    const doReview = async (reviewStatus) => {
      if (!s.queue || s.queue === "empty" || s.submitting) return;
      s.submitting = true;
      renderReviewPanel(projectId);
      const annotationId = s.queue.annotation_id;
      try {
        const body = { status: reviewStatus };
        if (s.comment.trim()) body.comment = s.comment.trim();
        await apiFetch("POST", `/api/enterprise/annotations/${annotationId}/review/`, body);
        s.lastResult = { status: reviewStatus, annotation_id: annotationId };
        s.queue   = null;
        s.comment = "";
      } catch (e) {
        // Re-show the queue item so user can try again.
      }
      s.submitting = false;
      renderReviewPanel(projectId);
    };

    on("lse-review-accept", "click", () => doReview("accepted"));
    on("lse-review-reject", "click", () => doReview("rejected"));
    on("lse-review-skip",   "click", () => {
      s.queue      = null;
      s.lastResult = null;
      s.comment    = "";
      renderReviewPanel(projectId);
    });
  }

  // -------------------------------------------------------------------------
  // Main refresh — called on every URL change
  // -------------------------------------------------------------------------

  function refresh() {
    const projectId = detectProjectId();
    ensureButton(projectId);
    renderReviewPanel(projectId);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", refresh);
  } else {
    refresh();
  }

  const _push    = history.pushState;
  const _replace = history.replaceState;
  history.pushState = function () {
    const r = _push.apply(this, arguments); setTimeout(refresh, 0); return r;
  };
  history.replaceState = function () {
    const r = _replace.apply(this, arguments); setTimeout(refresh, 0); return r;
  };
  window.addEventListener("popstate", refresh);

  setInterval(refresh, 2000);
})();
