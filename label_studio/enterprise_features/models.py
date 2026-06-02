"""
Sidecar models for project-membership, task-assignment, overlap, review,
workspaces, comments, audit log, and annotation history.

All models hang off the existing User / Project / Task / Annotation models
via FKs; we never modify those tables.
"""
from django.conf import settings
from django.db import models
from django.utils import timezone


# ===========================================================================
# 1. Project membership + roles
# ===========================================================================

class ProjectRole(models.TextChoices):
    """Roles a user can hold within a single project."""
    ANNOTATOR = "annotator", "Annotator"
    REVIEWER = "reviewer", "Reviewer"
    MANAGER = "manager", "Manager"


class ProjectMembershipQuerySet(models.QuerySet):
    """Custom queryset so view code can filter cleanly."""

    def active_for(self, user):
        """Memberships for this user that are not paused."""
        return self.filter(user=user, is_paused=False)

    def projects_visible_to(self, user):
        """Project IDs the user can see based on membership."""
        return self.filter(user=user).values_list("project_id", flat=True)


class ProjectMembership(models.Model):
    """
    Pins a user into a project with a specific role. Presence of a row
    here gates project access (when EnterpriseProjectAccessPermission is
    wired in). Org-wide admins bypass the check.

    Annotator pause + max-annotations are tracked here, not on User,
    because the same user might be paused on project A but active on
    project B.
    """
    project = models.ForeignKey(
        "projects.Project",
        related_name="enterprise_memberships",
        on_delete=models.CASCADE,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="enterprise_project_memberships",
        on_delete=models.CASCADE,
    )
    role = models.CharField(
        max_length=20,
        choices=ProjectRole.choices,
        default=ProjectRole.ANNOTATOR,
    )

    # Annotator pause / limits (per-membership).
    is_paused = models.BooleanField(default=False)
    paused_at = models.DateTimeField(null=True, blank=True)
    paused_reason = models.TextField(blank=True)
    max_annotations = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Hard cap on annotations this user may submit in this "
                  "project. NULL = unlimited.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="memberships_granted",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    objects = ProjectMembershipQuerySet.as_manager()

    class Meta:
        unique_together = [("project", "user")]
        indexes = [
            models.Index(fields=["project", "user"]),
            models.Index(fields=["project", "role"]),
            models.Index(fields=["user", "role"]),
            models.Index(fields=["project", "is_paused"]),
        ]
        ordering = ["-created_at"]

    def pause(self, reason: str = ""):
        self.is_paused = True
        self.paused_at = timezone.now()
        self.paused_reason = reason
        self.save(update_fields=["is_paused", "paused_at", "paused_reason"])

    def unpause(self):
        self.is_paused = False
        self.paused_at = None
        self.paused_reason = ""
        self.save(update_fields=["is_paused", "paused_at", "paused_reason"])

    def __str__(self):
        return f"{self.user_id}:{self.role}@project{self.project_id}"


# ===========================================================================
# 2. Per-project workflow settings
# ===========================================================================

