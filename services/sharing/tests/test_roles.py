"""Матриця прав: owner (адмін групи) / editor (читання+редагування) / viewer (лише читання)."""

import uuid

from tests.conftest import SUB

P = "/api/v1/groups"

async def _setup(client, owner, alice, bob):
    """owner створює групу з підпискою; alice → editor, bob → viewer (через invite-код + зміну ролі)."""
    g = (await client.post(P, json={"name": "Family"}, headers=owner.headers)).json()
    gid, code = g["id"], g["invite_code"]
    for u in (alice, bob):
        r = await client.post(f"{P}/join", json={"invite_code": code}, headers=u.headers)
        assert r.status_code == 200
    r = await client.patch(
        f"{P}/{gid}/members/{alice.id}/role", json={"role": "editor"}, headers=owner.headers
    )
    assert r.status_code == 200
    r = await client.post(f"{P}/{gid}/subscriptions", json=SUB, headers=owner.headers)
    assert r.status_code == 201
    return gid, code, r.json()["id"]

async def test_creator_is_owner_and_joiners_are_viewers_by_default(client, owner, alice):
    g = (await client.post(P, json={"name": "G"}, headers=owner.headers)).json()
    assert g["my_role"] == "owner"
    assert [m["role"] for m in g["members"]] == ["owner"]

    j = (await client.post(f"{P}/join", json={"invite_code": g["invite_code"]}, headers=alice.headers)).json()
    assert j["my_role"] == "viewer"

async def test_invite_code_visible_only_to_owner(client, owner, alice, bob):
    gid, code, _ = await _setup(client, owner, alice, bob)
    assert (await client.get(f"{P}/{gid}", headers=owner.headers)).json()["invite_code"] == code
    for u in (alice, bob):
        assert (await client.get(f"{P}/{gid}", headers=u.headers)).json()["invite_code"] is None

async def test_all_roles_can_read(client, owner, alice, bob):
    gid, _, sub_id = await _setup(client, owner, alice, bob)
    for u in (owner, alice, bob):
        r = await client.get(f"{P}/{gid}", headers=u.headers)
        assert r.status_code == 200
        assert [s["id"] for s in r.json()["shared_subscriptions"]] == [sub_id]

async def test_viewer_cannot_create_edit_or_delete(client, owner, alice, bob):
    gid, _, sub_id = await _setup(client, owner, alice, bob)

    r = await client.post(f"{P}/{gid}/subscriptions", json=SUB, headers=bob.headers)
    assert r.status_code == 403
    r = await client.patch(f"{P}/{gid}/subscriptions/{sub_id}", json={"total_price": 1}, headers=bob.headers)
    assert r.status_code == 403
    r = await client.delete(f"{P}/{gid}/subscriptions/{sub_id}", headers=bob.headers)
    assert r.status_code == 403

    g = (await client.get(f"{P}/{gid}", headers=owner.headers)).json()
    assert len(g["shared_subscriptions"]) == 1 and g["shared_subscriptions"][0]["total_price"] == 300

async def test_viewer_cannot_escalate_via_access_level(client, owner, alice, bob):
    gid, _, sub_id = await _setup(client, owner, alice, bob)
    r = await client.patch(f"{P}/{gid}/subscriptions/{sub_id}", json={"access_level": "write"}, headers=bob.headers)
    assert r.status_code == 403
    await client.patch(f"{P}/{gid}/subscriptions/{sub_id}", json={"access_level": "write"}, headers=owner.headers)
    r = await client.patch(f"{P}/{gid}/subscriptions/{sub_id}", json={"total_price": 1}, headers=bob.headers)
    assert r.status_code == 403

async def test_editor_can_create_edit_delete_but_not_manage_members(client, owner, alice, bob):
    gid, _, sub_id = await _setup(client, owner, alice, bob)

    r = await client.post(f"{P}/{gid}/subscriptions", json={**SUB, "subscription_title": "Spotify"}, headers=alice.headers)
    assert r.status_code == 201
    new_id = r.json()["id"]
    assert r.json()["access_level"] == "write"

    r = await client.patch(f"{P}/{gid}/subscriptions/{sub_id}", json={"total_price": 450}, headers=alice.headers)
    assert r.status_code == 200 and r.json()["total_price"] == 450
    assert r.json()["currency"] == "UAH" and r.json()["status"] == "active"

    assert (await client.delete(f"{P}/{gid}/subscriptions/{new_id}", headers=alice.headers)).status_code == 204

    r = await client.patch(f"{P}/{gid}/members/{bob.id}/role", json={"role": "editor"}, headers=alice.headers)
    assert r.status_code == 403
    r = await client.delete(f"{P}/{gid}/members/{bob.id}", headers=alice.headers)
    assert r.status_code == 403
    r = await client.patch(f"{P}/{gid}", json={"name": "Hacked"}, headers=alice.headers)
    assert r.status_code == 403
    r = await client.delete(f"{P}/{gid}", headers=alice.headers)
    assert r.status_code == 403
    r = await client.post(
        f"{P}/{gid}/members",
        json={"user_id": str(uuid.uuid4()), "user_email": "x@x.com", "role": "editor"},
        headers=alice.headers,
    )
    assert r.status_code == 403

