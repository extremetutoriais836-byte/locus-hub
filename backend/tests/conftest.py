import os
import sys
from pathlib import Path

import pytest

DB = Path(__file__).parent / "teste.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
os.environ["ENV"] = "dev"
os.environ["CRON_SECRET"] = "segredo-de-teste"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="session", autouse=True)
def banco():
    import seed

    seed.main()
    yield
    DB.unlink(missing_ok=True)


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


def _login(client, email):
    r = client.post("/api/auth/login", json={"email": email, "senha": "locus2026"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def admin(client):
    return _login(client, "isaac@locus.local")


@pytest.fixture()
def gestor(client):
    return _login(client, "daniel@locus.local")


@pytest.fixture()
def leitura(client):
    return _login(client, "karolaine@locus.local")


@pytest.fixture()
def outro_gestor(client):
    return _login(client, "bruna@locus.local")
