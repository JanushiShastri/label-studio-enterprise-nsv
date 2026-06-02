"""URL routing for the enterprise_features app."""
from django.urls import path

from . import views

urlpatterns = [
    # ----- Project membership -----
    path(
        "projects/<int:project_id>/members/",
        views.ProjectMembershipViewSet.as_view({
            "get": "list", "post": "create",
        }),
        name="enterprise-project-members",
    ),
    path(
        "projects/<int:project_id>/members/<int:pk>/",
        views.ProjectMembershipViewSet.as_view({
            "get": "retrieve",
            "delete": "destroy",
            "patch": "partial_update",
        }),
        name="enterprise-project-member-detail",
    ),
    path(
        "projects/<int:project_id>/members/<int:pk>/pause/",
        views.ProjectMembershipViewSet.as_view({"post": "pause"}),
        name="enterprise-project-member-pause",
    ),
    path(
        "projects/<int:project_id>/members/<int:pk>/unpause/",
        views.ProjectMembershipViewSet.as_view({"post": "unpause"}),
        name="enterprise-project-member-unpause",
    ),

    # ----- Workflow settings -----
    path(
        "projects/<int:project_id>/workflow/",
        views.ProjectWorkflowSettingsView.as_view(),
        name="enterprise-project-workflow",
    ),

    # ----- Assignments -----
    path(
        "projects/<int:project_id>/assignments/",
        views.TaskAssignmentViewSet.as_view({
            "get": "list", "post": "create",
        }),
        name="enterprise-assignments",
    ),
    path(
        "projects/<int:project_id>/assignments/bulk/",
        views.TaskAssignmentBulkCreateView.as_view(),
        name="enterprise-assignments-bulk",
    ),

    # ----- Queues -----
    path(
        "projects/<int:project_id>/next-task/",
        views.NextTaskView.as_view(),
        name="enterprise-next-task",
    ),
    path(
        "projects/<int:project_id>/next-review/",
        views.NextReviewView.as_view(),
        name="enterprise-next-review",
    ),

    # ----- Project metrics -----
    path(
        "projects/<int:project_id>/progress/",
        views.ProjectProgressView.as_view(),
        name="enterprise-project-progress",
    ),
    path(
        "projects/<int:project_id>/agreement/",
        views.ProjectAgreementView.as_view(),
        name="enterprise-project-agreement",
    ),

    # ----- Comments (project-scoped) -----
    path(
        "projects/<int:project_id>/comments/",
        views.CommentViewSet.as_view({"get": "list", "post": "create"}),
        name="enterprise-comments",
    ),
    path(
        "projects/<int:project_id>/comments/<int:pk>/",
        views.CommentViewSet.as_view({
            "get": "retrieve",
            "patch": "partial_update",
            "delete": "destroy",
        }),
        name="enterprise-comment-detail",
    ),
    path(
        "projects/<int:project_id>/comments/<int:pk>/mark-resolved/",
        views.CommentResolveView.as_view(),
        name="enterprise-comment-resolve",
    ),

    # ----- Audit log -----
    path(
        "projects/<int:project_id>/audit/",
        views.AuditEventListView.as_view(),
        name="enterprise-project-audit",
    ),
    path(
        "audit/",
        views.AuditEventListView.as_view(),
        name="enterprise-audit",
    ),

    # ----- Annotation review + history -----
    path(
        "annotations/<int:annotation_id>/review/",
        views.AnnotationReviewView.as_view(),
        name="enterprise-annotation-review",
    ),
    path(
        "annotations/<int:annotation_id>/history/",
        views.AnnotationHistoryView.as_view(),
        name="enterprise-annotation-history",
    ),

    # ----- Workspaces -----
    path(
        "workspaces/",
        views.WorkspaceViewSet.as_view({"get": "list", "post": "create"}),
        name="enterprise-workspaces",
    ),
    path(
        "workspaces/<int:pk>/",
        views.WorkspaceViewSet.as_view({
            "get": "retrieve",
            "patch": "partial_update",
            "delete": "destroy",
        }),
        name="enterprise-workspace-detail",
    ),
    path(
        "workspaces/<int:workspace_id>/members/",
        views.WorkspaceMembershipViewSet.as_view({
            "get": "list", "post": "create",
        }),
        name="enterprise-workspace-members",
    ),
    path(
        "workspaces/<int:workspace_id>/members/<int:pk>/",
        views.WorkspaceMembershipViewSet.as_view({
            "delete": "destroy", "patch": "partial_update",
        }),
        name="enterprise-workspace-member-detail",
    ),
    path(
        "workspaces/<int:workspace_id>/projects/",
        views.WorkspaceProjectsView.as_view(),
        name="enterprise-workspace-projects",
    ),
]
