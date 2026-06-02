"""
Frontend views.

These are the only HTML-returning views in the package — everything else
under enterprise_features is JSON REST. They serve the dashboard SPA and
its supporting assets.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render

from .models import ProjectMembership, ProjectRole
from .permissions import is_org_admin


@login_required
def dashboard_view(request, project_id):
    """
    Render the dashboard SPA for a single project.

    Access policy: must be an org admin OR have a ProjectMembership row
    for this project. Anyone with no relationship to the project gets
    a 403 — the dashboard would be empty for them anyway.
    """
    from projects.models import Project

    project = get_object_or_404(Project, pk=project_id)

    if not is_org_admin(request.user):
        if not ProjectMembership.objects.filter(
            project=project, user=request.user
        ).exists():
            return HttpResponseForbidden(
                "You're not a member of this project. Ask a manager to add you."
            )

    return render(request, "enterprise_features/dashboard.html", {
        "project": project,
        "project_id": project.id,
    })


@login_required
def manage_view(request):
    """
    Plain-HTML role management page for org admins.
    Lets an admin assign any user to any project with a chosen role,
    or remove an existing membership.
    """
    if not request.user.is_superuser:
        return HttpResponseForbidden("Only superusers can access this page.")

    from django.contrib.auth import get_user_model
    from projects.models import Project

    User = get_user_model()

    if request.method == "POST":
        user_id = request.POST.get("user_id")
        project_id = request.POST.get("project_id")
        role = request.POST.get("role")
        action = request.POST.get("action", "assign")

        try:
            target_user = User.objects.get(pk=user_id)
            project = Project.objects.get(pk=project_id)
        except (User.DoesNotExist, Project.DoesNotExist):
            messages.error(request, "Invalid user or project.")
            return redirect("enterprise-manage")

        if action == "remove":
            deleted, _ = ProjectMembership.objects.filter(
                user=target_user, project=project
            ).delete()
            if deleted:
                messages.success(
                    request,
                    f'Removed {target_user.email} from "{project.title}".',
                )
            else:
                messages.error(
                    request,
                    f'{target_user.email} has no membership in "{project.title}".',
                )
        else:
            if role not in ProjectRole.values:
                messages.error(request, f'Invalid role "{role}".')
                return redirect("enterprise-manage")

            membership, created = ProjectMembership.objects.update_or_create(
                user=target_user,
                project=project,
                defaults={"role": role, "created_by": request.user},
            )
            verb = "Added" if created else "Updated"
            messages.success(
                request,
                f'{verb} {target_user.email} as {role} on "{project.title}".',
            )

        return redirect("enterprise-manage")

    users = User.objects.filter(is_active=True).order_by("email")
    projects = Project.objects.order_by("title")
    memberships = (
        ProjectMembership.objects
        .select_related("user", "project")
        .order_by("project__title", "user__email")
    )

    return render(request, "enterprise_features/manage.html", {
        "users": users,
        "projects": projects,
        "memberships": memberships,
    })
