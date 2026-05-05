"""
Sidecar models for project-membership, task-assignment, overlap, and review.

Why a separate app instead of editing projects/tasks/users in place?
  - Keeps the upstream merge surface tiny.
  - Lets you uninstall by removing the app + migrations without leaving FK
    debris in the core tables.
  - Makes ownership of the new behaviour obvious in code review.

All models hang off the existing User / Project / Task / Annotation models
via FKs; we never modify those tables.
"""
from django.conf import settings
from django.db import models


# ---------------------------------------------------------------------------
# 1. Project membership + roles
# ---------------------------------------------------------------------------

class ProjectRole(models.TextChoices):
    """Roles a user can hold within a single project."""
    ANNOTATOR = "annotator", "Annotator"
    REVIEWER = "reviewer", "Reviewer"
    MANAGER = "manager", "Manager"  # can edit project settings + manage members


class ProjectMembership(models.Model):
    """
    Pins a user into a project with a specific role. The presence of a row
    in this table is what gates project access — if a user has no membership
    row for a project, they cannot see or interact with it (when
    EnterpriseProjectAccessPermission is wired in).

    The org-level admin (User.is_superuser or organization owner) bypasses
    this check.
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
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="memberships_granted",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        unique_together = [("project", "user")]
        indexes = [
            models.Index(fields=["project", "user"]),
            models.Index(fields=["project", "role"]),
            models.Index(fields=["user", "role"]),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user_id}:{self.role}@project{self.project_id}"


# ---------------------------------------------------------------------------
# 2. Per-project workflow settings (overlap, review-required, etc.)
# ---------------------------------------------------------------------------

class ProjectWorkflowSettings(models.Model):
    """
    Per-project knobs the OSS Project model doesn't expose: how many
    annotators must label each task, whether review is required, etc.

    One-to-one with Project. Auto-created on project save via signal.
    """
    project = models.OneToOneField(
        "projects.Project",
        related_name="enterprise_workflow",
        on_delete=models.CASCADE,
        primary_key=True,
    )

    # How many DISTINCT annotators must label each task before it's
    # considered "done". 1 = single annotator (default OSS behaviour).
    annotators_per_task = models.PositiveSmallIntegerField(default=1)

    # If true, task assignment endpoint will only serve tasks this user
    # was explicitly assigned. If false, members can pull from a shared
    # queue (subject to overlap rules).
    require_explicit_assignment = models.BooleanField(default=False)

    # If true, completed annotations must be reviewed before the task is
    # closed. Reviewers see a separate review queue.
    require_review = models.BooleanField(default=False)

    # If true, an annotator who has already labelled a task cannot pull
    # it again under a different role (prevents self-review).
    block_self_review = models.BooleanField(default=True)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"workflow(project={self.project_id}, n={self.annotators_per_task})"


# ---------------------------------------------------------------------------
# 3. Explicit task assignment
# ---------------------------------------------------------------------------

class TaskAssignment(models.Model):
    """
    Links a Task to the User who has been assigned to act on it in a given
    role. Multiple assignments per task are normal: a task with
    annotators_per_task=3 will have 3 ANNOTATOR rows; if reviewed, also
    1+ REVIEWER row.

    `completed_at` is set by a signal when the corresponding annotation
    (or review) is created — see signals.py.
    """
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
        # A user can be assigned to a given task in a given role at most once.
        unique_together = [("task", "user", "role")]
        indexes = [
            models.Index(fields=["user", "role", "completed_at"]),
            models.Index(fields=["task", "role"]),
        ]
        ordering = ["-assigned_at"]

    def __str__(self):
        state = "done" if self.completed_at else "open"
        return f"task{self.task_id}->{self.user_id}({self.role},{state})"


# ---------------------------------------------------------------------------
# 4. Review of annotations
# ---------------------------------------------------------------------------

class AnnotationReviewStatus(models.TextChoices):
    PENDING = "pending", "Pending review"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"
    FIX_REQUESTED = "fix_requested", "Fix requested"


class AnnotationReview(models.Model):
    """
    A reviewer's verdict on an annotation. 1:1 with annotation — a single
    annotation gets one canonical review status; if you need multi-review,
    extend this to a many-to-one and add a primary flag.
    """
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
