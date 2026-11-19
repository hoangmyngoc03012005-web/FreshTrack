"""Step 0 checks: the foundation runs on this machine. No business logic here."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.db import engine
from app.main import app


def test_health_endpoint_reports_ok():
    response = TestClient(app).get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "sqlite", "foreign_keys": True}


def test_sqlite_rejects_broken_foreign_key():
    with engine.connect() as connection:
        connection.exec_driver_sql("CREATE TEMP TABLE parent (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql(
            "CREATE TEMP TABLE child (parent_id INTEGER REFERENCES parent(id))"
        )
        with pytest.raises(IntegrityError):
            connection.exec_driver_sql("INSERT INTO child VALUES (999)")


def test_ortools_routing_loads_and_solves():
    from ortools.constraint_solver import pywrapcp

    manager = pywrapcp.RoutingIndexManager(3, 1, 0)
    routing = pywrapcp.RoutingModel(manager)

    assert routing.Solve() is not None
