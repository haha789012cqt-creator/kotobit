import pytest
from fastapi.testclient import TestClient

ADMIN = {"phone": "18217778516", "password": "test-admin-password"}


@pytest.fixture
def admin_credentials(monkeypatch):
    monkeypatch.setenv("ADMIN_PHONE", ADMIN["phone"])
    monkeypatch.setenv("ADMIN_PASSWORD", ADMIN["password"])
    monkeypatch.setenv("ADMIN_DISPLAY_NAME", "测试管理员")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    return ADMIN.copy()


@pytest.fixture
def settings(tmp_path, monkeypatch, admin_credentials):
    from app.config import get_settings

    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LLM_API_KEY", "your-api-key-here")
    monkeypatch.setenv("TTS_VOICE_EN", "en-US-AriaNeural")
    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()


@pytest.fixture
def app_client(settings):
    from app.main import create_app

    with TestClient(create_app()) as session:
        yield session


@pytest.fixture
def client(app_client, admin_credentials):
    response = app_client.post("/api/auth/login", json=admin_credentials)
    assert response.status_code == 200, response.text
    return app_client
