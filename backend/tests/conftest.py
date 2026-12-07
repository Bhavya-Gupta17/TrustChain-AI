import os, tempfile, pathlib
# Isolate tests from any real database: must be set before app modules import.
_tmp = tempfile.mkdtemp(prefix="veritas-test-")
os.environ["VERITAS_DB_PATH"] = str(pathlib.Path(_tmp) / "test.db")
os.environ["VERITAS_DEMO_MODE"] = "1"

import pytest

@pytest.fixture(autouse=True)
def clean_state():
    from fastapi.testclient import TestClient
    from app.main import app
    TestClient(app).post("/api/demo/reset")
    yield