class ProjectWorkflowSettings(models.Model):
    project = models.OneToOneField(
        "projects.Project",
        related_name="enterprise_workflow",
        on_delete=models.CASCADE,
        primary_key=True,
    )
    annotators_per_task = models.PositiveSmallIntegerField(default=1)
    require_explicit_assignment = models.BooleanField(default=False)
    require_review = models.BooleanField(default=False)
    block_self_review = models.BooleanField(default=True)

    # Auto-pause: when a member submits this many annotations, pause them.
    # NULL = no auto-pause. Useful for sanity-rate-limiting new annotators
    # so they get reviewed before they steamroll the project.
    auto_pause_at_annotations = models.PositiveIntegerField(
        null=True, blank=True
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"workflow(project={self.project_id}, n={self.annotators_per_task})"


# ===========================================================================
# 3. Task assignment
# ===========================================================================

class TaskAssignment(models.Model):
    task = models.ForeignKey(
        "tasks.Task",
        related_name="enterprise_assignments",
        on_delete=models.CASCADE,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="enterprise_assignments",
        on_delete=models.CASCADE,
    )
    role = models.CharField(
        max_length=20,
        choices=ProjectRole.choices,
        default=ProjectRole.ANNOTATOR,
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="assignments_made",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("task", "user", "role")]
        indexes = [
            models.Index(fields=["user", "role", "completed_at"]),
            models.Index(fields=["task", "role"]),
        ]
        ordering = ["-assigned_at"]


# ===========================================================================
# 4. Annotation review
# ===========================================================================

class AnnotationReviewStatus(models.TextChoices):
    PENDING = "pending", "Pending review"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"
    FIX_REQUESTED = "fix_requested", "Fix requested"


class AnnotationReview(models.Model):
    annotation = models.OneToOneField(
        "tasks.Annotation",
        related_name="enterprise_review",
        on_delete=models.CASCADE,
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="reviews_authored",
        on_delete=models.SET_NULL,
        null=True,
    )
    status = models.CharField(
        max_length=20,
        choices=AnnotationReviewStatus.choices,
        default=AnnotationReviewStatus.PENDING,
    )
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["reviewer", "status"]),
        ]
        ordering = ["-updated_at"]


# ===========================================================================
# 5. Workspaces
# ===========================================================================

class Workspace(models.Model):
    organization = models.ForeignKey(
        "organizations.Organization",
        related_name="enterprise_workspaces",
        on_delete=models.CASCADE,
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="workspaces_created",
        on_delete=models.SET_NULL,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    is_archived = models.BooleanField(default=False)

    class Meta:
        indexes = [models.Index(fields=["organization", "is_archived"])]
        ordering = ["title"]

    def __str__(self):
        return f"workspace:{self.title}"


class WorkspaceProject(models.Model):
    """A project belongs to at most one workspace at a time."""
    workspace = models.ForeignKey(
        Workspace,
        related_name="workspace_projects",
        on_delete=models.CASCADE,
    )
    project = models.OneToOneField(
        "projects.Project",
        related_name="enterprise_workspace_link",
        on_delete=models.CASCADE,
    )
    added_at = models.DateTimeField(auto_now_add=True)


class WorkspaceMembership(models.Model):
    workspace = models.ForeignKey(
        Workspace,
        related_name="memberships",
        on_delete=models.CASCADE,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="workspace_memberships",
        on_delete=models.CASCADE,
    )
    can_create_projects = models.BooleanField(default=False)
    is_admin = models.BooleanField(
        default=False,
        help_text="Workspace admins can manage workspace membership and "
                  "settings, but still need a ProjectMembership row to "
                  "interact with individual projects.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("workspace", "user")]
        indexes = [models.Index(fields=["user", "workspace"])]


# ===========================================================================
# 6. Comments (on tasks or annotations)
# ===========================================================================

class CommentTarget(models.TextChoices):
    TASK = "task", "Task"
    ANNOTATION = "annotation", "Annotation"


class Comment(models.Model):
    """
    A comment on either a Task or an Annotation. We use a
    parent_kind/parent_id pair instead of GenericForeignKey to keep
    queries simple and indexes effective.

    `project` is denormalised for permission filtering — fetching all
    comments visible to a user is then a single index scan.
    """
    project = models.ForeignKey(
        "projects.Project",
        related_name="enterprise_comments",
        on_delete=models.CASCADE,
    )
    parent_kind = models.CharField(max_length=20, choices=CommentTarget.choices)
    parent_id = models.BigIntegerField()

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="comments_authored",
        on_delete=models.SET_NULL,
        null=True,
    )
    body = models.TextField()

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="comments_resolved",
        on_delete=models.SET_NULL,
        null=True, blank=True,
    )

    class Meta:
        indexes = [
            models.Index(fields=["parent_kind", "parent_id"]),
            models.Index(fields=["project", "resolved_at"]),
            models.Index(fields=["author", "created_at"]),
        ]
        ordering = ["created_at"]

    def resolve(self, by_user):
        self.resolved_at = timezone.now()
        self.resolved_by = by_user
        self.save(update_fields=["resolved_at", "resolved_by"])


