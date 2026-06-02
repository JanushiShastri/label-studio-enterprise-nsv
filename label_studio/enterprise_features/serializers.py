"""DRF serializers for the enterprise endpoints."""
from rest_framework import serializers

from .models import (
    AnnotationHistory,
    AnnotationReview,
    AuditEvent,
    Comment,
    ProjectMembership,
    ProjectRole,
    ProjectWorkflowSettings,
    TaskAssignment,
    Workspace,
    WorkspaceMembership,
    WorkspaceProject,
)


# ---------------------------------------------------------------------------
# Membership
# ---------------------------------------------------------------------------

class ProjectMembershipSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = ProjectMembership
        fields = [
            "id", "project", "user",
            "user_email", "user_username",
            "role",
            "is_paused", "paused_at", "paused_reason",
            "max_annotations",
            "created_at", "created_by",
        ]
        read_only_fields = [
            "id", "created_at", "created_by",
            "paused_at",  # set via pause()/unpause() actions, not direct write
        ]


class MemberPauseSerializer(serializers.Serializer):
    """For POST /members/<id>/pause/ and /unpause/ endpoints."""
    reason = serializers.CharField(required=False, allow_blank=True, default="")


# ---------------------------------------------------------------------------
# Workflow settings
# ---------------------------------------------------------------------------

class ProjectWorkflowSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectWorkflowSettings
        fields = [
            "project",
            "annotators_per_task",
            "require_explicit_assignment",
            "require_review",
            "block_self_review",
            "auto_pause_at_annotations",
            "updated_at",
        ]
        read_only_fields = ["project", "updated_at"]

    def validate_annotators_per_task(self, value):
        if value < 1:
            raise serializers.ValidationError("Must be >= 1.")
        if value > 50:
            raise serializers.ValidationError(
                "Refusing values > 50 — almost certainly a typo."
            )
        return value


# ---------------------------------------------------------------------------
# Assignments
# ---------------------------------------------------------------------------

class TaskAssignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskAssignment
        fields = [
            "id", "task", "user", "role",
            "assigned_at", "assigned_by", "completed_at",
        ]
        read_only_fields = ["id", "assigned_at", "assigned_by", "completed_at"]


class TaskAssignmentBulkCreateSerializer(serializers.Serializer):
    task_ids = serializers.ListField(
        child=serializers.IntegerField(), min_length=1, max_length=10000
    )
    user_ids = serializers.ListField(
        child=serializers.IntegerField(), min_length=1
    )
    role = serializers.ChoiceField(
        choices=ProjectRole.choices, default=ProjectRole.ANNOTATOR
    )


# ---------------------------------------------------------------------------
# Reviews
# ---------------------------------------------------------------------------

class AnnotationReviewSerializer(serializers.ModelSerializer):
    reviewer_username = serializers.CharField(
        source="reviewer.username", read_only=True
    )

    class Meta:
        model = AnnotationReview
        fields = [
            "id", "annotation",
            "reviewer", "reviewer_username",
            "status", "comment",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "reviewer", "created_at", "updated_at"]


# ---------------------------------------------------------------------------
# Workspaces
# ---------------------------------------------------------------------------

class WorkspaceSerializer(serializers.ModelSerializer):
    project_count = serializers.SerializerMethodField()

    class Meta:
        model = Workspace
        fields = [
            "id", "organization", "title", "description",
            "created_by", "created_at", "is_archived",
            "project_count",
        ]
        read_only_fields = ["id", "organization", "created_at", "created_by", "project_count"]

    def get_project_count(self, obj):
        return obj.workspace_projects.count()


class WorkspaceProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkspaceProject
        fields = ["id", "workspace", "project", "added_at"]
        read_only_fields = ["id", "added_at"]


class WorkspaceMembershipSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True)

    class Meta:
        model = WorkspaceMembership
        fields = [
            "id", "workspace", "user", "user_email",
            "can_create_projects", "is_admin", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


# ---------------------------------------------------------------------------
# Comments
# ---------------------------------------------------------------------------

class CommentSerializer(serializers.ModelSerializer):
    author_username = serializers.CharField(
        source="author.username", read_only=True
    )
    is_resolved = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = [
            "id", "project", "parent_kind", "parent_id",
            "author", "author_username", "body",
            "created_at", "updated_at",
            "resolved_at", "resolved_by", "is_resolved",
        ]
        read_only_fields = [
            "id", "author", "created_at", "updated_at",
            "resolved_at", "resolved_by", "is_resolved",
        ]

    def get_is_resolved(self, obj):
        return obj.resolved_at is not None


# ---------------------------------------------------------------------------
# Audit events
# ---------------------------------------------------------------------------

class AuditEventSerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(
        source="actor.username", read_only=True
    )

    class Meta:
        model = AuditEvent
        fields = [
            "id", "timestamp",
            "actor", "actor_username",
            "action", "target_kind", "target_id",
            "project", "payload", "ip_address",
        ]
        read_only_fields = fields  # entire model is immutable


# ---------------------------------------------------------------------------
# Annotation history
# ---------------------------------------------------------------------------

class AnnotationHistorySerializer(serializers.ModelSerializer):
    captured_by_username = serializers.CharField(
        source="captured_by.username", read_only=True
    )

    class Meta:
        model = AnnotationHistory
        fields = [
            "id", "annotation", "change_kind",
            "captured_at", "captured_by", "captured_by_username",
            "previous_result", "note",
        ]
        read_only_fields = fields
