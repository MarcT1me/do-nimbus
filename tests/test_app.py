from .conftest import make_image


def test_health(client):
    r = client.get("/photos/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_anonymous_redirects_to_login(client):
    r = client.get("/photos/", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/photos/login"
    assert client.post("/photos/api/trash/empty").status_code == 401


def test_register_validation(client):
    r = client.post("/photos/register", data={"username": "ab", "password": "secret1", "password2": "secret1"})
    assert r.status_code == 400
    r = client.post("/photos/register", data={"username": "valid", "password": "secret1", "password2": "other"})
    assert r.status_code == 400


def test_login_logout(client):
    client.post("/photos/register", data={"username": "alice", "password": "secret1", "password2": "secret1"})
    client.post("/photos/logout")
    assert client.post("/photos/login", data={"username": "alice", "password": "wrong"}).status_code == 400
    r = client.post("/photos/login", data={"username": "Alice", "password": "secret1"}, follow_redirects=False)
    assert r.status_code == 303
    assert client.get("/photos/").status_code == 200


def test_upload_and_lifecycle(user):
    files = [("files", ("a.png", make_image(), "image/png")),
             ("files", ("b.jpg", make_image("JPEG"), "image/jpeg")),
             ("files", ("bad.png", b"not an image", "image/png"))]
    r = user.post("/photos/api/upload", files=files)
    assert r.status_code == 200
    body = r.json()
    assert body["uploaded"] == 2
    assert len(body["errors"]) == 1

    page = user.get("/photos/").text
    assert "a.png" in page and "b.jpg" in page
    pid = int(page.split('data-id="')[1].split('"')[0])

    assert user.get(f"/photos/media/{pid}/thumb").headers["content-type"] == "image/webp"
    assert user.get(f"/photos/media/{pid}/full").status_code == 200
    assert "attachment" in user.get(f"/photos/media/{pid}/download").headers["content-disposition"]

    assert user.post(f"/photos/api/photos/{pid}/favorite").json() == {"favorite": True}
    assert f'data-id="{pid}"' in user.get("/photos/favorites").text

    # нельзя удалить навсегда, минуя корзину
    assert user.post(f"/photos/api/photos/{pid}/purge").status_code == 400
    user.post(f"/photos/api/photos/{pid}/trash")
    assert f'data-id="{pid}"' not in user.get("/photos/").text
    assert f'data-id="{pid}"' in user.get("/photos/trash").text

    user.post(f"/photos/api/photos/{pid}/restore")
    assert f'data-id="{pid}"' in user.get("/photos/").text

    user.post(f"/photos/api/photos/{pid}/trash")
    assert user.post("/photos/api/trash/empty").json() == {"deleted": 1}
    assert user.get(f"/photos/media/{pid}/full").status_code == 404


def test_users_are_isolated(client_factory):
    a, b = client_factory(), client_factory()
    a.post("/photos/register", data={"username": "owner1", "password": "secret1", "password2": "secret1"})
    b.post("/photos/register", data={"username": "intruder", "password": "secret1", "password2": "secret1"})
    a.post("/photos/api/upload", files=[("files", ("p.png", make_image(), "image/png"))])
    pid = int(a.get("/photos/").text.split('data-id="')[1].split('"')[0])
    assert b.get(f"/photos/media/{pid}/full").status_code == 404
    assert b.post(f"/photos/api/photos/{pid}/trash").status_code == 404
