"""
REST API endpoints exposed under /api/enterprise/.

Endpoints (full URL paths set in urls.py):

  /api/enterprise/projects/<pid>/members/           CRUD project members
  /api/enterprise/projects/<pid>/workflow/          GET/PATCH workflow settings
  /api/enterprise/projects/<pid>/assignments/       bulk-create + list
  /api/enterprise/projects/<pid>/next-task/         next annotation task
  /api/enterprise/projects/<pid>/next-review/       next review item
  /api/enterprise/projects/<pid>/progress/          dashboard summary
  /api/enterprise/annotations/<aid>/review/         GET/POST review verdict

These endpoints are gated by EnterpriseProjectAccessPermission so
non-members get a clean 403 instead of a confusing empty list.
"""
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    AnnotationReview,
    ProjectMembership,
    ProjectRole,
    ProjectWorkflowSettings,
    TaskAssignment,
)
from .permissions import (
    EnterpriseProjectAccessPermission,
    EnterpriseRoleRequiredPermission,
    is_org_admin,
)
from .serializers import (
    AnnotationReviewSerializer,
    ProjectMembershipSerializer,
    ProjectWorkflowSettingsSerializer,
    TaskAssignmentBulkCreateSerializer,
    TaskAssignmentSerializer,
)
from .task_queue import (
    next_annotation_for_review,
    next_task_for_annotation,
    project_progress,
)


def _get_project_or_404(pk):
    """Lookup helper that defers the host-app import."""
    from projects.models import Project

    return get_object_or_404(Project, pk=pk)


# ---------------------------------------------------------------------------
# Membership
# ---------------------------------------------------------------------------

class ProjectMembershipViewSet(viewsets.ModelViewSet):
    """List / create / delete project members.

    Only managers (or org admins) can mutate; members can list.
    """
    serializer_class = ProjectMembershipSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        project_id = self.kwargs.get("project_id")
        return ProjectMembership.objects.filter(project_id=project_id)

    def _check_manager(self, request, project):
        if is_org_admin(request.user):
            return
        is_manager = ProjectMembership.objects.filter(
            project=project,
            user=request.user,
            role=ProjectRole.MANAGER,
        ).exists()
        if not is_manager:
            self.permission_denied(
                request, message="Only project managers can change members."
            )

    def create(self, request, *args, **kwargs):
        project = _get_project_or_404(self.kwargs["project_id"])
        self._check_manager(request, project)
        request.data["project"] = project.id
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def destroy(self, request, *args, **kwargs):
        membership = self.get_object()
        self._check_manager(request, membership.project)
        return super().destroy(request, *args, **kwargs)


# ---------------------------------------------------------------------------
# Workflow settings
# ---------------------------------------------------------------------------

