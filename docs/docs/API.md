# Enterprise Features API Reference

All endpoints live under `/api/enterprise/` and require authentication
(use Label Studio's existing token auth — `Authorization: Token <…>`
header, same as the upstream API).

Permission rules are summarised in `enterprise_features/permissions.py`.
The short version:

- **Org admins** (`is_staff=True` or organization owners) can do anything.
- **Project managers** (members with `role=manager`) can edit
  workflow, assign tasks, manage members, and read the audit log for
  their projects.
- **Reviewers** can call `/next-review/` and post review decisions.
- **Annotators** can call `/next-task/` and submit annotations the
  normal way.
- Everyone with a `ProjectMembership` row can read the project's
  comments and progress.

---

## Members

### `GET /api/enterprise/projects/<pid>/members/`
List project members.

### `POST /api/enterprise/projects/<pid>/members/`
Add a member. Manager-only.

```bash
curl -X POST -H "Authorization: Token $T" \
     -H 'Content-Type: application/json' \
     -d '{"user": 5, "role": "annotator", "max_annotations": 200}' \
     https://ls.example.com/api/enterprise/projects/3/members/
```

### `DELETE /api/enterprise/projects/<pid>/members/<id>/`
Remove a member. Manager-only.

### `POST /api/enterprise/projects/<pid>/members/<id>/pause/`
Pause an annotator. Reason is optional but recommended — it shows up
in the audit log.

```bash
curl -X POST -H "Authorization: Token $T" \
     -H 'Content-Type: application/json' \
     -d '{"reason": "QA hold pending review of last batch"}' \
     https://ls.example.com/api/enterprise/projects/3/members/12/pause/
```

### `POST /api/enterprise/projects/<pid>/members/<id>/unpause/`
Reverse a pause. Empty body.

---

## Workflow settings

### `GET /api/enterprise/projects/<pid>/workflow/`
Returns the project's workflow row (auto-created on project creation).

### `PATCH /api/enterprise/projects/<pid>/workflow/`
Manager-only. All fields optional.

```json
{
  "annotators_per_task": 3,
  "require_explicit_assignment": true,
  "require_review": true,
  "block_self_review": true,
  "auto_pause_at_annotations": 100
}
```

`auto_pause_at_annotations`: when set, an annotator who submits this
many annotations on this project gets auto-paused. A manager has to
unpause them. Useful as a checkpoint for new annotators.

---

## Assignments

### `GET /api/enterprise/projects/<pid>/assignments/`
List assignments for the project.

### `POST /api/enterprise/projects/<pid>/assignments/`
Create one assignment.

```json
{ "task": 100, "user": 5, "role": "annotator" }
```

### `POST /api/enterprise/projects/<pid>/assignments/bulk/`
Cartesian-product assign N tasks to M users in one call. Idempotent
(uses `bulk_create` with `ignore_conflicts=True`).

```bash
curl -X POST -H "Authorization: Token $T" \
     -H 'Content-Type: application/json' \
     -d '{"task_ids":[100,101,102],"user_ids":[5,6],"role":"annotator"}' \
     https://ls.example.com/api/enterprise/projects/3/assignments/bulk/
# {"requested": 6, "valid_tasks": 3, "created_or_existed": 6}
```

---

## Queue endpoints

### `GET /api/enterprise/projects/<pid>/next-task/`
The next task this annotator should work on, or `204 No Content` if
the queue is empty. Returns `409 Conflict` with `{"detail": "...", "blocked": true}`
if the user is paused or hit their annotation cap.

```bash
curl -H "Authorization: Token $T" \
     https://ls.example.com/api/enterprise/projects/3/next-task/
# {"task_id": 142}
```

### `GET /api/enterprise/projects/<pid>/next-review/`
The next annotation pending review for a reviewer. Reviewer-only.
Skips annotations the reviewer authored if `block_self_review=True`.

```bash
curl -H "Authorization: Token $T" \
     https://ls.example.com/api/enterprise/projects/3/next-review/
# {"annotation_id": 553, "task_id": 142, "annotator_id": 7}
```

---

## Project metrics

### `GET /api/enterprise/projects/<pid>/progress/`
Counts: total tasks, fully-annotated tasks, in-progress tasks,
pending reviews, etc.

### `GET /api/enterprise/projects/<pid>/agreement/?iou_threshold=0.5`
Inter-rater agreement. The endpoint inspects the project's
annotations and picks the right metric automatically:

- `kind: "cohen"` — exactly 2 raters, categorical labels
- `kind: "fleiss"` — 3+ raters, categorical labels
- `kind: "iou"` — TimeSeriesLabels (or any span-shaped result)
- `kind: "none"` — not enough multi-annotated tasks, or annotation
  shape unrecognised

`iou_threshold` (query param, default `0.5`) only matters for the
span case — it sets the minimum IoU at which two spans are
considered a match. See `docs/AGREEMENT_METRICS.md` for the math.

```bash
curl -H "Authorization: Token $T" \
     'https://ls.example.com/api/enterprise/projects/3/agreement/?iou_threshold=0.6'
# {
#   "kind": "iou",
#   "result": {
#     "mean_iou_across_tasks": 0.82,
#     "mean_match_rate": 0.91,
#     "iou_threshold": 0.6
#   },
#   "n_tasks_evaluated": 47
# }
```

