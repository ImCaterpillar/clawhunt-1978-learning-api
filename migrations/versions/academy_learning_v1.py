"""Create the four academy read-model tables."""

from alembic import op
import sqlalchemy as sa

revision = "academy_learning_v1"
down_revision = None
branch_labels = None
depends_on = None


def _scoped_columns():
    return (
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("org_id", sa.Uuid, nullable=False),
        sa.Column("site_id", sa.Uuid, nullable=False),
        sa.Column("contact_id", sa.Uuid, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    )


def upgrade():
    op.create_table(
        "academy_schedule",
        *_scoped_columns(),
        sa.Column("course", sa.Text, nullable=False),
        sa.Column("period", sa.Text, nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("location_name", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("can_cancel", sa.Boolean, nullable=False),
        sa.Column("event_id", sa.Uuid, nullable=False),
    )
    op.create_table(
        "academy_learning_record",
        *_scoped_columns(),
        sa.Column("course", sa.Text, nullable=False),
        sa.Column("category", sa.Text, nullable=False),
        sa.Column("checked_in_at", sa.DateTime(timezone=True)),
        sa.Column("completed", sa.Boolean, nullable=False),
        sa.Column("minutes", sa.Integer, nullable=False),
        sa.Column("evaluated", sa.Boolean, nullable=False),
        sa.Column("can_evaluate", sa.Boolean, nullable=False),
        sa.CheckConstraint("minutes >= 0", name="learning_minutes_positive"),
    )
    op.create_table(
        "academy_application",
        *_scoped_columns(),
        sa.Column("camp", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "academy_membership",
        *_scoped_columns(),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("quota", sa.Integer),
        sa.Column("used_entitlement", sa.Integer, nullable=False, server_default="0"),
        sa.CheckConstraint("ends_at > starts_at", name="valid_membership_interval"),
        sa.CheckConstraint(
            "(quota IS NULL OR quota >= 0) AND used_entitlement >= 0", name="valid_entitlement"
        ),
    )
    scope = ["org_id", "site_id", "contact_id"]
    active = sa.text("deleted_at IS NULL")
    op.create_index(
        "academy_schedule_owner", "academy_schedule", scope + ["starts_at"], postgresql_where=active,
    )
    op.create_index(
        "academy_history_cursor", "academy_learning_record",
        scope + [sa.text("checked_in_at DESC NULLS LAST"), sa.text("id DESC")], postgresql_where=active,
    )
    op.create_index(
        "academy_application_owner", "academy_application",
        scope + [sa.text("applied_at DESC"), sa.text("id DESC")], postgresql_where=active,
    )
    op.create_index(
        "academy_membership_owner", "academy_membership",
        scope + [sa.text("starts_at DESC")], postgresql_where=active,
    )


def downgrade():
    op.drop_table("academy_membership")
    op.drop_table("academy_application")
    op.drop_table("academy_learning_record")
    op.drop_table("academy_schedule")
