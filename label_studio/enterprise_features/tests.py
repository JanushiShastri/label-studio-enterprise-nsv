"""
Smoke tests for the enterprise_features app.

Run from inside the patched Label Studio repo:
    cd label-studio
    DJANGO_SETTINGS_MODULE=core.settings.label_studio \
        pytest label_studio/enterprise_features/tests.py -vv

These tests verify core invariants. Adapt the `project` fixture to match
your fork's exact Project model signature if needed.
"""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def project(db):
    from organizations.models import Organization
    from projects.models import Project

    owner = User.objects.create_user(
        email="[email protected]", username="owner", password="x",
    )
    org = Organization.create_organization(created_by=owner, title="t")
    owner.active_organization = org
    owner.save()

    return Project.objects.create(
        title="Test Project",
        organization=org,
        created_by=owner,
        label_config="<View><TimeSeriesLabels name='l' toName='ts'><Label value='A'/><Label value='B'/></TimeSeriesLabels><TimeSeries name='ts' value='$ts'/></View>",
    )


# ---------------------------------------------------------------------------
# Workflow autocreation + manager bootstrap
# ---------------------------------------------------------------------------

def test_workflow_autocreated_on_project(project):
    from enterprise_features.models import ProjectWorkflowSettings
    assert ProjectWorkflowSettings.objects.filter(project=project).exists()
    assert project.enterprise_workflow.annotators_per_task == 1


def test_creator_gets_manager_role(project):
    from enterprise_features.models import ProjectMembership, ProjectRole
    m = ProjectMembership.objects.get(project=project, user=project.created_by)
    assert m.role == ProjectRole.MANAGER


# ---------------------------------------------------------------------------
# Overlap + de-dup
# ---------------------------------------------------------------------------

def test_overlap_blocks_extra_annotations(project, db):
    from tasks.models import Annotation, Task
    from enterprise_features.models import ProjectMembership, ProjectRole
    from enterprise_features.task_queue import next_task_for_annotation

    project.enterprise_workflow.annotators_per_task = 2
    project.enterprise_workflow.save()

    task = Task.objects.create(project=project, data={"ts": "x"})
    annotators = []
    for i in range(3):
        u = User.objects.create_user(email=f"a{i}@x", username=f"a{i}", password="x")
        ProjectMembership.objects.create(
            project=project, user=u, role=ProjectRole.ANNOTATOR
        )
        annotators.append(u)

    Annotation.objects.create(task=task, completed_by=annotators[0], result=[])
    Annotation.objects.create(task=task, completed_by=annotators[1], result=[])
    assert next_task_for_annotation(annotators[2], project) is None


def test_user_does_not_get_already_annotated_task(project, db):
    from tasks.models import Annotation, Task
    from enterprise_features.models import ProjectMembership, ProjectRole
    from enterprise_features.task_queue import next_task_for_annotation

    project.enterprise_workflow.annotators_per_task = 5
    project.enterprise_workflow.save()
    task = Task.objects.create(project=project, data={"ts": "x"})

    u = User.objects.create_user(email="[email protected]", username="dup", password="x")
    ProjectMembership.objects.create(project=project, user=u, role=ProjectRole.ANNOTATOR)
    Annotation.objects.create(task=task, completed_by=u, result=[])
    assert next_task_for_annotation(u, project) is None


# ---------------------------------------------------------------------------
# Pause and max_annotations
# ---------------------------------------------------------------------------

def test_paused_member_cannot_pull_tasks(project, db):
    from tasks.models import Task
    from enterprise_features.models import ProjectMembership, ProjectRole
    from enterprise_features.task_queue import (
        AnnotatorBlocked, next_task_for_annotation,
    )

    Task.objects.create(project=project, data={"ts": "x"})
    u = User.objects.create_user(email="[email protected]", username="p", password="x")
    m = ProjectMembership.objects.create(
        project=project, user=u, role=ProjectRole.ANNOTATOR
    )
    m.pause(reason="test")

    with pytest.raises(AnnotatorBlocked):
        next_task_for_annotation(u, project)


