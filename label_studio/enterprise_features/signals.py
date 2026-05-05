"""
Signal handlers — kept tiny by design.

Two responsibilities:
  1. Auto-create a ProjectWorkflowSettings row when a Project is created.
     Without this, every API call would have to .get_or_create which is
     slower and mildly racy.
  2. When an Annotation is saved, stamp the matching open
     TaskAssignment.completed_at so dashboards and the queue logic agree
     on what's done.
"""
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import (
    ProjectMembership,
    ProjectRole,
    ProjectWorkflowSettings,
    TaskAssignment,
)


# ---------------------------------------------------------------------------
# Auto-create workflow settings + bootstrap the project owner as a Manager
# ---------------------------------------------------------------------------

def _on_project_saved(sender, instance, created, **kwargs):
    """
    On a fresh Project, create the default workflow row and grant the
    creator a Manager membership so they don't lock themselves out.
    """
    if not created:
        return

    ProjectWorkflowSettings.objects.get_or_create(project=instance)

    creator = getattr(instance, "created_by", None)
    if creator is not None:
        ProjectMembership.objects.get_or_create(
            project=instance,
            user=creator,
            defaults={
                "role": ProjectRole.MANAGER,
                "created_by": creator,
            },
        )


# ---------------------------------------------------------------------------
# Stamp TaskAssignment.completed_at when an annotation lands
# ---------------------------------------------------------------------------

def _on_annotation_saved(sender, instance, created, **kwargs):
    """
    When an annotation is created (or marked completed), close the matching
    open TaskAssignment row for that user/task. This is what lets queue
    logic know "this user is done with this task."
    """
    # Skip cancelled annotations — they're skips, not real work.
    if getattr(instance, "was_cancelled", False):
        return

    user_id = getattr(instance, "completed_by_id", None)
    task_id = getattr(instance, "task_id", None)
    if not (user_id and task_id):
        return

    from django.utils import timezone

    TaskAssignment.objects.filter(
        task_id=task_id,
        user_id=user_id,
        role=ProjectRole.ANNOTATOR,
        completed_at__isnull=True,
    ).update(completed_at=timezone.now())


# ---------------------------------------------------------------------------
# Late binding so we don't import host models at module-load
# ---------------------------------------------------------------------------

def _connect_signals():
    """
    Defer connection so the host apps (projects, tasks) are fully loaded
    by the time we wire receivers in. Called from apps.py:ready().
    """
    from projects.models import Project
    from tasks.models import Annotation

    post_save.connect(
        _on_project_saved, sender=Project, dispatch_uid="ent_proj_saved"
    )
    post_save.connect(
        _on_annotation_saved, sender=Annotation, dispatch_uid="ent_anno_saved"
    )


# Run on import (apps.py imports this module from ready()).
_connect_signals()
