"""
Permission classes you can plug into the existing OSS viewsets to gate
access by project membership.

Wire-up: in label_studio/projects/api.py (and tasks/api.py, etc.), append
EnterpriseProjectAccessPermission to the existing permission_classes
tuple. Because DRF ANDs permission classes, this only adds a gate — it
never relaxes the existing checks.

Example:
    from enterprise_features.permissions import (
        EnterpriseProjectAccessPermission,
    )

    class ProjectAPI(...):
        permission_classes = (
            *original_permission_classes,
            EnterpriseProjectAccessPermission,
        )
"""
from rest_framework import permissions

from .models import ProjectMembership, ProjectRole


def is_org_admin(user) -> bool:
    """
    Org-wide admins bypass project-membership checks. Adjust this function
    to match how your org defines admin (Label Studio uses
    Organization.created_by + organization-active-member flag; for OSS
    superuser is a safe default).
    """
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    # Optional org-owner check (defensive — only runs if these attrs exist):
    org = getattr(user, "active_organization", None)
    if org is not None and getattr(org, "created_by_id", None) == user.id:
        return True
    return False


class EnterpriseProjectAccessPermission(permissions.BasePermission):
    """
    Allow access to a Project (or anything that hangs off a Project) only
    if the requesting user has a ProjectMembership row, OR is an org admin.

    Works for any view whose `get_object()` returns a Project, Task,
    Annotation, or any object with a `.project` attribute.
    """
    message = "You are not a member of this project."

    def has_object_permission(self, request, view, obj):
        if is_org_admin(request.user):
            return True

        project = _resolve_project(obj)
        if project is None:
            # If we can't determine a project, fall through to other
            # permission classes — don't accidentally lock things out.
            return True

        return ProjectMembership.objects.filter(
            project=project, user=request.user
        ).exists()


class EnterpriseRoleRequiredPermission(permissions.BasePermission):
    """
    Stricter than the above — requires a specific role. Useful on
    review-only endpoints.

    Usage:
        class ReviewSubmitView(...):
            permission_classes = [
                IsAuthenticated,
                EnterpriseRoleRequiredPermission.with_role(ProjectRole.REVIEWER),
            ]
    """
    required_role: str = ProjectRole.ANNOTATOR
    message = "Your role in this project does not permit this action."

    @classmethod
    def with_role(cls, role: str):
        # Returns a subclass with required_role bound; this is the shape
        # DRF expects (a class, not an instance).
        return type(
            f"{cls.__name__}_{role}",
            (cls,),
            {"required_role": role},
        )

    def has_object_permission(self, request, view, obj):
        if is_org_admin(request.user):
            return True

        project = _resolve_project(obj)
        if project is None:
            return True

        membership = ProjectMembership.objects.filter(
            project=project, user=request.user
        ).first()
        if membership is None:
            return False

        # Manager implies all role privileges below it.
        if membership.role == ProjectRole.MANAGER:
            return True
        return membership.role == self.required_role


def _resolve_project(obj):
    """Walk common attribute paths to find the Project an object belongs to."""
    # Object IS a project.
    if hasattr(obj, "_meta") and obj._meta.label_lower == "projects.project":
        return obj
    # Direct .project FK (Task, etc.).
    if hasattr(obj, "project"):
        return obj.project
    # Annotation -> Task -> Project.
    if hasattr(obj, "task") and hasattr(obj.task, "project"):
        return obj.task.project
    return None
