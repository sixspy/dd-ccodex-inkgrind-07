import os
import tempfile

import pytest


@pytest.fixture()
def client(monkeypatch):
    import backend.sqlite_boot as boot

    fd, path = tempfile.mkstemp(suffix=".sqlite3")
    os.close(fd)
    monkeypatch.setenv("INKGRIND_DB", path)
    boot._shared_db = None
    db = boot.Database(path)
    boot._shared_db = db

    from fastapi.testclient import TestClient
    from backend.main import app

    with TestClient(app) as tc:
        yield tc

    db.close()
    boot._shared_db = None
    try:
        os.remove(path)
    except OSError:
        pass


@pytest.fixture()
def auth_headers(client):
    res = client.post("/api/auth/login", json={"username": "mixer01", "password": "mixer01"})
    assert res.status_code == 200
    token = res.json()["token"]
    return {"Authorization": f"Bearer {token}"}