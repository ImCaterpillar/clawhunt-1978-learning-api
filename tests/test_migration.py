"""Verify the actual Alembic revision against PostgreSQL 16."""

from io import StringIO

from alembic import command
from sqlalchemy import inspect, text

from academy_learning.tables import metadata
from tests.support import config_for, new_test_engine


def test_upgrade_check_rollback_and_reapply():
    engine = new_test_engine()
    messages = StringIO()
    try:
        with engine.begin() as connection:
            config = config_for(connection, stdout=messages)
            command.upgrade(config, "head")
            command.check(config)
            expected = set(metadata.tables)
            assert expected <= set(inspect(connection).get_table_names())
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "academy_learning_v1"
            assert connection.scalar(text("SHOW server_version_num")).startswith("16")
            index = connection.scalar(text(
                "SELECT indexdef FROM pg_indexes WHERE schemaname=current_schema() AND indexname=:name"
            ), {"name": "academy_history_cursor"})
            assert "checked_in_at DESC NULLS LAST, id DESC" in index
            assert "deleted_at IS NULL" in index
            history_columns = {x["name"]: x for x in inspect(connection).get_columns("academy_learning_record")}
            assert history_columns["checked_in_at"]["nullable"]
            assert history_columns["checked_in_at"]["type"].timezone
            assert not history_columns["minutes"]["nullable"]

            command.downgrade(config, "base")
            assert not (expected & set(inspect(connection).get_table_names()))
            assert connection.scalar(text("SELECT count(*) FROM alembic_version")) == 0

            command.upgrade(config, "head")
            command.check(config)
            assert expected <= set(inspect(connection).get_table_names())
            command.downgrade(config, "base")
    finally:
        engine.dispose()
    output = messages.getvalue()
    assert output.count("No new upgrade operations detected.") == 2
    print(output.strip())
    print("PostgreSQL 回读 4 张表、部分历史索引、空签到时间，降级再升均成功")
