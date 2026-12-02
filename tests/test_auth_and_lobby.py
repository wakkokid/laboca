"""Tests for user registration, reserved nicknames, session tokens, and online players."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from server.auth import TokenManager, UserStore
from server.config import ServerConfig
from server.main import create_app


def _make_test_app(tmp_path: Path):
    cfg = ServerConfig(
        num_rooms=2,
        db_path=tmp_path / "users.db",
        secret_path=tmp_path / "auth_secret.key",
    )
    return create_app(cfg)


def test_user_store_register_and_case_insensitive_reservation(tmp_path: Path):
    store = UserStore(tmp_path / "users.db")

    ok, err, user = store.register("Mario", "secret123")
    assert ok and err is None and user is not None
    assert user.nickname == "Mario"

    # Case-insensitive duplicate registration must fail
    ok2, err2, user2 = store.register("mario", "another123")
    assert not ok2 and user2 is None and err2 is not None

    assert store.is_nickname_registered("MARIO")
    assert not store.is_nickname_registered("Luigi")

    # Login with lowercase returns canonical casing
    ok_auth, _, authed = store.authenticate("mario", "secret123")
    assert ok_auth and authed is not None
    assert authed.nickname == "Mario"

    # Wrong password fails
    ok_bad, _, _ = store.authenticate("Mario", "wrongpass")
    assert not ok_bad


def test_token_manager_roundtrip_and_tamper(tmp_path: Path):
    tm = TokenManager(tmp_path / "secret.key")
    tok = tm.create_token(1, "Mario", ttl_seconds=60)
    assert tm.verify_token(tok) == (1, "Mario")
    assert tm.verify_token(tok + "x") is None

    expired = tm.create_token(1, "Mario", ttl_seconds=-1)
    assert tm.verify_token(expired) is None


def test_reserved_nickname_blocked_for_guest_and_online_players_updates(tmp_path: Path):
    app = _make_test_app(tmp_path)
    client = TestClient(app)

    # Register "Mario" via REST
    reg_res = client.post("/api/auth/register", json={"nickname": "Mario", "password": "password1"})
    assert reg_res.status_code == 200
    token = reg_res.json()["token"]

    with client.websocket_connect("/ws?player_id=guest1") as ws_guest:
        welcome = ws_guest.receive_json()
        assert welcome["type"] == "welcome"
        assert welcome["registered"] is False
        # Broadcast online_players right after connect
        online = ws_guest.receive_json()
        assert online["type"] == "online_players"
        assert len(online["players"]) == 1
        assert online["players"][0]["registered"] is False

        # Guest tries to take reserved nickname "mario"
        ws_guest.send_json({"type": "set_nickname", "nickname": "mario"})
        err_msg = ws_guest.receive_json()
        assert err_msg["type"] == "nickname_error"
        assert err_msg["code"] == "reserved"

        # Guest takes free nickname "Ospite1"
        ws_guest.send_json({"type": "set_nickname", "nickname": "Ospite1"})
        ack = ws_guest.receive_json()
        assert ack == {"type": "nickname_ack", "nickname": "Ospite1"}
        _lobby = ws_guest.receive_json()
        online2 = ws_guest.receive_json()
        assert online2["players"][0]["nickname"] == "Ospite1"
        assert online2["players"][0]["location"] == "In Lobby"

        # Guest claims slot in room-1 -> online_players updates location
        ws_guest.send_json({"type": "claim_slot", "roomId": "room-1", "side": "A"})
        room_state = ws_guest.receive_json()
        assert room_state["type"] == "room_state"
        _lobby2 = ws_guest.receive_json()
        online3 = ws_guest.receive_json()
        assert online3["players"][0]["location"] == "Stanza 1"

        # Guest authenticates mid-room -> slot nickname updates live to "Mario"
        ws_guest.send_json({"type": "authenticate", "token": token})
        auth_state = ws_guest.receive_json()
        assert auth_state == {"type": "auth_state", "nickname": "Mario", "registered": True}
        room_state2 = ws_guest.receive_json()
        assert room_state2["room"]["slots"]["A"]["nickname"] == "Mario"
        assert room_state2["room"]["slots"]["A"]["registered"] is True
        _lobby3 = ws_guest.receive_json()
        online4 = ws_guest.receive_json()
        assert online4["players"][0]["nickname"] == "Mario"
        assert online4["players"][0]["registered"] is True

        # Logout mid-room -> reverts to guest nickname live
        ws_guest.send_json({"type": "logout"})
        logout_state = ws_guest.receive_json()
        assert logout_state["type"] == "auth_state"
        assert logout_state["registered"] is False
