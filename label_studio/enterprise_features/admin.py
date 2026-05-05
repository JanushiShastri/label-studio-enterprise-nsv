"""Register the new models in Django admin for emergency manual ops."""
from django.contrib import admin

from .models import (
    AnnotationReview,
    ProjectMembership,
    ProjectWorkflowSettings,
    TaskAssignment,
)


@admin.register(ProjectMembership)
class ProjectMembershipAdmin(admin.ModelAdmin):
    list_display = ("id", "project", "user", "role", "created_at")
    list_filter = ("role",)
    search_fields = ("user__email", "user__username", "project__title")
    raw_id_fields = ("project", "user", "created_by")


@admin.register(ProjectWorkflowSettings)
class ProjectWorkflowSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "project",
        "annotators_per_task",
        "require_explicit_assignment",
        "require_review",
        "block_self_review",
        "updated_at",
    )
    raw_id_fields = ("project",)


@admin.register(TaskAssignment)
class TaskAssignmentAdmin(admin.ModelAdmin):
    list_display = ("id", "task", "user", "role", "assigned_at", "completed_at")
    list_filter = ("role", "completed_at")
    raw_id_fields = ("task", "user", "assigned_by")


@admin.register(AnnotationReview)
class AnnotationReviewAdmin(admin.ModelAdmin):
    list_display = ("id", "annotation", "reviewer", "status", "updated_at")
    list_filter = ("status",)
    raw_id_fields = ("annotation", "reviewer")
