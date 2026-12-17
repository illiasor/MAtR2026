USER = {"email": "Ilya@Example.com", "password": "S3cretPass!", "full_name": "Ilya"}

async def _register_and_login(client):
    r = await client.post("/auth/register", json=USER)
    assert r.status_code == 201
    r = await client.post(
        "/auth/login", json={"email": USER["email"], "password": USER["password"]}
    )
    assert r.status_code == 200
    return r.json()

async def test_register_normalizes_email_and_publishes_event(client):
    r = await client.post("/auth/register", json=USER)
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "ilya@example.com"
    assert body["role"] == "regular"
    assert "password" not in body and "password_hash" not in body
    assert client._transport.app.state.events.published[0][0] == "user.registered"

async def test_duplicate_email_conflict(client):
    await client.post("/auth/register", json=USER)
    r = await client.post("/auth/register", json={**USER, "email": "ilya@example.com"})
    assert r.status_code == 409

async def test_weak_password_rejected(client):
    r = await client.post("/auth/register", json={**USER, "password": "short"})
    assert r.status_code == 422

async def test_login_and_me(client):
    tokens = await _register_and_login(client)
    r = await client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert r.status_code == 200
    assert r.json()["email"] == "ilya@example.com"

async def test_wrong_password_and_unknown_user_same_error(client):
    await client.post("/auth/register", json=USER)
    a = await client.post("/auth/login", json={"email": USER["email"], "password": "wrongwrong"})
    b = await client.post("/auth/login", json={"email": "no@one.com", "password": "wrongwrong"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()

async def test_bruteforce_lockout(client):
    await client.post("/auth/register", json=USER)
    for _ in range(5):
        r = await client.post("/auth/login", json={"email": USER["email"], "password": "badbadbad"})
        assert r.status_code == 401
    r = await client.post(
        "/auth/login", json={"email": USER["email"], "password": USER["password"]}
    )
    assert r.status_code == 429

async def test_internal_verify_headers(client):
    tokens = await _register_and_login(client)
    r = await client.get(
        "/internal/verify", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )
    assert r.status_code == 200
    assert r.headers["x-user-role"] == "regular"
    assert r.headers["x-user-email"] == "ilya@example.com"
    assert r.headers["x-user-id"]

async def test_internal_verify_rejects_missing_and_garbage(client):
    assert (await client.get("/internal/verify")).status_code == 401
    r = await client.get("/internal/verify", headers={"Authorization": "Bearer garbage"})
    assert r.status_code == 401

async def test_refresh_rotation_and_reuse_detection(client):
    tokens = await _register_and_login(client)
    old_refresh = tokens["refresh_token"]

    r = await client.post("/auth/refresh", json={"refresh_token": old_refresh})
    assert r.status_code == 200
    new = r.json()
    assert new["refresh_token"] != old_refresh

    r = await client.post("/auth/refresh", json={"refresh_token": old_refresh})
    assert r.status_code == 401
    r = await client.post("/auth/refresh", json={"refresh_token": new["refresh_token"]})
    assert r.status_code == 401
    r = await client.get(
        "/internal/verify", headers={"Authorization": f"Bearer {new['access_token']}"}
    )
    assert r.status_code == 401

async def test_logout_revokes_access_and_refresh(client):
    tokens = await _register_and_login(client)
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert (await client.post("/auth/logout", headers=h)).status_code == 204
    assert (await client.get("/internal/verify", headers=h)).status_code == 401
    r = await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401

async def test_malformed_refresh_token(client):
    r = await client.post("/auth/refresh", json={"refresh_token": "nonsense"})
    assert r.status_code == 401

async def test_role_change_requires_admin(client):
    tokens = await _register_and_login(client)
    me = await client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    r = await client.patch(
        f"/auth/users/{me.json()['id']}/role",
        json={"role": "admin"},
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert r.status_code == 403
