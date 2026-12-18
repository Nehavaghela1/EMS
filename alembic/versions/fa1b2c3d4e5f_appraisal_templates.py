"""appraisal templates and multi-rater tables

Revision ID: fa1b2c3d4e5f
Revises: a7d4e2c9b1f3
Create Date: 2026-12-16 22:20:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "fa1b2c3d4e5f"
down_revision: str | Sequence[str] | None = "a7d4e2c9b1f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enable_rls(table_name: str) -> None:
    op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY tenant_isolation_{table_name} ON {table_name}
        USING (
            current_setting('app.is_platform_admin', true) = 'true'
            OR company_id = NULLIF(current_setting('app.current_company_id', true), '')::uuid
        )
        WITH CHECK (
            current_setting('app.is_platform_admin', true) = 'true'
            OR company_id = NULLIF(current_setting('app.current_company_id', true), '')::uuid
        )
        """
    )


def _base_cols() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "appraisal_templates",
        *_base_cols(),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("includes_self_review", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("includes_multi_rater", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("includes_manager_review", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("includes_normalization", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("multi_rater_selected_by", sa.String(length=30), nullable=False, server_default="employee_or_manager"),
        sa.Column("multi_rater_min", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("multi_rater_max", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("multi_rater_add_reportees_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("multi_rater_can_view_self_appraisal", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("rating_type", sa.String(length=30), nullable=True),
        sa.Column("rating_decimal_places", sa.Integer(), nullable=True),
        sa.Column("rating_allow_na", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("restrict_editing_final_rating", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("weights_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("normalization_distribution", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("publish_mode", sa.String(length=20), nullable=False, server_default="manual"),
        sa.Column("publish_outcomes", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("allow_employee_feedback", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.UniqueConstraint("company_id", "name", name="uq_appraisal_templates_company_name"),
    )
    _enable_rls("appraisal_templates")

    op.create_table(
        "appraisal_template_sections",
        *_base_cols(),
        sa.Column(
            "template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("appraisal_templates.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("review_type", sa.String(length=30), nullable=False),
        sa.Column("method", sa.String(length=30), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("has_ratings", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("has_comments", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("ratings_mandatory", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("comments_mandatory", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("template_id", "review_type", "method", name="uq_template_section_type_method"),
    )
    _enable_rls("appraisal_template_sections")

    op.create_table(
        "appraisal_template_reviewer_levels",
        *_base_cols(),
        sa.Column(
            "template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("appraisal_templates.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("level_order", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=40), nullable=False, server_default="reporting_to"),
        sa.Column("depth", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("requires_approval", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.UniqueConstraint("template_id", "level_order", name="uq_template_reviewer_level_order"),
    )
    _enable_rls("appraisal_template_reviewer_levels")

    op.create_table(
        "multi_rater_types",
        *_base_cols(),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("disable_decline_rating", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("company_id", "name", name="uq_multi_rater_types_company_name"),
    )
    _enable_rls("multi_rater_types")

    op.create_table(
        "review_raters",
        *_base_cols(),
        sa.Column(
            "cycle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("performance_cycles.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "employee_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "rater_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "rater_type_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("multi_rater_types.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("declined_reason", sa.Text(), nullable=True),
        sa.Column("selected_by", sa.String(length=20), nullable=False, server_default="employee"),
        sa.UniqueConstraint("cycle_id", "employee_id", "rater_id", name="uq_review_raters_cycle_emp_rater"),
    )
    _enable_rls("review_raters")

    op.create_table(
        "rating_bands",
        *_base_cols(),
        sa.Column(
            "template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("appraisal_templates.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("min_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("max_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
    )
    _enable_rls("rating_bands")

    op.create_table(
        "appraisal_template_weights",
        *_base_cols(),
        sa.Column(
            "template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("appraisal_templates.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("method", sa.String(length=30), nullable=False),
        sa.Column("weight", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.UniqueConstraint("template_id", "method", name="uq_template_weight_method"),
    )
    _enable_rls("appraisal_template_weights")

    op.add_column(
        "performance_cycles",
        sa.Column(
            "template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("appraisal_templates.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("performance_cycles", "template_id")
    op.drop_table("appraisal_template_weights")
    op.drop_table("rating_bands")
    op.drop_table("review_raters")
    op.drop_table("multi_rater_types")
    op.drop_table("appraisal_template_reviewer_levels")
    op.drop_table("appraisal_template_sections")
    op.drop_table("appraisal_templates")
