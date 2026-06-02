
# Label Studio Enterprise Fork — NSV Internal Annotation Platform

## What This Project Is
NSV Inc. (medical AI startup) needs a multi-user annotation platform for:
- Cervical cancer screening images
- Oral disease detection images  
- ECG arrhythmia time-series data

We are modifying open-source Label Studio (cloned from HumanSignal/label-studio) 
by adding a sidecar Django app called `enterprise_features` that gives us 
enterprise-grade collaboration without paying for Label Studio Enterprise.

Som Pathak (CEO) built enterprise_features. Janushi (SDE) is wiring it in 
and completing the missing integrations using Claude Code.

## What enterprise_features Adds
- ProjectMembership with roles: annotator / reviewer / manager
- Task overlap: N annotators per task before it's marked complete
- Reviewer queue: reviewer sees completed annotations to approve/reject
- Annotator isolation: annotators cannot see each other's work (prevents bias)
- Auto-pause: annotator paused after N annotations until manager reviews
- Inter-rater agreement: Cohen's κ, Fleiss' κ, temporal IoU for time-series
- Workspaces: group projects into workspaces
- Comments: on tasks and annotations
- Annotation history: full edit timeline
- Audit log: HIPAA-friendly append-only log of all actions
- Dashboard SPA: single-file React app served at /enterprise/dashboard/<id>/
- Floating button: inject.js adds a "⚙ Workflow" button to every LS project page

## Current Architecture
label_studio/
├── core/
│   ├── settings/base.py      # enterprise_features in INSTALLED_APPS ✅
│   ├── urls.py               # /api/enterprise/ mounted ✅, /enterprise/ NOT mounted ❌
│   └── templates/            # base.html is here (NOT in core/templates/)
├── projects/api.py           # OSS project endpoints — enterprise perms NOT wired ❌
├── tasks/
│   ├── api.py                # OSS task endpoints — enterprise perms NOT wired ❌
│   └── serializers.py        # BaseTaskSerializer — annotator isolation NOT done ❌
└── enterprise_features/      # Som's sidecar app
├── models.py             # 10 models (ProjectMembership, AuditEvent, etc.)
├── views.py              # REST API under /api/enterprise/
├── frontend_views.py     # dashboard HTML view — exists in Zip2, NOT copied yet ❌
├── frontend_urls.py      # /enterprise/dashboard/<id>/ — NOT copied yet ❌
├── urls.py               # API routes ✅
├── task_queue.py         # overlap-aware next-task logic ✅
├── agreement.py          # κ and IoU metrics ✅
├── signals.py            # audit log, history, auto-pause ✅
├── permissions.py        # RBAC classes — NOT wired into OSS endpoints ❌
├── serializers.py        ✅
├── admin.py              ✅
├── apps.py               ✅
├── migrations/           # 0001 + 0002 applied ✅
├── templates/enterprise_features/dashboard.html ✅
└── static/enterprise_features/
├── dashboard.js      # ~1000 line React SPA ✅
├── dashboard.css     ✅
└── inject.js         # floating Workflow button ✅

## What Still Needs To Be Done (in priority order)

### ❌ 1. Mount /enterprise/ frontend route in urls.py
frontend_urls.py exists in enterprise_features but /enterprise/ is not 
in label_studio/core/urls.py. Need to add:
  path('enterprise/', include('enterprise_features.frontend_urls'))

### ❌ 2. Wire EnterpriseProjectAccessPermission into OSS endpoints
enterprise_features/permissions.py has the classes but they are NOT 
imported or used in projects/api.py or tasks/api.py.
Must append to permission_classes — never remove existing ones.

### ❌ 3. Annotator isolation in BaseTaskSerializer
tasks/serializers.py — the actual serializer is BaseTaskSerializer 
(not TaskSerializer — that's an alias via load_func).
Need to override annotations as SerializerMethodField so annotators 
only receive their own annotations, not colleagues'.
Superusers and managers see all annotations.
The relevant class is TaskWithAnnotationsAndPredictionsAndDraftsSerializer 
which already has a SerializerMethodField — look at that as a reference.

### ❌ 4. Fix signals.py connection timing
_connect_signals() is called at module import time (bottom of signals.py).
apps.py imports the module in ready() which triggers it.
This works but is fragile — if signals module is imported before apps 
are ready it will crash. Should be called explicitly in apps.py ready() 
and removed from module level.

### ✅ Already Done
- enterprise_features in INSTALLED_APPS
- /api/enterprise/ mounted
- migrations 0001 + 0002 applied
- collectstatic run
- inject.js in base.html (label_studio/templates/base.html line 250)
- Docker image built: myorg/label-studio:enterprise-features
- PostgreSQL running, app running at http://localhost:8080

## Key Rules
- NEVER remove existing OSS permission classes — only append
- NEVER touch web/ (React frontend) unless explicitly asked
- Every model change needs a migration
- Medical data — never log annotation content in debug output
- Run `python label_studio/manage.py check` after every change
- BaseTaskSerializer is the real serializer (TASK_SERIALIZER setting in base.py:639)
- base.html is at label_studio/templates/base.html (NOT core/templates/)

## Docker
- Image: myorg/label-studio:enterprise-features
- Compose file: ~/Label-studio/ls-enterprise/docker-compose.yml
- After code changes: rebuild image, then docker compose down && up
- Run migrations inside container after rebuild

## Source Zips (for reference)
- Zip 1: original enterprise_features (basic)
- Zip 2: upgraded with dashboard SPA, agreement metrics, audit log, comments
  Located at: ~/Label-studio/label-studio-new/ls-enterprise/

## Reference Docs (in /docs/)
- docs/API.md — full REST endpoint reference with curl examples
- docs/AGREEMENT_METRICS.md — how Cohen's κ, Fleiss κ, span IoU work
- docs/FRONTEND.md — dashboard SPA architecture
- docs/WHAT_IS_NOT_IMPLEMENTED.md — known gaps (SSO, real-time notifications)
- docs/SSO_OAUTH2_PROXY.md — SSO setup via oauth2-proxy
