"""DRF serializers for the enterprise endpoints."""
from rest_framework import serializers

from .models import (
    AnnotationReview,
    AnnotationReviewStatus,
    ProjectMembership,
    ProjectRole,
    ProjectWorkflowSettings,
    TaskAssignment,
)


class ProjectMembershipSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = ProjectMembership
        fields = [
            "id",
            "project",
            "user",
            "user_email",
            "user_username",
            "role",
            "created_at",
            "created_by",
        ]
        read_only_fields = ["id", "created_at", "created_by"]


class ProjectWorkflowSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectWorkflowSettings
        fields = [
            "project",
            "annotators_per_task",
            "require_explicit_assignment",
            "require_review",
            "block_self_review",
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


class TaskAssignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskAssignment
        fields = [
            "id",
            "task",
            "user",
            "role",
            "assigned_at",
            "assigned_by",
            "completed_at",
        ]
        read_only_fields = ["id", "assigned_at", "assigned_by", "completed_at"]


class TaskAssignmentBulkCreateSerializer(serializers.Serializer):
    """Bulk-assign many tasks to one or more users at once."""
    task_ids = serializers.ListField(
        child=serializers.IntegerField(), min_length=1, max_length=10000
    )
    user_ids = serializers.ListField(
        child=serializers.IntegerField(), min_length=1
    )
    role = serializers.ChoiceField(
        choices=ProjectRole.choices, default=ProjectRole.ANNOTATOR
    )


class AnnotationReviewSerializer(serializers.ModelSerializer):
    reviewer_username = serializers.CharField(
        source="reviewer.username", read_only=True
    )

    class Meta:
        model = AnnotationReview
        fields = [
            "id",
            "annotation",
            "reviewer",
            "reviewer_username",
            "status",
            "comment",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "reviewer", "created_at", "updated_at"]
