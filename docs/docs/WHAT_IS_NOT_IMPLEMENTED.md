# What this package does NOT include

A short, honest list. Everything else from Label Studio Enterprise's
feature comparison page is covered by the code in this repo.

---

## 1. SSO / SAML / OIDC

No code, but **`docs/SSO_OAUTH2_PROXY.md` has a working pattern** using
oauth2-proxy as a sidecar. That's the path I'd recommend over
django-allauth for a clinical/regulated deployment because:

- The auth surface lives outside Django (smaller blast radius if a
  Django CVE drops).
- It works with any IdP that speaks OIDC (Okta, Azure AD, Auth0,
  Keycloak, Google Workspace).
- Audit-log integration is a single signal handler away — when
  oauth2-proxy hands a request off, Django sees a normal
  authenticated session and the existing `_on_login` handler in
  `signals.py` writes the audit row.

If you specifically need SAML and don't want to use oauth2-proxy,
django-allauth + djangosaml2 is the next-best path; that's a
~2-4 day add but I haven't included it because it requires
deployment-specific IdP metadata that should never live in source.

---

## 2. Real-time notifications

No websocket / Server-Sent-Events transport. Comments, review-status
changes, and assignment alerts are all visible if you poll, but
nothing pushes. The dashboard's audit log and comments tabs do not
auto-refresh — hit the panel again or the "Recompute" button.

To add: bring in `django-channels`, define a consumer that subscribes
on `(project_id, user_id)`, and emit messages from the existing
signal handlers in `signals.py`. ~1-2 weeks of work and adds Redis as
a runtime dependency. I skipped it because polling every 30s is
adequate for an annotation tool — the latency budget on "you got a
new task assigned" is minutes, not milliseconds.

---

## What used to be on this list and is now done

For posterity (and so you can compare against earlier versions of
this README):

- ✅ Annotator pause + per-user annotation caps
- ✅ Auto-pause after N annotations
- ✅ Append-only audit log (HIPAA-friendly)
- ✅ Inter-rater agreement metrics: Cohen's kappa, Fleiss' kappa,
  span-level temporal IoU
- ✅ Workspaces + workspace memberships
- ✅ Comments on tasks and annotations, with resolve/unresolve
- ✅ Annotation history (snapshots before each edit)
- ✅ Permission gating helpers (`EnterpriseProjectAccessPermission`,
  `is_org_admin`, `ProjectMembership.objects.projects_visible_to`)
- ✅ Frontend dashboard SPA with all panels, served from Django at
  `/enterprise/dashboard/<project_id>/`, plus a floating "Workflow"
  button injected into LS project pages — see `docs/FRONTEND.md`
  for design notes
