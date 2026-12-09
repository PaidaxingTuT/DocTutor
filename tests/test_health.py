from fastapi.testclient import TestClient
from app.config import settings
from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/health", follow_redirects=False)
    assert response.status_code == 200

    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == settings.app_name
    assert body["env"] == settings.app_env