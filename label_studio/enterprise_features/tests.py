"""
Smoke tests for the enterprise_features app.

Run from inside the patched Label Studio repo:
    cd label-studio
    DJANGO_SETTINGS_MODULE=core.settings.label_studio \
        pytest label_studio/enterprise_features/tests.py -vv

These tests verify the core invariants:
  1. Workflow settings auto-create on project creation.
  2. Project creator gets a Manager membership automatically.
  3. The next-task fetcher respects overlap rules.
  4. The next-task fetcher excludes already-annotated tasks.
  5. Bulk assignment works and is idempotent.
"""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()


@pytest.fixture
def project(db):
    """
    Create a minimal Project owned by a fresh user.

    NOTE: Label Studio's Project model has many required fields and the
    exact signature varies by version. Adjust the create() call to match
    whatever your fork's Project model needs (label_config, organization,
    etc.).
    """
    from organizations.models import Organization
    from projects.models import Project

    owner = User.objects.create_user(
        email="[email protected]",
        username="owner",
        password="x",
    )
    org = Organization.create_organization(created_by=owner, title="t")
    owner.active_organization = org
    owner.save()

    proj = Project.objects.create(
        title="Test Project",
        organization=org,
        created_by=owner,
        label_config="<View><TimeSeriesLabels name='l' toName='ts'><Label value='A'/></TimeSeriesLabels><TimeSeries name='ts' value='$ts'/></View>",
    )
    return proj


def test_workflow_autocreated_on_project(project):
    from enterprise_features.models import ProjectWorkflowSettings

    assert ProjectWorkflowSettings.objects.filter(project=project).exists()
    workflow = project.enterprise_workflow
    assert workflow.annotators_per_task == 1
    assert workflow.require_review is False


def test_creator_gets_manager_role(project):
    from enterprise_features.models import ProjectMembership, ProjectRole

    membership = ProjectMembership.objects.get(
        project=project, user=project.created_by
    )
    assert membership.role == ProjectRole.MANAGER


def test_overlap_blocks_extra_annotations(project, db):
    """With annotators_per_task=2, the third user must not get the task."""
    from tasks.models import Annotation, Task

    from enterprise_features.models import ProjectMembership, ProjectRole
    from enterprise_features.task_queue import next_task_for_annotation

    project.enterprise_workflow.annotators_per_task = 2
    project.enterprise_workflow.save()

    task = Task.objects.create(project=project, data={"ts": "x"})

    annotators = []
    for i in range(3):
        u = User.objects.create_user(
            email=f"a{i}@x", username=f"a{i}", password="x"
        )
        ProjectMembership.objects.create(
            project=project, user=u, role=ProjectRole.ANNOTATOR
        )
        annotators.append(u)

    # First two annotators submit annotations.
    Annotation.objects.create(task=task, completed_by=annotators[0], result=[])
    Annotation.objects.create(task=task, completed_by=annotators[1], result=[])

    # Third annotator should NOT get this task — overlap is hit.
    assert next_task_for_annotation(annotators[2], project) is None


def test_user_does_not_get_already_annotated_task(project, db):
    from tasks.models import Annotation, Task

    from enterprise_features.models import ProjectMembership, ProjectRole
    from enterprise_features.task_queue import next_task_for_annotation

    project.enterprise_workflow.annotators_per_task = 5
    project.enterprise_workflow.save()

    task = Task.objects.create(project=project, data={"ts": "x"})

    u = User.objects.create_user(email="[email protected]", username="dup", password="x")
    ProjectMembership.objects.create(
        project=project, user=u, role=ProjectRole.ANNOTATOR
    )

    Annotation.objects.create(task=task, completed_by=u, result=[])
    # Even though target=5, this user has already done it.
    assert next_task_for_annotation(u, project) is None


def test_bulk_assignment_is_idempotent(project, db):
    from tasks.models import Task

    from enterprise_features.models import (
        ProjectMembership,
        ProjectRole,
        TaskAssignment,
    )

    tasks = [
        Task.objects.create(project=project, data={"ts": str(i)})
        for i in range(3)
    ]
    user = User.objects.create_user(email="[email protected]", username="b", password="x")
    ProjectMembership.objects.create(
        project=project, user=user, role=ProjectRole.ANNOTATOR
    )

    client = APIClient()
    client.force_authenticate(user=project.created_by)
    url = f"/api/enterprise/projects/{project.id}/assignments/bulk/"
    body = {
        "task_ids": [t.id for t in tasks],
        "user_ids": [user.id],
        "role": "annotator",
    }
    r1 = client.post(url, body, format="json")
    r2 = client.post(url, body, format="json")
    assert r1.status_code == 201, r1.data
    assert r2.status_code == 201, r2.data
    # Should still be exactly 3 rows.
    assert TaskAssignment.objects.filter(user=user).count() == 3
