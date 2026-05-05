"""Initial migration for the enterprise_features app."""
from django.conf import settings as django_settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        # Migrate after the host apps so FKs resolve.
        ("projects", "0001_initial"),
        ("tasks", "0001_initial"),
        migrations.swappable_dependency(django_settings.AUTH_USER_MODEL),
    ]

    operations = [
        # ProjectWorkflowSettings (created first so we can refer to it)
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
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        # ProjectMembership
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
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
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
            options={
                "ordering": ["-created_at"],
                "unique_together": {("project", "user")},
            },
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
        # TaskAssignment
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
                        blank=True,
                        null=True,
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
            options={
                "ordering": ["-assigned_at"],
                "unique_together": {("task", "user", "role")},
            },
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
            index=models.Index(
                fields=["task", "role"], name="ent_assign_task_role_idx"
            ),
        ),
        # AnnotationReview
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
            index=models.Index(
                fields=["reviewer", "status"], name="ent_review_reviewer_status_idx"
            ),
        ),
    ]
