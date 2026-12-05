import os

import pytest
from sqlalchemy import create_engine, text

TEST_URL = os.environ.get(
    "PIXSIFT_TEST_DATABASE_URL", "postgresql+psycopg://pixsift:pixsift@127.0.0.1:5433/pixsift_test"
)


@pytest.fixture
def engine():
    """Empty Postgres test database with the latest schema. Skips if Postgres is not running."""
    try:
        eng = create_engine(TEST_URL)
        with eng.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Postgres not reachable: {exc}")
    from pixsift.db import init_db

    yield init_db(TEST_URL)
    eng.dispose()
