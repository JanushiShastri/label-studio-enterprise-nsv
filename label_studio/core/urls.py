"""This file and its contents are licensed under the Apache License 2.0. Please see the included NOTICE for copyright information and LICENSE for a copy of the license.

URL Configurations

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/2.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from core import views
from core.utils.static_serve import serve
from django.conf import settings
from django.conf.urls import include
from django.contrib import admin
from django.http import HttpResponseRedirect
from django.urls import path, re_path
from django.views.generic.base import RedirectView
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularJSONAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
    SpectacularYAMLAPIView,
)

urlpatterns = [
    re_path(r'^$', views.main, name='main'),
    re_path(r'^sw\.js$', views.static_file_with_host_resolver('js/sw.js', content_type='text/javascript')),
    re_path(
        r'^sw-fallback\.js$',
        views.static_file_with_host_resolver('js/sw-fallback.js', content_type='text/javascript'),
    ),
    re_path(r'^favicon\.ico$', RedirectView.as_view(url='/static/images/favicon.ico', permanent=True)),
    re_path(
        r'^label-studio-frontend/(?P<path>.*)$',
        serve,
        kwargs={'document_root': settings.EDITOR_ROOT, 'show_indexes': True},
    ),
    re_path(r'^dm/(?P<path>.*)$', serve, kwargs={'document_root': settings.DM_ROOT, 'show_indexes': True}),
    re_path(
        r'^react-app/(?P<path>.*)$',
        serve,
        kwargs={
            'document_root': settings.REACT_APP_ROOT,
            'show_indexes': True,
            'manifest_asset_prefix': 'react-app',
        },
    ),
    re_path(r'^static/(?P<path>.*)$', serve, kwargs={'document_root': settings.STATIC_ROOT, 'show_indexes': True}),
    re_path(r'^', include('organizations.urls')),
    re_path(r'^', include('projects.urls')),
    re_path(r'^', include('data_import.urls')),
    re_path(r'^', include('data_manager.urls')),
    re_path(r'^', include('data_export.urls')),
    re_path(r'^', include('users.urls')),
    re_path(r'^', include('tasks.urls')),
    re_path(r'^', include('io_storages.urls')),
    re_path(r'^', include('ml.urls')),
    re_path(r'^', include('webhooks.urls')),
    re_path(r'^', include('labels_manager.urls')),
    re_path(r'^', include('fsm.urls')),
    re_path(r'version/', views.version_page, name='version'),  # html page
    re_path(r'api/version/', views.version_page, name='api-version'),  # json response
    re_path(r'health/', views.health, name='health'),
    re_path(r'metrics/', views.metrics, name='metrics'),
    re_path(r'trigger500/', views.TriggerAPIError.as_view(), name='metrics'),
    re_path(r'samples/time-series.csv', views.samples_time_series, name='static_time_series'),
    re_path(r'samples/paragraphs.json', views.samples_paragraphs, name='samples_paragraphs'),
    # Legacy swagger URLs redirect to new drf-spectacular URLs
    re_path(r'^swagger\.json$', lambda request: HttpResponseRedirect('/docs/api/schema/json/'), name='schema-json'),
    re_path(r'^swagger\.yaml$', lambda request: HttpResponseRedirect('/docs/api/schema/yaml/'), name='schema-yaml'),
    re_path(
        r'^swagger/$', lambda request: HttpResponseRedirect('/docs/api/schema/swagger-ui/'), name='schema-swagger-ui'
    ),
    # Again for legacy reasons, docs/api?format=openapi redirects to docs/api/schema/json/
    path(
        'docs/api/',
        lambda request: (
            HttpResponseRedirect('/docs/api/schema/json/')
            if request.GET.get('format') == 'openapi'
            else HttpResponseRedirect('/docs/api/schema/redoc/')
        ),
        name='docs-api',
    ),
    path(
        'docs/',
        RedirectView.as_view(url='/static/docs/public/guide/introduction.html', permanent=False),
        name='docs-redirect',
    ),
    path('admin/', admin.site.urls),
    path('django-rq/', include('django_rq.urls')),
    path('feature-flags/', views.feature_flags, name='feature_flags'),
    path('heidi-tips/', views.heidi_tips, name='heidi_tips'),
    path('__lsa/', views.collect_metrics, name='collect_metrics'),
    re_path(r'^api-auth/', include('rest_framework.urls', namespace='rest_framework')),
    re_path(r'^', include('jwt_auth.urls')),
    re_path(r'^', include('session_policy.urls')),
    path('docs/api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('docs/api/schema/swagger-ui/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('docs/api/schema/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
    path('docs/api/schema/json/', SpectacularJSONAPIView.as_view(), name='schema-json'),
    path('docs/api/schema/yaml/', SpectacularYAMLAPIView.as_view(), name='schema-yaml'),
]

if settings.DEBUG:
    try:
        import debug_toolbar

        urlpatterns = [path('__debug__/', include(debug_toolbar.urls))] + urlpatterns
    except ImportError:
        pass

# --- enterprise_features patch: do not edit by hand ---
from django.urls import include as _ent_include, path as _ent_path
from rest_framework.response import Response as _EntResponse
from rest_framework.views import APIView as _EntAPIView
from rest_framework.permissions import IsAuthenticated as _EntIsAuthenticated


def _comment_to_frontend(c):
    """Translate our Comment model to the shape the OSS labeling UI expects."""
    from enterprise_features.models import CommentTarget
    return {
        'id': c.id,
        'text': c.body,
        'annotation': c.parent_id if c.parent_kind == CommentTarget.ANNOTATION else None,
        'task': c.parent_id if c.parent_kind == CommentTarget.TASK else None,
        'project': c.project_id,
        'created_by': {
            'id': c.author_id,
            'email': getattr(c.author, 'email', ''),
            'first_name': getattr(c.author, 'first_name', ''),
            'last_name': getattr(c.author, 'last_name', ''),
        } if c.author_id else None,
        'created_at': c.created_at.isoformat() if c.created_at else None,
        'updated_at': c.updated_at.isoformat() if c.updated_at else None,
        'resolved': c.resolved_at is not None,
        'is_resolved': c.resolved_at is not None,
        'resolved_by': c.resolved_by_id,
    }


class _CommentsListAPI(_EntAPIView):
    """
    GET  /api/comments/?annotation=<id>&project=<id>  — list comments
    POST /api/comments/?project=<id>                  — create comment
    """
    permission_classes = [_EntIsAuthenticated]

    def get(self, request):
        from enterprise_features.models import Comment, CommentTarget
        annotation_id = request.query_params.get('annotation')
        task_id = request.query_params.get('task')
        project_id = request.query_params.get('project')
        qs = Comment.objects.select_related('author', 'resolved_by')
        if project_id:
            qs = qs.filter(project_id=project_id)
        if annotation_id:
            qs = qs.filter(parent_kind=CommentTarget.ANNOTATION, parent_id=annotation_id)
        elif task_id:
            qs = qs.filter(parent_kind=CommentTarget.TASK, parent_id=task_id)
        return _EntResponse([_comment_to_frontend(c) for c in qs])

    def post(self, request):
        from enterprise_features.models import Comment, CommentTarget
        annotation_id = request.data.get('annotation')
        task_id = request.data.get('task')
        text = request.data.get('text', '').strip()
        project_id = request.data.get('project') or request.query_params.get('project')
        if not text:
            return _EntResponse({'text': ['This field may not be blank.']}, status=400)
        if annotation_id:
            parent_kind, parent_id = CommentTarget.ANNOTATION, annotation_id
        elif task_id:
            parent_kind, parent_id = CommentTarget.TASK, task_id
        else:
            return _EntResponse({'error': 'annotation or task is required'}, status=400)
        comment = Comment.objects.create(
            project_id=project_id,
            parent_kind=parent_kind,
            parent_id=parent_id,
            author=request.user,
            body=text,
        )
        comment.refresh_from_db()
        return _EntResponse(_comment_to_frontend(comment), status=201)


class _CommentDetailAPI(_EntAPIView):
    """
    PATCH  /api/comments/<pk>/  — update text
    DELETE /api/comments/<pk>/  — delete
    """
    permission_classes = [_EntIsAuthenticated]

    def _get_comment(self, pk, user):
        from enterprise_features.models import Comment
        from django.shortcuts import get_object_or_404
        comment = get_object_or_404(Comment, pk=pk)
        if not user.is_superuser and comment.author_id != user.pk:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('You can only edit your own comments.')
        return comment

    def patch(self, request, pk):
        comment = self._get_comment(pk, request.user)
        text = request.data.get('text')
        if text is not None:
            comment.body = text.strip()
            comment.save(update_fields=['body', 'updated_at'])
        return _EntResponse(_comment_to_frontend(comment))

    def delete(self, request, pk):
        comment = self._get_comment(pk, request.user)
        comment.delete()
        return _EntResponse(status=204)


urlpatterns += [
    _ent_path("api/enterprise/", _ent_include("enterprise_features.urls")),
    _ent_path("enterprise/", _ent_include("enterprise_features.frontend_urls")),
    _ent_path("api/comments/", _CommentsListAPI.as_view(), name="comments-list"),
    _ent_path("api/comments/<int:pk>/", _CommentDetailAPI.as_view(), name="comments-detail"),
]
# --- end enterprise_features patch ---
