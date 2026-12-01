"""Load the academy migration configuration from ACADEMY_DATABASE_URL."""

import os

from alembic import context
from sqlalchemy import create_engine, pool

from academy_learning.tables import metadata


settings = {
    "target_metadata": metadata,
    "compare_type": True,
    "compare_server_default": True,
}

if context.is_offline_mode():
    context.configure(url=os.environ["ACADEMY_DATABASE_URL"], literal_binds=True, **settings)
    with context.begin_transaction():
        context.run_migrations()
else:
    supplied_connection = context.config.attributes.get("connection")

    def migrate(connection):
        context.configure(connection=connection, **settings)
        with context.begin_transaction():
            context.run_migrations()

    if supplied_connection is not None:
        migrate(supplied_connection)
    else:
        engine = create_engine(os.environ["ACADEMY_DATABASE_URL"], poolclass=pool.NullPool)
        with engine.connect() as connection:
            migrate(connection)
