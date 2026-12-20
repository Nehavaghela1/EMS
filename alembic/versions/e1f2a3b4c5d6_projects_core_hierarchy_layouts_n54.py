"""projects_core_hierarchy_layouts_n54

Revision ID: e1f2a3b4c5d6
Revises: d2a4f6b8c0e5
Create Date: 2026-12-20 16:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "e1f2a3b4c5d6"
down_revision: str | None = "d2a4f6b8c0e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "project_statuses",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("color", sa.String(length=20), nullable=False, server_default="#64748b"),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_retired", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_closed", sa.Boolean(), nullable=False, server_default="false"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "name", name="uq_project_statuses_company_name"),
    )
    op.create_index("ix_project_statuses_company_id", "project_statuses", ["company_id"])
    op.create_index(
        "idx_project_statuses_company_pos", "project_statuses", ["company_id", "position"]
    )
    enable_rls("project_statuses")

    op.create_table(
        "project_layouts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "fields_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "name", name="uq_project_layouts_company_name"),
    )
    op.create_index("ix_project_layouts_company_id", "project_layouts", ["company_id"])
    enable_rls("project_layouts")

    op.create_table(
        "project_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "default_visibility", sa.String(length=20), nullable=False, server_default="public"
        ),
        sa.Column("is_strict", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("layout_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "task_lists_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["layout_id"], ["project_layouts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "name", name="uq_project_templates_company_name"),
    )
    op.create_index("ix_project_templates_company_id", "project_templates", ["company_id"])
    enable_rls("project_templates")

    op.create_table(
        "task_lists",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_external", sa.Boolean(), nullable=False, server_default="false"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_task_lists_company_id", "task_lists", ["company_id"])
    op.create_index("ix_task_lists_project_id", "task_lists", ["project_id"])
    op.create_index("idx_task_lists_project_pos", "task_lists", ["project_id", "position"])
    enable_rls("task_lists")

    op.add_column(
        "projects",
        sa.Column("is_strict", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.add_column(
        "projects",
        sa.Column("visibility", sa.String(length=20), nullable=False, server_default="public"),
    )
    op.add_column(
        "projects",
        sa.Column("is_external", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.add_column(
        "projects",
        sa.Column("template_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "projects",
        sa.Column("layout_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "projects",
        sa.Column("group_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_projects_template_id",
        "projects",
        "project_templates",
        ["template_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_projects_layout_id",
        "projects",
        "project_layouts",
        ["layout_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column(
        "tasks",
        sa.Column("task_list_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "tasks",
        sa.Column("parent_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column("tasks", sa.Column("start_date", sa.Date(), nullable=True))
    op.add_column(
        "tasks",
        sa.Column("completion_pct", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "tasks",
        sa.Column("is_external", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.add_column(
        "tasks",
        sa.Column("status_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column("tasks", sa.Column("recurrence_rule", sa.String(length=255), nullable=True))
    op.add_column("tasks", sa.Column("recurrence_next_at", sa.Date(), nullable=True))
    op.add_column("tasks", sa.Column("reminder_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_tasks_task_list_id", "tasks", ["task_list_id"])
    op.create_index("ix_tasks_parent_id", "tasks", ["parent_id"])
    op.create_index("ix_tasks_status_id", "tasks", ["status_id"])
    op.create_foreign_key(
        "fk_tasks_task_list_id",
        "tasks",
        "task_lists",
        ["task_list_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_tasks_parent_id",
        "tasks",
        "tasks",
        ["parent_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_tasks_status_id",
        "tasks",
        "project_statuses",
        ["status_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_tasks_status_id", "tasks", type_="foreignkey")
    op.drop_constraint("fk_tasks_parent_id", "tasks", type_="foreignkey")
    op.drop_constraint("fk_tasks_task_list_id", "tasks", type_="foreignkey")
    op.drop_index("ix_tasks_status_id", table_name="tasks")
    op.drop_index("ix_tasks_parent_id", table_name="tasks")
    op.drop_index("ix_tasks_task_list_id", table_name="tasks")
    op.drop_column("tasks", "reminder_at")
    op.drop_column("tasks", "recurrence_next_at")
    op.drop_column("tasks", "recurrence_rule")
    op.drop_column("tasks", "status_id")
    op.drop_column("tasks", "is_external")
    op.drop_column("tasks", "completion_pct")
    op.drop_column("tasks", "start_date")
    op.drop_column("tasks", "parent_id")
    op.drop_column("tasks", "task_list_id")

    op.drop_constraint("fk_projects_layout_id", "projects", type_="foreignkey")
    op.drop_constraint("fk_projects_template_id", "projects", type_="foreignkey")
    op.drop_column("projects", "group_id")
    op.drop_column("projects", "layout_id")
    op.drop_column("projects", "template_id")
    op.drop_column("projects", "is_external")
    op.drop_column("projects", "visibility")
    op.drop_column("projects", "is_strict")

    op.drop_index("idx_task_lists_project_pos", table_name="task_lists")
    op.drop_index("ix_task_lists_project_id", table_name="task_lists")
    op.drop_index("ix_task_lists_company_id", table_name="task_lists")
    op.drop_table("task_lists")

    op.drop_index("ix_project_templates_company_id", table_name="project_templates")
    op.drop_table("project_templates")

    op.drop_index("ix_project_layouts_company_id", table_name="project_layouts")
    op.drop_table("project_layouts")

    op.drop_index("idx_project_statuses_company_pos", table_name="project_statuses")
    op.drop_index("ix_project_statuses_company_id", table_name="project_statuses")
    op.drop_table("project_statuses")
