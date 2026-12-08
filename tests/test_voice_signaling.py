"""Tests for WebRTC voice chat signaling, voice state transitions, and ICE server config."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from server.config import DEFAULT_ICE_SERVERS, ServerConfig, load_config
from server.main import create_app


def _make_test_app(tmp_path: Path, ice_servers: list[dict] | None = None):
    cfg = ServerConfig(
        num_rooms=2,
        db_path=tmp_path / "users.db",
        secret_path=tmp_path / "auth_secret.key",
        ice_servers=ice_servers if ice_servers is not None else [dict(s) for s in DEFAULT_ICE_SERVERS],
    )
    return create_app(cfg)


def _receive_until(ws, target_type: str, max_messages: int = 10) -> dict:
    for _ in range(max_messages):
        msg = ws.receive_json()
        if msg.get("type") == target_type:
            return msg
    raise AssertionError(f"Did not receive {target_type!r} within {max_messages} messages")


def test_load_config_ice_servers_from_json_and_env(tmp_path: Path, monkeypatch):
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(
        json.dumps(
            {
                "host": "127.0.0.1",
                "port": 9000,
                "num_rooms": 2,
                "ice_servers": [{"urls": ["stun:stun.example.org:3478"]}],
            }
        ),
        encoding="utf-8",
    )

    cfg = load_config(cfg_file)
    assert cfg.ice_servers == [{"urls": ["stun:stun.example.org:3478"]}]

    monkeypatch.setenv(
        "LABOCA_ICE_SERVERS",
        json.dumps([{"urls": "turn:turn.example.org:3478", "username": "u", "credential": "p"}]),
    )
    cfg_env = load_config(cfg_file)
    assert cfg_env.ice_servers == [
        {"urls": "turn:turn.example.org:3478", "username": "u", "credential": "p"}
    ]


def test_voice_status_and_webrtc_signaling_scoped_to_room(tmp_path: Path):
    custom_ice = [{"urls": ["stun:stun.test.local:3478"]}]
    app = _make_test_app(tmp_path, ice_servers=custom_ice)
    client = TestClient(app)

    with (
        client.websocket_connect("/ws?player_id=pA") as ws_a,
        client.websocket_connect("/ws?player_id=pB") as ws_b,
        client.websocket_connect("/ws?player_id=pOther") as ws_other,
    ):
        welcome_a = _receive_until(ws_a, "welcome")
        assert welcome_a["iceServers"] == custom_ice
        _receive_until(ws_b, "welcome")
        _receive_until(ws_other, "welcome")

        # pA claims room-1 slot A alone -> cannot activate voice yet
        ws_a.send_json({"type": "claim_slot", "roomId": "room-1", "side": "A"})
        room_a = _receive_until(ws_a, "room_state")
        assert room_a["room"]["slots"]["A"]["voiceState"] == "off"

        ws_a.send_json({"type": "voice_status", "state": "muted"})
        err = _receive_until(ws_a, "error")
        assert "entrambi" in err["message"].lower()

        # pB joins room-1 slot B and pOther joins room-2 slot A
        ws_b.send_json({"type": "claim_slot", "roomId": "room-1", "side": "B"})
        _receive_until(ws_a, "room_state")
        _receive_until(ws_b, "room_state")

        ws_other.send_json({"type": "claim_slot", "roomId": "room-2", "side": "A"})
        _receive_until(ws_other, "room_state")

        # Now both pA (muted) and pB (listen_only) can activate voice
        ws_a.send_json({"type": "voice_status", "state": "muted"})
        upd_a1 = _receive_until(ws_a, "voice_state_update")
        upd_b1 = _receive_until(ws_b, "voice_state_update")
        assert upd_a1 == upd_b1
        assert upd_a1["slots"] == {"A": "muted", "B": "off"}

        ws_b.send_json({"type": "voice_status", "state": "listen_only"})
        upd_a2 = _receive_until(ws_a, "voice_state_update")
        upd_b2 = _receive_until(ws_b, "voice_state_update")
        assert upd_a2["slots"] == {"A": "muted", "B": "listen_only"}
        assert upd_b2["slots"] == {"A": "muted", "B": "listen_only"}

        # pA speaks (PTT press/release)
        ws_a.send_json({"type": "voice_status", "state": "speaking"})
        upd_speak = _receive_until(ws_b, "voice_state_update")
        assert upd_speak["slots"] == {"A": "speaking", "B": "listen_only"}

        # Invalid voice state rejected
        ws_a.send_json({"type": "voice_status", "state": "bogus"})
        err_invalid = _receive_until(ws_a, "error")
        assert "non valido" in err_invalid["message"].lower()

        # Signaling offer from A -> delivered to B only (not pOther in room-2)
        ws_a.send_json(
            {"type": "voice_signal", "signal": {"kind": "offer", "sdp": {"type": "offer", "sdp": "v=0"}}}
        )
        sig_b = _receive_until(ws_b, "voice_signal")
        assert sig_b["fromSide"] == "A"
        assert sig_b["signal"]["kind"] == "offer"

        # Signaling answer and renegotiate from B -> delivered to A
        ws_b.send_json(
            {"type": "voice_signal", "signal": {"kind": "answer", "sdp": {"type": "answer", "sdp": "v=0"}}}
        )
        sig_a = _receive_until(ws_a, "voice_signal")
        assert sig_a["fromSide"] == "B"
        assert sig_a["signal"]["kind"] == "answer"

        ws_b.send_json({"type": "voice_signal", "signal": {"kind": "renegotiate"}})
        sig_reneg = _receive_until(ws_a, "voice_signal")
        assert sig_reneg["fromSide"] == "B"
        assert sig_reneg["signal"]["kind"] == "renegotiate"

        # Ensure pOther in room-2 never received room-1 voice messages
        ws_other.send_json({"type": "chat_message", "text": "ping"})
        other_chat = _receive_until(ws_other, "chat_message")
        assert other_chat["message"]["text"] == "ping"

        # pA leaves room -> voiceState resets to "off"
        ws_a.send_json({"type": "leave_room"})
        _receive_until(ws_a, "left_room")
        room_after_leave = _receive_until(ws_b, "room_state")
        assert room_after_leave["room"]["slots"]["A"]["playerId"] is None
        assert room_after_leave["room"]["slots"]["A"]["voiceState"] == "off"


def test_disconnect_resets_voice_state_to_off(tmp_path: Path):
    app = _make_test_app(tmp_path)
    client = TestClient(app)

    with client.websocket_connect("/ws?player_id=pA") as ws_a:
        _receive_until(ws_a, "welcome")
        ws_a.send_json({"type": "claim_slot", "roomId": "room-1", "side": "A"})
        _receive_until(ws_a, "room_state")

        with client.websocket_connect("/ws?player_id=pB") as ws_b:
            _receive_until(ws_b, "welcome")
            ws_b.send_json({"type": "claim_slot", "roomId": "room-1", "side": "B"})
            _receive_until(ws_a, "room_state")
            _receive_until(ws_b, "room_state")

            ws_b.send_json({"type": "voice_status", "state": "muted"})
            upd = _receive_until(ws_a, "voice_state_update")
            assert upd["slots"]["B"] == "muted"

        # ws_b disconnected -> pA should see B's voiceState reset to "off"
        room_after_dc = _receive_until(ws_a, "room_state")
        assert room_after_dc["room"]["slots"]["B"]["connected"] is False
        assert room_after_dc["room"]["slots"]["B"]["voiceState"] == "off"
