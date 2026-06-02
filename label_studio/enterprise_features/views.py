"""
REST API endpoints exposed under /api/enterprise/.

See docs/API.md for the full list with curl examples.
"""
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from .agreement import compute_project_agreement
from .models import (
    AnnotationHistory,
    AnnotationReview,
    AuditAction,
    AuditEvent,
    Comment,
    CommentTarget,
    ProjectMembership,
    ProjectRole,
    ProjectWorkflowSettings,
    TaskAssignment,
    Workspace,
    WorkspaceMembership,
    WorkspaceProject,
)
from .permissions import (
    EnterpriseProjectAccessPermission,
    is_org_admin,
)
from .serializers import (
    AnnotationHistorySerializer,
    AnnotationReviewSerializer,
    AuditEventSerializer,
    CommentSerializer,
    MemberPauseSerializer,
    ProjectMembershipSerializer,
    ProjectWorkflowSettingsSerializer,
    TaskAssignmentBulkCreateSerializer,
    TaskAssignmentSerializer,
    WorkspaceMembershipSerializer,
    WorkspaceProjectSerializer,
    WorkspaceSerializer,
)
from .task_queue import (
    AnnotatorBlocked,
    next_annotation_for_review,
    next_task_for_annotation,
    project_progress,
)


def _get_project_or_404(pk):
    from projects.models import Project
    return get_object_or_404(Project, pk=pk)


def _is_manager(request, project) -> bool:
    if is_org_admin(request.user):
        return True
    return ProjectMembership.objects.filter(
        project=project, user=request.user, role=ProjectRole.MANAGER
    ).exists()


# ===========================================================================
# Membership
# ===========================================================================

class ProjectMembershipViewSet(viewsets.ModelViewSet):
    """List / create / delete project members + pause/unpause actions."""
    serializer_class = ProjectMembershipSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return ProjectMembership.objects.filter(
            project_id=self.kwargs.get("project_id")
        )

    def _check_manager(self, request, project):
        if not _is_manager(request, project):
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

    @action(detail=True, methods=["post"])
    def pause(self, request, project_id=None, pk=None):
        membership = self.get_object()
        self._check_manager(request, membership.project)
        ser = MemberPauseSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        membership.pause(reason=ser.validated_data.get("reason", ""))
        AuditEvent.objects.log(
            actor=request.user,
            action=AuditAction.MEMBER_PAUSED,
            target_kind="ProjectMembership",
            target_id=membership.pk,
            project=membership.project,
            payload={"reason": ser.validated_data.get("reason", "")},
        )
        return Response(ProjectMembershipSerializer(membership).data)

    @action(detail=True, methods=["post"])
    def unpause(self, request, project_id=None, pk=None):
        membership = self.get_object()
        self._check_manager(request, membership.project)
        membership.unpause()
        AuditEvent.objects.log(
            actor=request.user,
            action=AuditAction.MEMBER_UNPAUSED,
            target_kind="ProjectMembership",
            target_id=membership.pk,
            project=membership.project,
        )
        return Response(ProjectMembershipSerializer(membership).data)


# ===========================================================================
# Workflow settings
# ===========================================================================

