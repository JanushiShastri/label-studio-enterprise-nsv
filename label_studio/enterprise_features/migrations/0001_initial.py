"""Initial migration for the enterprise_features app (full schema)."""
from django.conf import settings as django_settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("organizations", "0001_initial"),
        ("projects", "0001_initial"),
        ("tasks", "0001_initial"),
        migrations.swappable_dependency(django_settings.AUTH_USER_MODEL),
    ]

    operations = [
        # ------------------------------------------------------------------
        # ProjectWorkflowSettings
        # ------------------------------------------------------------------
        migrations.CreateModel(
            name="ProjectWorkflowSettings",
            fields=[
                (
                    "project",
                    models.OneToOneField(
                        primary_key=True,
                        serialize=False,
                        on_delete=models.deletion.CASCADE,
                        related_name="enterprise_workflow",
                        to="projects.project",
                    ),
                ),
                ("annotators_per_task", models.PositiveSmallIntegerField(default=1)),
                ("require_explicit_assignment", models.BooleanField(default=False)),
                ("require_review", models.BooleanField(default=False)),
                ("block_self_review", models.BooleanField(default=True)),
                ("auto_pause_at_annotations", models.PositiveIntegerField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        # ------------------------------------------------------------------
        # ProjectMembership
        # ------------------------------------------------------------------
        migrations.CreateModel(
            name="ProjectMembership",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                (
                    "role",
                    models.CharField(
                        choices=[
                            ("annotator", "Annotator"),
                            ("reviewer", "Reviewer"),
                            ("manager", "Manager"),
                        ],
                        default="annotator",
                        max_length=20,
                    ),
                ),
                ("is_paused", models.BooleanField(default=False)),
                ("paused_at", models.DateTimeField(blank=True, null=True)),
                ("paused_reason", models.TextField(blank=True)),
                ("max_annotations", models.PositiveIntegerField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True, null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="memberships_granted",
                        to=django_settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "project",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="enterprise_memberships",
                        to="projects.project",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="enterprise_project_memberships",
                        to=django_settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ["-created_at"], "unique_together": {("project", "user")}},
        ),
        migrations.AddIndex(
            model_name="projectmembership",
            index=models.Index(fields=["project", "user"], name="ent_member_proj_user_idx"),
        ),
        migrations.AddIndex(
            model_name="projectmembership",
            index=models.Index(fields=["project", "role"], name="ent_member_proj_role_idx"),
        ),
        migrations.AddIndex(
            model_name="projectmembership",
            index=models.Index(fields=["user", "role"], name="ent_member_user_role_idx"),
        ),
        migrations.AddIndex(
            model_name="projectmembership",
            index=models.Index(fields=["project", "is_paused"], name="ent_member_proj_pause_idx"),
        ),
        # ------------------------------------------------------------------
        # TaskAssignment
        # ------------------------------------------------------------------
        migrations.CreateModel(
            name="TaskAssignment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                (
                    "role",
                    models.CharField(
                        choices=[
                            ("annotator", "Annotator"),
                            ("reviewer", "Reviewer"),
                            ("manager", "Manager"),
                        ],
                        default="annotator",
                        max_length=20,
                    ),
                ),
                ("assigned_at", models.DateTimeField(auto_now_add=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                (
                    "assigned_by",
                    models.ForeignKey(
                        blank=True, null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="assignments_made",
                        to=django_settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "task",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="enterprise_assignments",
                        to="tasks.task",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="enterprise_assignments",
                        to=django_settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ["-assigned_at"], "unique_together": {("task", "user", "role")}},
        ),
        migrations.AddIndex(
            model_name="taskassignment",
            index=models.Index(
                fields=["user", "role", "completed_at"],
                name="ent_assign_user_role_done_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="taskassignment",
            index=models.Index(fields=["task", "role"], name="ent_assign_task_role_idx"),
        ),
        # ------------------------------------------------------------------
        # AnnotationReview
        # ------------------------------------------------------------------
        migrations.CreateModel(
            name="AnnotationReview",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "Pending review"),
                            ("accepted", "Accepted"),
                            ("rejected", "Rejected"),
                            ("fix_requested", "Fix requested"),
                        ],
                        default="pending",
                        max_length=20,
                    ),
                ),
                ("comment", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "annotation",
                    models.OneToOneField(
                        on_delete=models.deletion.CASCADE,
                        related_name="enterprise_review",
                        to="tasks.annotation",
                    ),
                ),
                (
                    "reviewer",
                    models.ForeignKey(
                        null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="reviews_authored",
                        to=django_settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ["-updated_at"]},
        ),
        migrations.AddIndex(
            model_name="annotationreview",
            index=models.Index(fields=["status"], name="ent_review_status_idx"),
        ),
        migrations.AddIndex(
            model_name="annotationreview",
            index=models.Index(fields=["reviewer", "status"], name="ent_review_rev_status_idx"),
        ),
        # ------------------------------------------------------------------
        # Workspace + WorkspaceProject + WorkspaceMembership
        # ------------------------------------------------------------------
        migrations.CreateModel(
            name="Workspace",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("title", models.CharField(max_length=255)),
                ("description", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("is_archived", models.BooleanField(default=False)),
                (
                    "created_by",
                    models.ForeignKey(
                        null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="workspaces_created",
                        to=django_settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "organization",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="enterprise_workspaces",
                        to="organizations.organization",
                    ),
                ),
            ],
            options={"ordering": ["title"]},
        ),
        migrations.AddIndex(
            model_name="workspace",
            index=models.Index(
                fields=["organization", "is_archived"],
                name="ent_ws_org_arch_idx",
            ),
        ),
        migrations.CreateModel(
            name="WorkspaceProject",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("added_at", models.DateTimeField(auto_now_add=True)),
                (
                    "project",
                    models.OneToOneField(
                        on_delete=models.deletion.CASCADE,
                        related_name="enterprise_workspace_link",
                        to="projects.project",
                    ),
                ),
                (
                    "workspace",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="workspace_projects",
                        to="enterprise_features.workspace",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="WorkspaceMembership",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("can_create_projects", models.BooleanField(default=False)),
                ("is_admin", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="workspace_memberships",
                        to=django_settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "workspace",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="memberships",
                        to="enterprise_features.workspace",
                    ),
                ),
            ],
            options={"unique_together": {("workspace", "user")}},
        ),
        migrations.AddIndex(
            model_name="workspacemembership",
            index=models.Index(fields=["user", "workspace"], name="ent_wsm_user_ws_idx"),
        ),
        # ------------------------------------------------------------------
        # Comment
        # ------------------------------------------------------------------
        migrations.CreateModel(
            name="Comment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                (
                    "parent_kind",
                    models.CharField(
                        choices=[("task", "Task"), ("annotation", "Annotation")],
                        max_length=20,
                    ),
                ),
                ("parent_id", models.BigIntegerField()),
                ("body", models.TextField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("resolved_at", models.DateTimeField(blank=True, null=True)),
                (
                    "author",
                    models.ForeignKey(
                        null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="comments_authored",
                        to=django_settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "project",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="enterprise_comments",
                        to="projects.project",
                    ),
                ),
                (
                    "resolved_by",
                    models.ForeignKey(
                        blank=True, null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="comments_resolved",
                        to=django_settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ["created_at"]},
        ),
        migrations.AddIndex(
            model_name="comment",
            index=models.Index(fields=["parent_kind", "parent_id"], name="ent_cmt_parent_idx"),
        ),
        migrations.AddIndex(
            model_name="comment",
            index=models.Index(fields=["project", "resolved_at"], name="ent_cmt_proj_resolved_idx"),
        ),
        migrations.AddIndex(
            model_name="comment",
            index=models.Index(fields=["author", "created_at"], name="ent_cmt_author_idx"),
        ),
        # ------------------------------------------------------------------
        # AuditEvent
        # ------------------------------------------------------------------
        migrations.CreateModel(
            name="AuditEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("timestamp", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("action", models.CharField(max_length=64)),
                ("target_kind", models.CharField(blank=True, max_length=64)),
                ("target_id", models.BigIntegerField(blank=True, null=True)),
                ("payload", models.JSONField(blank=True, default=dict)),
                ("ip_address", models.GenericIPAddressField(blank=True, null=True)),
                (
                    "actor",
                    models.ForeignKey(
                        blank=True, null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="audit_events",
                        to=django_settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "project",
                    models.ForeignKey(
                        blank=True, null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="audit_events",
                        to="projects.project",
                    ),
                ),
            ],
            options={"ordering": ["-timestamp"]},
        ),
        migrations.AddIndex(
            model_name="auditevent",
            index=models.Index(fields=["target_kind", "target_id"], name="ent_audit_target_idx"),
        ),
        migrations.AddIndex(
            model_name="auditevent",
            index=models.Index(fields=["project", "timestamp"], name="ent_audit_proj_ts_idx"),
        ),
        migrations.AddIndex(
            model_name="auditevent",
            index=models.Index(fields=["actor", "timestamp"], name="ent_audit_actor_ts_idx"),
        ),
        migrations.AddIndex(
            model_name="auditevent",
            index=models.Index(fields=["action", "timestamp"], name="ent_audit_action_ts_idx"),
        ),
        # ------------------------------------------------------------------
        # AnnotationHistory
        # ------------------------------------------------------------------
        migrations.CreateModel(
            name="AnnotationHistory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                (
                    "change_kind",
                    models.CharField(
                        choices=[
                            ("create", "Created"),
                            ("update", "Updated"),
                            ("review", "Review status changed"),
                        ],
                        max_length=20,
                    ),
                ),
                ("captured_at", models.DateTimeField(auto_now_add=True)),
                ("previous_result", models.JSONField(blank=True, default=list)),
                ("note", models.TextField(blank=True)),
                (
                    "annotation",
                    models.ForeignKey(
                        on_delete=models.deletion.CASCADE,
                        related_name="enterprise_history",
                        to="tasks.annotation",
                    ),
                ),
                (
                    "captured_by",
                    models.ForeignKey(
                        blank=True, null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="+",
                        to=django_settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ["captured_at"]},
        ),
        migrations.AddIndex(
            model_name="annotationhistory",
            index=models.Index(fields=["annotation", "captured_at"], name="ent_anhist_anno_ts_idx"),
        ),
    ]
