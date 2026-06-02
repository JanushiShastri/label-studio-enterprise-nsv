"""URL routing for the dashboard SPA (HTML, not API)."""
from django.urls import path

from . import frontend_views

urlpatterns = [
    path(
        "dashboard/<int:project_id>/",
        frontend_views.dashboard_view,
        name="enterprise-dashboard",
    ),
    path(
        "manage/",
        frontend_views.manage_view,
        name="enterprise-manage",
    ),
]
