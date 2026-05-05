"""URL routing for the enterprise_features app."""
from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

# DRF router for the ViewSets that need full CRUD.
router = SimpleRouter()

# We don't auto-register here because the URLs are project-scoped; we
# register them as path() entries below for cleaner /projects/<pid>/...
# nesting.

urlpatterns = [
    # Members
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
            "get": "retrieve", "delete": "destroy", "patch": "partial_update",
        }),
        name="enterprise-project-member-detail",
    ),

    # Workflow settings
    path(
        "projects/<int:project_id>/workflow/",
        views.ProjectWorkflowSettingsView.as_view(),
        name="enterprise-project-workflow",
    ),

    # Assignments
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

    # Queue endpoints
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
    path(
        "projects/<int:project_id>/progress/",
        views.ProjectProgressView.as_view(),
        name="enterprise-project-progress",
    ),

    # Review submission
    path(
        "annotations/<int:annotation_id>/review/",
        views.AnnotationReviewView.as_view(),
        name="enterprise-annotation-review",
    ),
]
