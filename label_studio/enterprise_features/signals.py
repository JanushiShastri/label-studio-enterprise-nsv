"""
Signal handlers wiring the sidecar into the host app's lifecycle:

  1. Auto-create ProjectWorkflowSettings + Manager membership on project
     creation.
  2. Stamp TaskAssignment.completed_at when the matching Annotation lands.
  3. Capture an AuditEvent on every interesting state change.
  4. Capture AnnotationHistory snapshots before each annotation update.
  5. Auto-pause an annotator who exceeds the project's
     auto_pause_at_annotations threshold.

All host-model imports are deferred until apps are ready.
"""
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.db.models.signals import (
    post_delete,
    post_save,
    pre_save,
)
from django.dispatch import receiver
from django.utils import timezone

from .models import (
    AnnotationChangeKind,
    AnnotationHistory,
    AuditAction,
    AuditEvent,
    ProjectMembership,
    ProjectRole,
    ProjectWorkflowSettings,
    TaskAssignment,
)


# ---------------------------------------------------------------------------
# Project lifecycle
# ---------------------------------------------------------------------------

def _on_project_saved(sender, instance, created, **kwargs):
    if not created:
        AuditEvent.objects.log(
            actor=getattr(instance, "_audit_actor", None),
            action=AuditAction.PROJECT_UPDATED,
            target_kind="Project",
            target_id=instance.pk,
            project=instance,
        )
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

    AuditEvent.objects.log(
        actor=creator,
        action=AuditAction.PROJECT_CREATED,
        target_kind="Project",
        target_id=instance.pk,
        project=instance,
        payload={"title": getattr(instance, "title", "")},
    )


def _on_project_deleted(sender, instance, **kwargs):
    AuditEvent.objects.log(
        actor=getattr(instance, "_audit_actor", None),
        action=AuditAction.PROJECT_DELETED,
        target_kind="Project",
        target_id=instance.pk,
        # project FK is null because the project is gone
        payload={"title": getattr(instance, "title", "")},
    )


# ---------------------------------------------------------------------------
# Membership lifecycle
# ---------------------------------------------------------------------------

@receiver(post_save, sender=ProjectMembership)
def _on_membership_saved(sender, instance, created, **kwargs):
    if created:
        AuditEvent.objects.log(
            actor=instance.created_by,
            action=AuditAction.MEMBER_ADDED,
            target_kind="ProjectMembership",
            target_id=instance.pk,
            project=instance.project,
            payload={
                "user_id": instance.user_id,
                "role": instance.role,
            },
        )


@receiver(post_delete, sender=ProjectMembership)
def _on_membership_deleted(sender, instance, **kwargs):
    AuditEvent.objects.log(
        action=AuditAction.MEMBER_REMOVED,
        target_kind="ProjectMembership",
        target_id=instance.pk,
        project=instance.project_id and instance.project or None,
        payload={
            "user_id": instance.user_id,
            "role": instance.role,
        },
    )


# ---------------------------------------------------------------------------
# Annotation lifecycle: pre_save snapshot, post_save audit + auto-pause
# ---------------------------------------------------------------------------

def _on_annotation_pre_save(sender, instance, **kwargs):
    """
    Before an annotation is saved, capture its previous result so we have
    the full edit history. Skip if it's a fresh insert.
    """
    if instance.pk is None:
        return  # creation — handled in post_save
    try:
        previous = sender.objects.only("result").get(pk=instance.pk)
    except sender.DoesNotExist:
        return
    AnnotationHistory.objects.create(
        annotation_id=instance.pk,
        change_kind=AnnotationChangeKind.UPDATE,
        captured_by=getattr(instance, "completed_by", None),
        previous_result=previous.result or [],
    )


