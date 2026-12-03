from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.exc import OperationalError

from app.db import get_db
from app.main import app


def test_health_reports_database_ok(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": True}


def test_migration_created_app_info_table(test_engine):
    assert "app_info" in inspect(test_engine).get_table_names()


def test_health_reports_database_down():
    """If the database fails, the API still answers and says so (no database needed)."""

    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("down"))

    app.dependency_overrides[get_db] = lambda: BrokenSession()
    try:
        response = TestClient(app).get("/api/health")
    finally:
        app.dependency_overrides.clear()
    assert response.json() == {"status": "ok", "database": False}