def test_max_annotations_blocks_after_cap(project, db):
    from tasks.models import Annotation, Task
    from enterprise_features.models import ProjectMembership, ProjectRole
    from enterprise_features.task_queue import (
        AnnotatorBlocked, next_task_for_annotation,
    )

    Task.objects.create(project=project, data={"ts": "x"})
    Task.objects.create(project=project, data={"ts": "y"})

    u = User.objects.create_user(email="[email protected]", username="c", password="x")
    ProjectMembership.objects.create(
        project=project, user=u, role=ProjectRole.ANNOTATOR, max_annotations=1,
    )
    # Submit one annotation, hit the cap, next pull must raise.
    first_task = Task.objects.filter(project=project).first()
    Annotation.objects.create(task=first_task, completed_by=u, result=[])
    with pytest.raises(AnnotatorBlocked):
        next_task_for_annotation(u, project)


def test_auto_pause_at_threshold(project, db):
    from tasks.models import Annotation, Task
    from enterprise_features.models import ProjectMembership, ProjectRole

    project.enterprise_workflow.auto_pause_at_annotations = 2
    project.enterprise_workflow.save()

    u = User.objects.create_user(email="[email protected]", username="ap", password="x")
    membership = ProjectMembership.objects.create(
        project=project, user=u, role=ProjectRole.ANNOTATOR
    )

    for i in range(2):
        t = Task.objects.create(project=project, data={"ts": str(i)})
        Annotation.objects.create(task=t, completed_by=u, result=[])

    membership.refresh_from_db()
    assert membership.is_paused is True


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

def test_audit_event_immutable(project):
    from enterprise_features.models import AuditEvent

    ev = AuditEvent.objects.log(
        action="test.action", target_kind="Test", target_id=1,
        project=project,
    )
    with pytest.raises(RuntimeError):
        ev.payload = {"changed": True}
        ev.save()
    with pytest.raises(RuntimeError):
        ev.delete()


def test_project_creation_writes_audit_event(project):
    from enterprise_features.models import AuditAction, AuditEvent
    assert AuditEvent.objects.filter(
        action=AuditAction.PROJECT_CREATED, project=project,
    ).exists()


def test_annotation_creation_writes_audit_event(project, db):
    from tasks.models import Annotation, Task
    from enterprise_features.models import AuditAction, AuditEvent

    task = Task.objects.create(project=project, data={"ts": "x"})
    u = User.objects.create_user(email="[email protected]", username="ah", password="x")
    Annotation.objects.create(task=task, completed_by=u, result=[])
    assert AuditEvent.objects.filter(
        action=AuditAction.ANNOTATION_CREATED, project=project,
    ).exists()


# ---------------------------------------------------------------------------
# Annotation history
# ---------------------------------------------------------------------------

def test_annotation_history_captures_create_and_update(project, db):
    from tasks.models import Annotation, Task
    from enterprise_features.models import (
        AnnotationChangeKind, AnnotationHistory,
    )

    task = Task.objects.create(project=project, data={"ts": "x"})
    u = User.objects.create_user(email="[email protected]", username="hi", password="x")

    a = Annotation.objects.create(task=task, completed_by=u, result=[{"v": 1}])
    a.result = [{"v": 2}]
    a.save()

    history = AnnotationHistory.objects.filter(annotation=a).order_by("captured_at")
    kinds = [h.change_kind for h in history]
    assert AnnotationChangeKind.CREATE in kinds
    assert AnnotationChangeKind.UPDATE in kinds


# ---------------------------------------------------------------------------
# Agreement metrics
# ---------------------------------------------------------------------------

def test_cohens_kappa_perfect_agreement():
    from enterprise_features.agreement import cohens_kappa

    out = cohens_kappa(["A", "B", "A"], ["A", "B", "A"])
    assert abs(out["kappa"] - 1.0) < 1e-9


def test_cohens_kappa_no_agreement():
    from enterprise_features.agreement import cohens_kappa

    # Random-ish disagreement; kappa should be near 0 or negative.
    out = cohens_kappa(["A", "B", "A", "B"], ["B", "A", "B", "A"])
    assert out["kappa"] <= 0.0