class ProjectWorkflowSettingsView(APIView):
    permission_classes = [
        permissions.IsAuthenticated, EnterpriseProjectAccessPermission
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
        if not _is_manager(request, obj.project):
            return Response(
                {"detail": "Only managers can change workflow settings."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = ProjectWorkflowSettingsSerializer(
            obj, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        AuditEvent.objects.log(
            actor=request.user,
            action=AuditAction.WORKFLOW_UPDATED,
            target_kind="ProjectWorkflowSettings",
            target_id=obj.project_id,
            project=obj.project,
            payload=request.data,
        )
        return Response(serializer.data)


# ===========================================================================
# Assignments
# ===========================================================================

class TaskAssignmentViewSet(viewsets.ModelViewSet):
    serializer_class = TaskAssignmentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return TaskAssignment.objects.filter(
            task__project_id=self.kwargs["project_id"]
        )

    def perform_create(self, serializer):
        serializer.save(assigned_by=self.request.user)


class TaskAssignmentBulkCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, project_id):
        project = _get_project_or_404(project_id)
        if not _is_manager(request, project):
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
        created = TaskAssignment.objects.bulk_create(objs, ignore_conflicts=True)
        AuditEvent.objects.log(
            actor=request.user,
            action=AuditAction.ASSIGNMENT_CREATED,
            target_kind="TaskAssignment",
            project=project,
            payload={
                "n_tasks": len(valid_task_ids),
                "n_users": len(data["user_ids"]),
                "role": data["role"],
            },
        )
        return Response(
            {
                "requested": len(data["task_ids"]) * len(data["user_ids"]),
                "valid_tasks": len(valid_task_ids),
                "created_or_existed": len(created),
            },
            status=status.HTTP_201_CREATED,
        )


# ===========================================================================
# Queue endpoints
# ===========================================================================

class NextTaskView(APIView):
    permission_classes = [
        permissions.IsAuthenticated, EnterpriseProjectAccessPermission
    ]

    def get(self, request, project_id):
        project = _get_project_or_404(project_id)
        self.check_object_permissions(request, project)

        try:
            task = next_task_for_annotation(request.user, project)
        except AnnotatorBlocked as e:
            return Response(
                {"detail": e.reason, "blocked": True},
                status=status.HTTP_409_CONFLICT,
            )
        if task is None:
            return Response(
                {"detail": "No tasks available."},
                status=status.HTTP_204_NO_CONTENT,
            )
        return Response({"task_id": task.id})


class NextReviewView(APIView):
    permission_classes = [
        permissions.IsAuthenticated, EnterpriseProjectAccessPermission
    ]

    def get(self, request, project_id):
        project = _get_project_or_404(project_id)
        self.check_object_permissions(request, project)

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

        # Count total pending so the UI can show "X in queue".
        from django.db.models import Q as _Q
        from .models import AnnotationReviewStatus as _ARS
        from tasks.models import Annotation as _Ann
        pending_qs = _Ann.objects.filter(
            task__project=project,
            was_cancelled=False,
        ).filter(
            _Q(enterprise_review__isnull=True)
            | _Q(enterprise_review__status__in=[
                _ARS.PENDING, _ARS.FIX_REQUESTED,
            ])
        )
        from .models import ProjectWorkflowSettings as _WFS
        try:
            wf = project.enterprise_workflow
            if wf.block_self_review:
                pending_qs = pending_qs.exclude(completed_by=request.user)
        except _WFS.DoesNotExist:
            pass
        pending_count = pending_qs.count()

        return Response({
            "annotation_id": annotation.id,
            "task_id": annotation.task_id,
            "annotator_id": annotation.completed_by_id,
            "pending_count": pending_count,
        })


class ProjectProgressView(APIView):
    permission_classes = [
        permissions.IsAuthenticated, EnterpriseProjectAccessPermission
    ]

    def get(self, request, project_id):
        project = _get_project_or_404(project_id)
        self.check_object_permissions(request, project)
        return Response(project_progress(project))


class ProjectAgreementView(APIView):
    """Compute inter-rater agreement for this project."""
    permission_classes = [
        permissions.IsAuthenticated, EnterpriseProjectAccessPermission
    ]

    def get(self, request, project_id):
        project = _get_project_or_404(project_id)
        self.check_object_permissions(request, project)
        try:
            iou_threshold = float(request.query_params.get("iou_threshold", 0.5))
        except ValueError:
            iou_threshold = 0.5
        return Response(compute_project_agreement(project, iou_threshold))


# ===========================================================================
# Review submission
# ===========================================================================

class AnnotationReviewView(APIView):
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

        TaskAssignment.objects.filter(
            task=anno.task,
            user=request.user,
            role=ProjectRole.REVIEWER,
            completed_at__isnull=True,
        ).update(completed_at=timezone.now())

        AuditEvent.objects.log(
            actor=request.user,
            action=AuditAction.REVIEW_SUBMITTED,
            target_kind="Annotation",
            target_id=anno.pk,
            project=anno.task.project,
            payload={"status": review.status},
        )

        return Response(serializer.data)


# ===========================================================================
# Annotation history
# ===========================================================================

class AnnotationHistoryView(APIView):
    """Read-only timeline of an annotation's edits."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, annotation_id):
        from tasks.models import Annotation
        anno = get_object_or_404(Annotation, pk=annotation_id)

        # Permission gate via project membership.
        project = anno.task.project
        if not is_org_admin(request.user) and not ProjectMembership.objects.filter(
            project=project, user=request.user
        ).exists():
            return Response(
                {"detail": "Not a member of this project."},
                status=status.HTTP_403_FORBIDDEN,
            )

        qs = AnnotationHistory.objects.filter(annotation=anno).order_by("captured_at")
        return Response(AnnotationHistorySerializer(qs, many=True).data)


# ===========================================================================
# Workspaces
# ===========================================================================

class WorkspaceViewSet(viewsets.ModelViewSet):
    """Workspace CRUD scoped to the user's organization."""
    serializer_class = WorkspaceSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        org = getattr(self.request.user, "active_organization", None)
        qs = Workspace.objects.all()
        if org is not None:
            qs = qs.filter(organization=org)
        # Non-admins only see workspaces they're a member of.
        if not is_org_admin(self.request.user):
            qs = qs.filter(memberships__user=self.request.user).distinct()
        return qs

    def perform_create(self, serializer):
        org = getattr(self.request.user, "active_organization", None)
        ws = serializer.save(
            organization=org,
            created_by=self.request.user,
        )
        # Creator is automatically a workspace admin.
        WorkspaceMembership.objects.create(
            workspace=ws, user=self.request.user,
            is_admin=True, can_create_projects=True,
        )


class WorkspaceMembershipViewSet(viewsets.ModelViewSet):
    serializer_class = WorkspaceMembershipSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return WorkspaceMembership.objects.filter(
            workspace_id=self.kwargs["workspace_id"]
        )

    def create(self, request, *args, **kwargs):
        ws = get_object_or_404(Workspace, pk=self.kwargs["workspace_id"])
        if not _is_workspace_admin(request.user, ws):
            return Response(
                {"detail": "Workspace admin required."},
                status=status.HTTP_403_FORBIDDEN,
            )
        request.data["workspace"] = ws.id
        return super().create(request, *args, **kwargs)


class WorkspaceProjectsView(APIView):
    """Add a project to a workspace, or list workspace's projects."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, workspace_id):
        qs = WorkspaceProject.objects.filter(workspace_id=workspace_id)
        return Response(WorkspaceProjectSerializer(qs, many=True).data)

    def post(self, request, workspace_id):
        ws = get_object_or_404(Workspace, pk=workspace_id)
        if not _is_workspace_admin(request.user, ws):
            return Response(
                {"detail": "Workspace admin required."},
                status=status.HTTP_403_FORBIDDEN,
            )
        project_id = request.data.get("project")
        if not project_id:
            return Response(
                {"detail": "project (id) required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # Reassign — the OneToOne on `project` means a project belongs to
        # exactly one workspace; updating moves it.
        link, created = WorkspaceProject.objects.update_or_create(
            project_id=project_id,
            defaults={"workspace_id": workspace_id},
        )
        return Response(
            WorkspaceProjectSerializer(link).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


def _is_workspace_admin(user, workspace) -> bool:
    if is_org_admin(user):
        return True
    return WorkspaceMembership.objects.filter(
        workspace=workspace, user=user, is_admin=True
    ).exists()


# ===========================================================================
# Comments
# ===========================================================================

class CommentViewSet(viewsets.ModelViewSet):
    """
    Comments scoped to a project. URL is /projects/<pid>/comments/.
    Filter by parent_kind + parent_id with query params, e.g.:
        ?parent_kind=task&parent_id=123
    """
    serializer_class = CommentSerializer
    permission_classes = [
        permissions.IsAuthenticated, EnterpriseProjectAccessPermission
    ]

    def get_queryset(self):
        qs = Comment.objects.filter(project_id=self.kwargs["project_id"])
        kind = self.request.query_params.get("parent_kind")
        pid = self.request.query_params.get("parent_id")
        if kind:
            qs = qs.filter(parent_kind=kind)
        if pid:
            qs = qs.filter(parent_id=pid)
        return qs

    def create(self, request, *args, **kwargs):
        project = _get_project_or_404(self.kwargs["project_id"])
        self.check_object_permissions(request, project)
        request.data["project"] = project.id
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)

    # resolve is a standalone APIView (see CommentResolveView below) to avoid
    # DRF @action + manual URL-wiring 405 bug with session auth.


class CommentResolveView(APIView):
    """POST /api/enterprise/projects/<project_id>/comments/<pk>/mark-resolved/"""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, project_id, pk):
        comment = get_object_or_404(Comment, pk=pk, project_id=project_id)
        comment.resolve(by_user=request.user)
        return Response(CommentSerializer(comment).data)


# ===========================================================================
# Audit log query
# ===========================================================================

class AuditEventListView(APIView):
    """
    Read-only list of audit events. Supports filtering by:
      - project_id (path param if /projects/<pid>/audit/, else ?project=<id>)
      - actor=<user_id>
      - action=<action_string>
      - target_kind=<kind>
      - since=<iso8601>
    Paginated via ?limit=N&offset=M (default 100, max 1000).

    Only org admins can read across all projects; managers can read for
    projects they manage.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, project_id=None):
        qs = AuditEvent.objects.all().select_related("actor", "project")

        if project_id is not None:
            project = _get_project_or_404(project_id)
            # Any project member can read the audit log for accountability;
            # org admins always pass.
            is_member = (
                is_org_admin(request.user)
                or ProjectMembership.objects.filter(
                    project=project, user=request.user
                ).exists()
            )
            if not is_member:
                return Response(
                    {"detail": "Project membership required to view audit log."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            qs = qs.filter(project=project)
        else:
            if not is_org_admin(request.user):
                return Response(
                    {"detail": "Org admin required for cross-project audit view."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        # Apply filters.
        for param, field in [
            ("actor", "actor_id"),
            ("action", "action"),
            ("target_kind", "target_kind"),
        ]:
            val = request.query_params.get(param)
            if val:
                qs = qs.filter(**{field: val})

        since = request.query_params.get("since")
        if since:
            qs = qs.filter(timestamp__gte=since)

        try:
            limit = min(int(request.query_params.get("limit", 100)), 1000)
            offset = int(request.query_params.get("offset", 0))
        except ValueError:
            limit, offset = 100, 0

        total = qs.count()
        page = qs[offset:offset + limit]

        return Response({
            "total": total,
            "limit": limit,
            "offset": offset,
            "results": AuditEventSerializer(page, many=True).data,
        })