class ProjectWorkflowSettingsView(APIView):
    """GET or PATCH the per-project workflow settings."""
    permission_classes = [
        permissions.IsAuthenticated,
        EnterpriseProjectAccessPermission,
    ]

    def _get_object(self, project_id):
        project = _get_project_or_404(project_id)
        self.check_object_permissions(self.request, project)
        settings_obj, _ = ProjectWorkflowSettings.objects.get_or_create(
            project=project
        )
        return settings_obj

    def get(self, request, project_id):
        return Response(
            ProjectWorkflowSettingsSerializer(self._get_object(project_id)).data
        )

    def patch(self, request, project_id):
        obj = self._get_object(project_id)
        # Only managers / admins should mutate.
        if not is_org_admin(request.user):
            is_manager = ProjectMembership.objects.filter(
                project=obj.project,
                user=request.user,
                role=ProjectRole.MANAGER,
            ).exists()
            if not is_manager:
                return Response(
                    {"detail": "Only managers can change workflow settings."},
                    status=status.HTTP_403_FORBIDDEN,
                )
        serializer = ProjectWorkflowSettingsSerializer(
            obj, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


# ---------------------------------------------------------------------------
# Assignments
# ---------------------------------------------------------------------------

class TaskAssignmentViewSet(viewsets.ModelViewSet):
    """List + create individual assignments."""
    serializer_class = TaskAssignmentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        project_id = self.kwargs["project_id"]
        return TaskAssignment.objects.filter(task__project_id=project_id)

    def perform_create(self, serializer):
        serializer.save(assigned_by=self.request.user)


class TaskAssignmentBulkCreateView(APIView):
    """Assign N tasks to M users in one call. Cartesian product."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, project_id):
        project = _get_project_or_404(project_id)
        if not is_org_admin(request.user):
            is_manager = ProjectMembership.objects.filter(
                project=project,
                user=request.user,
                role=ProjectRole.MANAGER,
            ).exists()
            if not is_manager:
                return Response(
                    {"detail": "Only managers may bulk-assign."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        serializer = TaskAssignmentBulkCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        from tasks.models import Task

        valid_task_ids = list(
            Task.objects.filter(
                pk__in=data["task_ids"], project=project
            ).values_list("pk", flat=True)
        )

        objs = [
            TaskAssignment(
                task_id=tid,
                user_id=uid,
                role=data["role"],
                assigned_by=request.user,
            )
            for tid in valid_task_ids
            for uid in data["user_ids"]
        ]
        # ignore_conflicts so re-running the same bulk-assign is idempotent.
        created = TaskAssignment.objects.bulk_create(
            objs, ignore_conflicts=True
        )
        return Response(
            {
                "requested": len(data["task_ids"]) * len(data["user_ids"]),
                "valid_tasks": len(valid_task_ids),
                "created_or_existed": len(created),
            },
            status=status.HTTP_201_CREATED,
        )


# ---------------------------------------------------------------------------
# Queue endpoints
# ---------------------------------------------------------------------------

class NextTaskView(APIView):
    permission_classes = [
        permissions.IsAuthenticated,
        EnterpriseProjectAccessPermission,
    ]

    def get(self, request, project_id):
        project = _get_project_or_404(project_id)
        self.check_object_permissions(request, project)

        task = next_task_for_annotation(request.user, project)
        if task is None:
            return Response(
                {"detail": "No tasks available."},
                status=status.HTTP_204_NO_CONTENT,
            )
        # We keep the response deliberately small — the existing
        # /api/tasks/<id>/ endpoint already handles full task hydration.
        return Response({"task_id": task.id})


class NextReviewView(APIView):
    permission_classes = [
        permissions.IsAuthenticated,
        EnterpriseProjectAccessPermission,
    ]

    def get(self, request, project_id):
        project = _get_project_or_404(project_id)
        self.check_object_permissions(request, project)

        # Reviewer role required.
        if not is_org_admin(request.user):
            membership = ProjectMembership.objects.filter(
                project=project, user=request.user
            ).first()
            if membership is None or membership.role not in (
                ProjectRole.REVIEWER, ProjectRole.MANAGER
            ):
                return Response(
                    {"detail": "Reviewer role required."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        annotation = next_annotation_for_review(request.user, project)
        if annotation is None:
            return Response(
                {"detail": "No annotations awaiting review."},
                status=status.HTTP_204_NO_CONTENT,
            )
        return Response(
            {
                "annotation_id": annotation.id,
                "task_id": annotation.task_id,
                "annotator_id": annotation.completed_by_id,
            }
        )


class ProjectProgressView(APIView):
    permission_classes = [
        permissions.IsAuthenticated,
        EnterpriseProjectAccessPermission,
    ]

    def get(self, request, project_id):
        project = _get_project_or_404(project_id)
        self.check_object_permissions(request, project)
        return Response(project_progress(project))


# ---------------------------------------------------------------------------
# Review submission
# ---------------------------------------------------------------------------

class AnnotationReviewView(APIView):
    """
    GET or POST a review verdict on a specific annotation.

    POST body: { "status": "accepted" | "rejected" | "fix_requested",
                  "comment": "optional text" }
    """
    permission_classes = [permissions.IsAuthenticated]

    def _annotation(self, annotation_id):
        from tasks.models import Annotation
        return get_object_or_404(Annotation, pk=annotation_id)

    def get(self, request, annotation_id):
        anno = self._annotation(annotation_id)
        try:
            review = anno.enterprise_review
        except AnnotationReview.DoesNotExist:
            return Response({"status": "no_review_yet"})
        return Response(AnnotationReviewSerializer(review).data)

    def post(self, request, annotation_id):
        anno = self._annotation(annotation_id)

        # Reviewer role check.
        if not is_org_admin(request.user):
            membership = ProjectMembership.objects.filter(
                project=anno.task.project, user=request.user
            ).first()
            if membership is None or membership.role not in (
                ProjectRole.REVIEWER, ProjectRole.MANAGER
            ):
                return Response(
                    {"detail": "Reviewer role required."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        review, _ = AnnotationReview.objects.get_or_create(annotation=anno)
        serializer = AnnotationReviewSerializer(
            review, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save(reviewer=request.user)

        # Mark the matching reviewer assignment done.
        TaskAssignment.objects.filter(
            task=anno.task,
            user=request.user,
            role=ProjectRole.REVIEWER,
            completed_at__isnull=True,
        ).update(completed_at=timezone.now())

        return Response(serializer.data)
