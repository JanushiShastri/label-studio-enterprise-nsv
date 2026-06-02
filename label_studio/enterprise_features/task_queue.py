"""
Overlap-aware task assignment / next-task selection.

This module replaces the OSS "give me the next task" logic with one that:

  1. Respects ProjectMembership — only project members can pull tasks.
  2. Respects role — annotators get an annotation queue, reviewers get a
     review queue.
  3. Respects ProjectWorkflowSettings.annotators_per_task — a task is
     "available for annotation" only if fewer than N distinct annotators
     have submitted on it.
  4. Respects explicit TaskAssignment when require_explicit_assignment is
     true: a user only sees tasks where they have a row in TaskAssignment.
  5. Skips tasks the user has already annotated (no double-counting).
  6. Honours block_self_review.

This is the algorithm that makes consensus labelling actually work.
"""
from __future__ import annotations

from typing import Optional

from django.db.models import Count, Exists, OuterRef, Q

from .models import (
    AnnotationReview,
    AnnotationReviewStatus,
    ProjectMembership,
    ProjectRole,
    ProjectWorkflowSettings,
    TaskAssignment,
)


class AnnotatorBlocked(Exception):
    """Raised when a member exists but cannot pull tasks (paused or capped)."""
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def get_workflow(project) -> ProjectWorkflowSettings:
    """Return (creating if missing) the workflow row for a project."""
    settings, _ = ProjectWorkflowSettings.objects.get_or_create(project=project)
    return settings


def user_role_in_project(user, project) -> Optional[str]:
    """Return the user's role in the project, or None if not a member."""
    membership = ProjectMembership.objects.filter(
        project=project, user=user
    ).first()
    return membership.role if membership else None


# ---------------------------------------------------------------------------
# Annotation queue
# ---------------------------------------------------------------------------

def next_task_for_annotation(user, project):
    """
    Return the next Task this user should annotate in this project, or None
    if no work is available.

    Raises AnnotatorBlocked if the user is paused or has hit max_annotations
    on this project — surfacing this distinctly from "no work" lets the
    UI tell annotators why their queue is empty.

    Algorithm:
      - Check membership; bail if user is paused or capped.
      - Filter to tasks in this project.
      - Exclude tasks the user has already annotated (no double dipping).
      - Exclude tasks that already have >= N distinct annotators where N =
        workflow.annotators_per_task.
      - If require_explicit_assignment, restrict to tasks the user is
        assigned to.
      - Order by oldest-pending-first (FIFO) so the queue drains evenly.
    """
    # Defer the import so this module doesn't blow up at import time if the
    # apps aren't ready (it's a sidecar — the host app's models load later).
    from tasks.models import Annotation, Task

    workflow = get_workflow(project)

    # 0. Membership / pause / cap check.
    membership = ProjectMembership.objects.filter(
        project=project, user=user
    ).first()
    if membership is not None:
        if membership.is_paused:
            raise AnnotatorBlocked(
                f"You are paused on this project: "
                f"{membership.paused_reason or 'no reason given'}"
            )
        if membership.max_annotations is not None:
            submitted = Annotation.objects.filter(
                task__project=project,
                completed_by=user,
                was_cancelled=False,
            ).count()
            if submitted >= membership.max_annotations:
                raise AnnotatorBlocked(
                    f"You have reached the annotation cap "
                    f"({membership.max_annotations}) for this project."
                )

    # 1. Base queryset: tasks belonging to this project.
    qs = Task.objects.filter(project=project)

    # 2. Exclude tasks this user has already annotated.
    qs = qs.exclude(
        annotations__completed_by=user,
        annotations__was_cancelled=False,
    )

    # 3. Apply overlap rule: count distinct submitted annotators per task,
    #    keep tasks where that count is below the target.
    qs = qs.annotate(
        n_annotators=Count(
            "annotations__completed_by",
            distinct=True,
            filter=Q(annotations__was_cancelled=False),
        )
    ).filter(n_annotators__lt=workflow.annotators_per_task)

    # 4. Explicit-assignment gate.
    if workflow.require_explicit_assignment:
        assignment_exists = TaskAssignment.objects.filter(
            task=OuterRef("pk"),
            user=user,
            role=ProjectRole.ANNOTATOR,
            completed_at__isnull=True,
        )
        qs = qs.filter(Exists(assignment_exists))

    # 5. FIFO order.
    return qs.order_by("id").first()


# ---------------------------------------------------------------------------
# Review queue
# ---------------------------------------------------------------------------

def next_annotation_for_review(user, project):
    """
    Return the next Annotation this user should review in this project,
    or None.

    Annotations qualify for review when:
      - they belong to a task in this project
      - they are not cancelled (skipped)
      - they have no AnnotationReview row, OR have one with status PENDING
        or FIX_REQUESTED
      - if block_self_review, the reviewer is not the original annotator
      - if require_explicit_assignment, the reviewer has a REVIEWER
        TaskAssignment row for this task
    """
    from tasks.models import Annotation

    workflow = get_workflow(project)

    qs = Annotation.objects.filter(
        task__project=project,
        was_cancelled=False,
    )

    # No review row yet, or status is pending/fix_requested.
    qs = qs.filter(
        Q(enterprise_review__isnull=True)
        | Q(enterprise_review__status__in=[
            AnnotationReviewStatus.PENDING,
            AnnotationReviewStatus.FIX_REQUESTED,
        ])
    )

    if workflow.block_self_review:
        qs = qs.exclude(completed_by=user)

    if workflow.require_explicit_assignment:
        assignment_exists = TaskAssignment.objects.filter(
            task=OuterRef("task_id"),
            user=user,
            role=ProjectRole.REVIEWER,
            completed_at__isnull=True,
        )
        qs = qs.filter(Exists(assignment_exists))

    # Newest-first so reviewers see the most recently submitted annotation
    # immediately after it is added, rather than having to drain older items first.
    return qs.order_by("-id").first()


# ---------------------------------------------------------------------------
# Project completion summary (for dashboards)
# ---------------------------------------------------------------------------

def project_progress(project) -> dict:
    """
    Return a small dict summarising annotation/review progress.

    Useful as a dashboard endpoint until you have time to build a real
    analytics layer.
    """
    from tasks.models import Annotation, Task

    workflow = get_workflow(project)
    total_tasks = Task.objects.filter(project=project).count()

    # Tasks that have hit the target annotator count.
    tasks_done = (
        Task.objects.filter(project=project)
        .annotate(
            n_annotators=Count(
                "annotations__completed_by",
                distinct=True,
                filter=Q(annotations__was_cancelled=False),
            )
        )
        .filter(n_annotators__gte=workflow.annotators_per_task)
        .count()
    )

    annotations_total = Annotation.objects.filter(
        task__project=project, was_cancelled=False
    ).count()

    reviews_pending = Annotation.objects.filter(
        task__project=project,
        was_cancelled=False,
    ).filter(
        Q(enterprise_review__isnull=True)
        | Q(enterprise_review__status=AnnotationReviewStatus.PENDING)
    ).count() if workflow.require_review else 0

    return {
        "total_tasks": total_tasks,
        "tasks_with_target_annotators": tasks_done,
        "annotations_submitted": annotations_total,
        "annotators_per_task_target": workflow.annotators_per_task,
        "review_required": workflow.require_review,
        "reviews_pending": reviews_pending,
    }