def test_fleiss_kappa_perfect_agreement():
    import numpy as np
    from enterprise_features.agreement import fleiss_kappa

    # 4 items, 2 categories, 3 raters all agreeing per item.
    M = np.array([[3, 0], [3, 0], [0, 3], [0, 3]])
    out = fleiss_kappa(M)
    assert abs(out["kappa"] - 1.0) < 1e-9


def test_temporal_iou_disjoint():
    from enterprise_features.agreement import temporal_iou
    assert temporal_iou((0, 5), (10, 15)) == 0.0


def test_temporal_iou_perfect_overlap():
    from enterprise_features.agreement import temporal_iou
    assert temporal_iou((0, 10), (0, 10)) == 1.0


def test_mean_pairwise_iou_two_perfect_raters():
    from enterprise_features.agreement import mean_pairwise_iou
    spans = [
        [{"start": 0, "end": 10, "label": "A"}],
        [{"start": 0, "end": 10, "label": "A"}],
    ]
    out = mean_pairwise_iou(spans, iou_threshold=0.5)
    assert abs(out["mean_iou"] - 1.0) < 1e-9
    assert out["n_matches"] == 1


# ---------------------------------------------------------------------------
# Workspaces
# ---------------------------------------------------------------------------

def test_workspace_creator_is_admin(project, db):
    from enterprise_features.models import (
        Workspace, WorkspaceMembership,
    )
    org = project.organization
    user = User.objects.create_user(email="[email protected]", username="ws", password="x")
    user.active_organization = org
    user.save()

    client = APIClient()
    client.force_authenticate(user=user)
    r = client.post("/api/enterprise/workspaces/", {
        "title": "Study A", "description": "test", "organization": org.id,
    }, format="json")
    assert r.status_code == 201, r.data

    ws = Workspace.objects.get(pk=r.data["id"])
    assert WorkspaceMembership.objects.filter(
        workspace=ws, user=user, is_admin=True
    ).exists()


# ---------------------------------------------------------------------------
# Comments
# ---------------------------------------------------------------------------

def test_comment_create_and_resolve(project, db):
    from enterprise_features.models import Comment, ProjectMembership, ProjectRole

    user = User.objects.create_user(email="[email protected]", username="cm", password="x")
    ProjectMembership.objects.create(
        project=project, user=user, role=ProjectRole.MANAGER,
    )

    client = APIClient()
    client.force_authenticate(user=user)
    r = client.post(f"/api/enterprise/projects/{project.id}/comments/", {
        "parent_kind": "task", "parent_id": 999, "body": "FYI",
    }, format="json")
    assert r.status_code == 201, r.data
    cid = r.data["id"]

    r2 = client.post(
        f"/api/enterprise/projects/{project.id}/comments/{cid}/resolve/"
    )
    assert r2.status_code == 200
    c = Comment.objects.get(pk=cid)
    assert c.resolved_at is not None


# ---------------------------------------------------------------------------
# Bulk assignment idempotence
# ---------------------------------------------------------------------------

def test_bulk_assignment_is_idempotent(project, db):
    from tasks.models import Task
    from enterprise_features.models import (
        ProjectMembership, ProjectRole, TaskAssignment,
    )

    tasks = [Task.objects.create(project=project, data={"ts": str(i)}) for i in range(3)]
    user = User.objects.create_user(email="[email protected]", username="b", password="x")
    ProjectMembership.objects.create(
        project=project, user=user, role=ProjectRole.ANNOTATOR
    )

    client = APIClient()
    client.force_authenticate(user=project.created_by)
    url = f"/api/enterprise/projects/{project.id}/assignments/bulk/"
    body = {
        "task_ids": [t.id for t in tasks],
        "user_ids": [user.id], "role": "annotator",
    }
    r1 = client.post(url, body, format="json")
    r2 = client.post(url, body, format="json")
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert TaskAssignment.objects.filter(user=user).count() == 3