# ===========================================================================
# 7. Audit log (append-only)
# ===========================================================================

class AuditAction(models.TextChoices):
    PROJECT_CREATED = "project.created", "Project created"
    PROJECT_UPDATED = "project.updated", "Project updated"
    PROJECT_DELETED = "project.deleted", "Project deleted"
    MEMBER_ADDED = "member.added", "Member added"
    MEMBER_REMOVED = "member.removed", "Member removed"
    MEMBER_PAUSED = "member.paused", "Member paused"
    MEMBER_UNPAUSED = "member.unpaused", "Member unpaused"
    WORKFLOW_UPDATED = "workflow.updated", "Workflow settings updated"
    ASSIGNMENT_CREATED = "assignment.created", "Task assignment created"
    ANNOTATION_CREATED = "annotation.created", "Annotation created"
    ANNOTATION_UPDATED = "annotation.updated", "Annotation updated"
    ANNOTATION_DELETED = "annotation.deleted", "Annotation deleted"
    REVIEW_SUBMITTED = "review.submitted", "Review submitted"
    LOGIN = "auth.login", "User logged in"
    LOGOUT = "auth.logout", "User logged out"


class AuditEventManager(models.Manager):
    def log(self, *, actor=None, actor_id=None, action: str, target_kind: str = "",
            target_id=None, project=None, payload=None,
            ip_address=None) -> "AuditEvent":
        """Single entry point for writing audit events.

        Accepts either actor= (User instance) or actor_id= (int FK) —
        callers that already have the PK can avoid an extra DB lookup.
        """
        if actor is not None:
            actor_id = actor.pk
        return self.create(
            actor_id=actor_id,
            action=action,
            target_kind=target_kind,
            target_id=target_id,
            project=project,
            payload=payload or {},
            ip_address=ip_address,
        )


class AuditEvent(models.Model):
    """
    Immutable, append-only audit record for HIPAA-style "who-touched-what".

    Append-only enforced at the model layer: save() refuses to overwrite
    an existing pk, and delete() raises. This won't stop a determined
    DBA, but it protects against routine code mistakes.
    """
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="audit_events",
        on_delete=models.SET_NULL,
        null=True, blank=True,
    )
    action = models.CharField(max_length=64)
    target_kind = models.CharField(max_length=64, blank=True)
    target_id = models.BigIntegerField(null=True, blank=True)
    project = models.ForeignKey(
        "projects.Project",
        related_name="audit_events",
        on_delete=models.SET_NULL,
        null=True, blank=True,
    )
    payload = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    objects = AuditEventManager()

    class Meta:
        indexes = [
            models.Index(fields=["target_kind", "target_id"]),
            models.Index(fields=["project", "timestamp"]),
            models.Index(fields=["actor", "timestamp"]),
            models.Index(fields=["action", "timestamp"]),
        ]
        ordering = ["-timestamp"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise RuntimeError(
                "AuditEvent rows are append-only and cannot be modified."
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError(
            "AuditEvent rows are append-only and cannot be deleted."
        )


# ===========================================================================
# 8. Annotation history
# ===========================================================================

class AnnotationChangeKind(models.TextChoices):
    CREATE = "create", "Created"
    UPDATE = "update", "Updated"
    REVIEW = "review", "Review status changed"


class AnnotationHistory(models.Model):
    """
    Snapshot taken every time an annotation is created or updated. This
    gives you the full timeline of an annotation, which the OSS edition
    does not retain.

    `previous_result` is the `result` JSON before the change took
    effect, so you can diff against the current state on the
    Annotation row itself.
    """
    annotation = models.ForeignKey(
        "tasks.Annotation",
        related_name="enterprise_history",
        on_delete=models.CASCADE,
    )
    change_kind = models.CharField(
        max_length=20, choices=AnnotationChangeKind.choices
    )
    captured_at = models.DateTimeField(auto_now_add=True)
    captured_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True, blank=True,
    )
    previous_result = models.JSONField(default=list, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        indexes = [models.Index(fields=["annotation", "captured_at"])]
        ordering = ["captured_at"]
