"""Register the new models in Django admin for emergency manual ops."""
from django.contrib import admin

from .models import (
    AnnotationHistory,
    AnnotationReview,
    AuditEvent,
    Comment,
    ProjectMembership,
    ProjectWorkflowSettings,
    TaskAssignment,
    Workspace,
    WorkspaceMembership,
    WorkspaceProject,
)


@admin.register(ProjectMembership)
class ProjectMembershipAdmin(admin.ModelAdmin):
    list_display = (
        "id", "project", "user", "role",
        "is_paused", "max_annotations", "created_at",
    )
    list_filter = ("role", "is_paused")
    search_fields = ("user__email", "user__username", "project__title")
    raw_id_fields = ("project", "user", "created_by")
    actions = ["pause_action", "unpause_action"]

    def pause_action(self, request, queryset):
        for m in queryset:
            m.pause(reason="Paused via admin")
        self.message_user(request, f"Paused {queryset.count()} members.")
    pause_action.short_description = "Pause selected memberships"

    def unpause_action(self, request, queryset):
        for m in queryset:
            m.unpause()
        self.message_user(request, f"Unpaused {queryset.count()} members.")
    unpause_action.short_description = "Unpause selected memberships"


@admin.register(ProjectWorkflowSettings)
class ProjectWorkflowSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "project",
        "annotators_per_task",
        "require_explicit_assignment",
        "require_review",
        "block_self_review",
        "auto_pause_at_annotations",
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


@admin.register(Workspace)
class WorkspaceAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "organization", "is_archived", "created_at")
    list_filter = ("is_archived",)
    search_fields = ("title",)
    raw_id_fields = ("organization", "created_by")


@admin.register(WorkspaceProject)
class WorkspaceProjectAdmin(admin.ModelAdmin):
    list_display = ("id", "workspace", "project", "added_at")
    raw_id_fields = ("workspace", "project")


@admin.register(WorkspaceMembership)
class WorkspaceMembershipAdmin(admin.ModelAdmin):
    list_display = (
        "id", "workspace", "user", "is_admin", "can_create_projects", "created_at"
    )
    list_filter = ("is_admin", "can_create_projects")
    raw_id_fields = ("workspace", "user")


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = (
        "id", "project", "parent_kind", "parent_id",
        "author", "created_at", "resolved_at",
    )
    list_filter = ("parent_kind",)
    search_fields = ("body", "author__username")
    raw_id_fields = ("project", "author", "resolved_by")


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    """Read-only — AuditEvent is append-only at the model layer."""
    list_display = (
        "id", "timestamp", "actor", "action",
        "target_kind", "target_id", "project",
    )
    list_filter = ("action", "target_kind")
    search_fields = ("actor__username", "action")
    raw_id_fields = ("actor", "project")
    readonly_fields = (
        "timestamp", "actor", "action", "target_kind", "target_id",
        "project", "payload", "ip_address",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AnnotationHistory)
class AnnotationHistoryAdmin(admin.ModelAdmin):
    list_display = (
        "id", "annotation", "change_kind", "captured_by", "captured_at"
    )
    list_filter = ("change_kind",)
    raw_id_fields = ("annotation", "captured_by")
    readonly_fields = (
        "annotation", "change_kind", "captured_at",
        "captured_by", "previous_result", "note",
    )