def _on_annotation_post_save(sender, instance, created, **kwargs):
    # Skip cancelled annotations (skips, not real work).
    if getattr(instance, "was_cancelled", False):
        return

    user_id = getattr(instance, "completed_by_id", None)
    task_id = getattr(instance, "task_id", None)
    project = getattr(getattr(instance, "task", None), "project", None)

    if created:
        # First time we see this annotation — log creation + initial history.
        AnnotationHistory.objects.create(
            annotation_id=instance.pk,
            change_kind=AnnotationChangeKind.CREATE,
            captured_by_id=user_id,
            previous_result=[],
        )
        AuditEvent.objects.log(
            actor_id=user_id,
            action=AuditAction.ANNOTATION_CREATED,
            target_kind="Annotation",
            target_id=instance.pk,
            project=project,
            payload={"task_id": task_id},
        )
    else:
        AuditEvent.objects.log(
            actor_id=user_id,
            action=AuditAction.ANNOTATION_UPDATED,
            target_kind="Annotation",
            target_id=instance.pk,
            project=project,
            payload={"task_id": task_id},
        )

    if not (user_id and task_id):
        return

    # Stamp matching open assignment as completed.
    TaskAssignment.objects.filter(
        task_id=task_id,
        user_id=user_id,
        role=ProjectRole.ANNOTATOR,
        completed_at__isnull=True,
    ).update(completed_at=timezone.now())

    # Auto-pause check.
    if project is not None and created:
        try:
            workflow = project.enterprise_workflow
        except ProjectWorkflowSettings.DoesNotExist:
            return
        threshold = workflow.auto_pause_at_annotations
        if not threshold:
            return
        membership = ProjectMembership.objects.filter(
            project=project, user_id=user_id, is_paused=False
        ).first()
        if membership is None:
            return
        from tasks.models import Annotation
        submitted = Annotation.objects.filter(
            task__project=project,
            completed_by_id=user_id,
            was_cancelled=False,
        ).count()
        if submitted >= threshold:
            membership.pause(
                reason=f"Auto-paused after {submitted} annotations "
                       f"(threshold {threshold}). A manager must "
                       f"un-pause to continue."
            )
            AuditEvent.objects.log(
                action=AuditAction.MEMBER_PAUSED,
                target_kind="ProjectMembership",
                target_id=membership.pk,
                project=project,
                payload={
                    "user_id": user_id,
                    "auto_paused": True,
                    "annotations_submitted": submitted,
                },
            )


def _on_annotation_deleted(sender, instance, **kwargs):
    AuditEvent.objects.log(
        action=AuditAction.ANNOTATION_DELETED,
        target_kind="Annotation",
        target_id=instance.pk,
        project=getattr(getattr(instance, "task", None), "project", None),
        payload={"task_id": getattr(instance, "task_id", None)},
    )


# ---------------------------------------------------------------------------
# Auth events
# ---------------------------------------------------------------------------

@receiver(user_logged_in)
def _on_login(sender, user, request, **kwargs):
    AuditEvent.objects.log(
        actor=user,
        action=AuditAction.LOGIN,
        target_kind="User",
        target_id=user.pk,
        ip_address=_extract_ip(request),
    )


@receiver(user_logged_out)
def _on_logout(sender, user, request, **kwargs):
    if user is None:
        return
    AuditEvent.objects.log(
        actor=user,
        action=AuditAction.LOGOUT,
        target_kind="User",
        target_id=user.pk,
        ip_address=_extract_ip(request),
    )


def _extract_ip(request) -> str | None:
    if request is None:
        return None
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


# ---------------------------------------------------------------------------
# Late connection
# ---------------------------------------------------------------------------

def _connect_signals():
    from projects.models import Project
    from tasks.models import Annotation

    post_save.connect(
        _on_project_saved, sender=Project, dispatch_uid="ent_proj_saved"
    )
    post_delete.connect(
        _on_project_deleted, sender=Project, dispatch_uid="ent_proj_deleted"
    )
    pre_save.connect(
        _on_annotation_pre_save, sender=Annotation,
        dispatch_uid="ent_anno_presave",
    )
    post_save.connect(
        _on_annotation_post_save, sender=Annotation,
        dispatch_uid="ent_anno_postsave",
    )
    post_delete.connect(
        _on_annotation_deleted, sender=Annotation,
        dispatch_uid="ent_anno_deleted",
    )


