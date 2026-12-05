from alembic import context
from sqlalchemy import create_engine

from pixsift.db import metadata

cfg = context.config


def run():
    conn = cfg.attributes.get("connection")
    if conn is None:
        engine = create_engine(cfg.get_main_option("sqlalchemy.url"))
        with engine.begin() as conn:
            _migrate(conn)
    else:
        _migrate(conn)


def _migrate(conn):
    context.configure(connection=conn, target_metadata=metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


run()