---

## Reviews

### `GET /api/enterprise/annotations/<aid>/review/`
Current review state. Returns `{"status": "no_review_yet"}` if no
review has been started.

### `POST /api/enterprise/annotations/<aid>/review/`
Reviewer-only. Idempotent — re-posting overwrites the prior decision
and writes a new audit event.

```bash
curl -X POST -H "Authorization: Token $T" \
     -H 'Content-Type: application/json' \
     -d '{"status":"rejected","comment":"Span boundary off by ~50ms"}' \
     https://ls.example.com/api/enterprise/annotations/553/review/
```

Status values: `pending`, `accepted`, `rejected`, `fix_requested`.

---

## Annotation history

### `GET /api/enterprise/annotations/<aid>/history/`
The full edit timeline of an annotation. Snapshots are captured
automatically by a signal handler:

- One row at creation (with empty `previous_result`)
- One row before each subsequent save (with the result as it was
  before the save)

```bash
curl -H "Authorization: Token $T" \
     https://ls.example.com/api/enterprise/annotations/553/history/
# [
#   {"id":1,"change_kind":"create","captured_at":"...","previous_result":[]},
#   {"id":2,"change_kind":"update","captured_at":"...","previous_result":[{...}]}
# ]
```

To reconstruct the annotation at time T: take the latest row with
`captured_at <= T`, the `previous_result` is the state at that point.

---

## Workspaces

Workspaces group projects across an organization. A project belongs
to at most one workspace.

### `GET /api/enterprise/workspaces/`
List workspaces visible to the current user (workspaces they're a
member of, or all of them if they're an org admin).

### `POST /api/enterprise/workspaces/`
Create a workspace. The creator is automatically added as a workspace
admin.

```json
{ "title": "Cardiology Study 2025", "description": "..." }
```

### `GET / PATCH / DELETE /api/enterprise/workspaces/<id>/`
Standard CRUD.

### `GET / POST /api/enterprise/workspaces/<id>/members/`
List or add workspace members. Workspace-admin-only for POST.

```json
{ "user": 5, "is_admin": false, "can_create_projects": true }
```

### `GET / POST /api/enterprise/workspaces/<id>/projects/`
List the projects in a workspace, or attach a project to it.
Attaching is a `POST` with `{"project": <pid>}` and is workspace-
admin-only. Re-posting moves a project from one workspace to another.

---

## Comments

Comments attach to either a Task or an Annotation. The model uses a
`(parent_kind, parent_id)` pair so you can comment on either kind.

### `GET /api/enterprise/projects/<pid>/comments/?parent_kind=task&parent_id=142`
List comments on a specific parent. Both query params are optional
filters; without them you get all comments in the project.

### `POST /api/enterprise/projects/<pid>/comments/`

```json
{ "parent_kind": "annotation", "parent_id": 553, "body": "Boundary check" }
```

`author` is set from the authenticated user automatically; do not
supply it.

### `PATCH /api/enterprise/projects/<pid>/comments/<id>/`
Edit a comment's body.

### `POST /api/enterprise/projects/<pid>/comments/<id>/resolve/`
Mark a comment as resolved (any project member can resolve any
comment — adapt this if you want stricter rules).

---

## Audit log

### `GET /api/enterprise/projects/<pid>/audit/`
Audit events for one project. Manager-only.

### `GET /api/enterprise/audit/`
All audit events across the deployment. Org-admin-only.

Both endpoints accept the same filter params:

| Param         | Example                  | Meaning                                  |
|---------------|--------------------------|------------------------------------------|
| `actor`       | `5`                      | User ID of the actor                     |
| `action`      | `annotation.created`     | Action string (see `AuditAction` enum)   |
| `target_kind` | `Annotation`             | Model name                               |
| `since`       | `2025-09-01T00:00:00Z`   | ISO timestamp; events at or after        |
| `limit`       | `100` (default, max 1000)| Page size                                |
| `offset`      | `0`                      | Page offset                              |

Response:

```json
{
  "total": 12842,
  "limit": 100,
  "offset": 0,
  "results": [
    {
      "id": 12842,
      "timestamp": "2025-10-22T16:14:08.123456Z",
      "actor": 7,
      "actor_username": "alice",
      "action": "annotation.created",
      "target_kind": "Annotation",
      "target_id": 553,
      "project": 3,
      "payload": {"task_id": 142},
      "ip_address": "10.0.4.31"
    },
    ...
  ]
}
```

The audit log is **append-only** at the model layer — writing or
deleting an `AuditEvent` row through the ORM raises `RuntimeError`.
This guards against routine code mistakes; it does not protect against
a determined DBA. For HIPAA-grade tamper evidence, ship the audit
table to an immutable downstream sink (S3 with object lock, an
append-only PostgreSQL replica with the role privileges locked down,
or a SIEM).

The full action enum is in `enterprise_features/models.py:AuditAction`.

---

## Status / Auth

- **401**: missing/invalid token
- **403**: token is valid but user lacks the required role
- **404**: object doesn't exist or isn't visible to the user
- **409**: queue endpoint refusing because the user is paused/capped
  (`{"detail": "...", "blocked": true}`)
- **204**: queue endpoint with no work available
