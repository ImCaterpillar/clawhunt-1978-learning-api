"""SQLAlchemy metadata for the academy read models."""

import sqlalchemy as sa

metadata = sa.MetaData()


def scoped_table(name, *columns):
    return sa.Table(
        name, metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("org_id", sa.Uuid, nullable=False),
        sa.Column("site_id", sa.Uuid, nullable=False),
        sa.Column("contact_id", sa.Uuid, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        *columns,
    )


schedule = scoped_table(
    "academy_schedule",
    sa.Column("course", sa.Text, nullable=False),
    sa.Column("period", sa.Text, nullable=False),
    sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("location_name", sa.Text, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("can_cancel", sa.Boolean, nullable=False),
    sa.Column("event_id", sa.Uuid, nullable=False),
)
record = scoped_table(
    "academy_learning_record",
    sa.Column("course", sa.Text, nullable=False),
    sa.Column("category", sa.Text, nullable=False),
    sa.Column("checked_in_at", sa.DateTime(timezone=True)),
    sa.Column("completed", sa.Boolean, nullable=False),
    sa.Column("minutes", sa.Integer, nullable=False),
    sa.Column("evaluated", sa.Boolean, nullable=False),
    sa.Column("can_evaluate", sa.Boolean, nullable=False),
    sa.CheckConstraint("minutes >= 0", name="learning_minutes_positive"),
)
application = scoped_table(
    "academy_application",
    sa.Column("camp", sa.Text, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False),
)
membership = scoped_table(
    "academy_membership",
    sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("quota", sa.Integer),
    sa.Column("used_entitlement", sa.Integer, nullable=False, server_default="0"),
    sa.CheckConstraint("ends_at > starts_at", name="valid_membership_interval"),
    sa.CheckConstraint(
        "(quota IS NULL OR quota >= 0) AND used_entitlement >= 0", name="valid_entitlement"
    ),
)

sa.Index(
    "academy_history_cursor", record.c.org_id, record.c.site_id, record.c.contact_id,
    record.c.checked_in_at.desc().nulls_last(), record.c.id.desc(),
    postgresql_where=record.c.deleted_at.is_(None),
)
sa.Index(
    "academy_schedule_owner", schedule.c.org_id, schedule.c.site_id, schedule.c.contact_id,
    schedule.c.starts_at, postgresql_where=schedule.c.deleted_at.is_(None),
)
sa.Index(
    "academy_application_owner", application.c.org_id, application.c.site_id, application.c.contact_id,
    application.c.applied_at.desc(), application.c.id.desc(), postgresql_where=application.c.deleted_at.is_(None),
)
sa.Index(
    "academy_membership_owner", membership.c.org_id, membership.c.site_id, membership.c.contact_id,
    membership.c.starts_at.desc(), postgresql_where=membership.c.deleted_at.is_(None),
)
