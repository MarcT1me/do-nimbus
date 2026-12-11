import io
import os
import tempfile
from pathlib import Path

import pytest

# Окружение задаётся до импорта приложения: SQLite и временная папка вместо Postgres и volume
_tmp = Path(tempfile.mkdtemp(prefix="nimbus-test-"))
os.environ.update({
    "DATABASE_URL": f"sqlite:///{_tmp / 'test.db'}",
    "MEDIA_DIR": str(_tmp / "media"),
    "SECRET_KEY": "test",
    "BASE_PATH": "/photos",
})

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client_factory():
    with TestClient(app) as _:
        yield lambda: TestClient(app)


@pytest.fixture
def client(client_factory):
    return client_factory()


@pytest.fixture
def user(client):
    import uuid
    name = "u" + uuid.uuid4().hex[:8]
    r = client.post("/photos/register", data={"username": name, "password": "secret1", "password2": "secret1"},
                    follow_redirects=False)
    assert r.status_code == 303
    return client


def make_image(fmt="PNG", size=(800, 600), color=(37, 99, 235)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, fmt)
    return buf.getvalue()