async def test_owner_changes_roles_and_effect_is_immediate(client, owner, alice, bob):
    gid, _, sub_id = await _setup(client, owner, alice, bob)

    r = await client.patch(f"{P}/{gid}/members/{bob.id}/role", json={"role": "editor"}, headers=owner.headers)
    assert r.status_code == 200
    roles = {m["user_id"]: m["role"] for m in r.json()["members"]}
    assert roles[str(bob.id)] == "editor"
    r = await client.patch(f"{P}/{gid}/subscriptions/{sub_id}", json={"total_price": 500}, headers=bob.headers)
    assert r.status_code == 200

    r = await client.patch(f"{P}/{gid}/members/{bob.id}/role", json={"role": "viewer"}, headers=owner.headers)
    assert r.status_code == 200
    r = await client.patch(f"{P}/{gid}/subscriptions/{sub_id}", json={"total_price": 1}, headers=bob.headers)
    assert r.status_code == 403

async def test_role_change_validation(client, owner, alice, bob):
    gid, _, _ = await _setup(client, owner, alice, bob)
    for bad in ("owner", "admin", "member", "superuser"):
        r = await client.patch(f"{P}/{gid}/members/{bob.id}/role", json={"role": bad}, headers=owner.headers)
        assert r.status_code == 422
    r = await client.patch(f"{P}/{gid}/members/{owner.id}/role", json={"role": "viewer"}, headers=owner.headers)
    assert r.status_code == 403
    r = await client.patch(f"{P}/{gid}/members/{uuid.uuid4()}/role", json={"role": "viewer"}, headers=owner.headers)
    assert r.status_code == 404

async def test_add_member_directly_with_role_and_no_owner_injection(client, owner):
    g = (await client.post(P, json={"name": "G"}, headers=owner.headers)).json()
    uid = str(uuid.uuid4())
    r = await client.post(
        f"{P}/{g['id']}/members", json={"user_id": uid, "user_email": "e@x.com", "role": "editor"}, headers=owner.headers
    )
    assert r.status_code == 201 and r.json()["role"] == "editor"
    uid2 = str(uuid.uuid4())
    r = await client.post(f"{P}/{g['id']}/members", json={"user_id": uid2, "user_email": "v@x.com"}, headers=owner.headers)
    assert r.json()["role"] == "viewer"
    r = await client.post(
        f"{P}/{g['id']}/members", json={"user_id": str(uuid.uuid4()), "user_email": "o@x.com", "role": "owner"}, headers=owner.headers
    )
    assert r.status_code == 422

async def test_everyone_can_mark_own_payment_including_viewer(client, owner, alice, bob):
    gid, _, sub_id = await _setup(client, owner, alice, bob)
    r = await client.patch(f"{P}/{gid}/subscriptions/{sub_id}/pay", params={"is_paid": "true"}, headers=bob.headers)
    assert r.status_code == 200
    assert r.json()["paid_user_ids"] == [str(bob.id)]
    assert r.json()["access_level"] == "read"

async def test_non_member_gets_404_everywhere(client, owner, alice, bob):
    gid, _, sub_id = await _setup(client, owner, alice, bob)
    stranger = type(bob)("stranger")
    assert (await client.get(f"{P}/{gid}", headers=stranger.headers)).status_code == 404
    assert (await client.post(f"{P}/{gid}/subscriptions", json=SUB, headers=stranger.headers)).status_code == 404
    assert (
        await client.patch(f"{P}/{gid}/subscriptions/{sub_id}", json={"total_price": 1}, headers=stranger.headers)
    ).status_code == 404

async def test_removed_member_loses_access(client, owner, alice, bob):
    gid, _, sub_id = await _setup(client, owner, alice, bob)
    assert (await client.delete(f"{P}/{gid}/members/{alice.id}", headers=owner.headers)).status_code == 204
    r = await client.patch(f"{P}/{gid}/subscriptions/{sub_id}", json={"total_price": 1}, headers=alice.headers)
    assert r.status_code == 404

async def test_requires_auth(client, owner):
    assert (await client.get(P)).status_code == 401
