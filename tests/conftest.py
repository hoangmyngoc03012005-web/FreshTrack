"""Point the app at a throwaway database before anything imports it."""
import os
import shutil
import tempfile
from pathlib import Path

_TEST_DIR = Path(tempfile.mkdtemp(prefix="freshtrack-test-"))
os.environ["FRESHTRACK_DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'test.db').as_posix()}"
os.environ["FRESHTRACK_JWT_SECRET"] = "test-only-secret-" + "x" * 40
os.environ["FRESHTRACK_SOLVER_TIME_LIMIT_SECONDS"] = "2"
os.environ["FRESHTRACK_DEVICE_API_KEY"] = "test-device-key"
os.environ["FRESHTRACK_TELEMETRY_LOG_PATH"] = str(_TEST_DIR / "telemetry_rejected.jsonl")
os.environ["FRESHTRACK_MQTT_ENABLED"] = "false"
os.environ["FRESHTRACK_ALERT_ESCALATION_ENABLED"] = "false"  # tests call the check with a fixed clock

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete, insert, select  # noqa: E402

from app.auth.seed import DEMO_PASSWORD  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.startup import init_database  # noqa: E402

# Rows of a confirmed plan are protected by lock triggers while trips and confirmations exist, so
# those (and everything that references them) are deleted first, then the rest in FK order.
_LOCKING = {"trips", "plan_confirmations"}


def _references_locking(table) -> bool:
    return table.name in _LOCKING or any(
        _references_locking(fk.column.table) for fk in table.foreign_keys if fk.column.table is not table
    )


def _deletion_order():
    order = list(reversed(Base.metadata.sorted_tables))
    first = [t for t in order if _references_locking(t)]
    return first + [t for t in order if t not in first]


@pytest.fixture(scope="session")
def initial_snapshot():
    """The state right after first start: demo accounts and sample distribution data."""
    init_database()
    with engine.connect() as connection:
        snapshot = {
            table: [dict(row._mapping) for row in connection.execute(select(table))]
            for table in Base.metadata.sorted_tables
        }
    yield snapshot
    engine.dispose()
    shutil.rmtree(_TEST_DIR, ignore_errors=True)


@pytest.fixture(autouse=True)
def reset_database(initial_snapshot):
    with engine.begin() as connection:
        for table in _deletion_order():
            connection.execute(delete(table))
        for table in Base.metadata.sorted_tables:
            if initial_snapshot[table]:
                connection.execute(insert(table), initial_snapshot[table])


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def login():
    def _login(username: str, password: str = DEMO_PASSWORD) -> TestClient:
        session = TestClient(app)
        response = session.post("/api/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.text
        return session

    return _login
