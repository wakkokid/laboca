"""FastAPI application and WebSocket server for La Boca Online."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from server.auth import TokenManager, UserStore, validate_nickname
from server.config import ServerConfig, load_config
from server.room_manager import Room, RoomManager

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


class ConnectionHub:
    """Tracks active WebSocket connections by player_id."""

    def __init__(self) -> None:
        self.connections: dict[str, WebSocket] = {}

    async def connect(self, player_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self.connections[player_id] = ws

    def disconnect(self, player_id: str) -> None:
        self.connections.pop(player_id, None)

    async def send_json(self, player_id: str, payload: dict) -> None:
        ws = self.connections.get(player_id)
        if ws is None:
            return
        try:
            await ws.send_text(json.dumps(payload))
        except Exception:
            self.disconnect(player_id)

    async def broadcast_lobby(self, manager: RoomManager) -> None:
        payload = {"type": "lobby_state", "rooms": manager.lobby_snapshot()}
        for pid in list(self.connections.keys()):
            await self.send_json(pid, payload)

    async def broadcast_room(self, room: Room) -> None:
        for side, slot in room.slots.items():
            if slot.player_id and slot.player_id in self.connections:
                await self.send_json(
                    slot.player_id,
                    {
                        "type": "room_state",
                        "room": room.to_room_dict_for_side(side),
                    },
                )

    async def broadcast_voice_state(self, room: Room) -> None:
        """Send lightweight voice-state snapshot to occupied slots without full room re-render."""
        payload = {
            "type": "voice_state_update",
            "roomId": room.id,
            "slots": {side: slot.voice_state for side, slot in room.slots.items()},
        }
        for slot in room.slots.values():
            if slot.player_id and slot.player_id in self.connections:
                await self.send_json(slot.player_id, payload)

    def online_players_snapshot(self, manager: RoomManager) -> list[dict[str, Any]]:
        players: list[dict[str, Any]] = []
        for pid in list(self.connections.keys()):
            nickname = manager.nicknames.get(pid) or f"Giocatore-{pid[:4]}"
            registered = bool(manager.registered_players.get(pid, False))
            found = manager.find_player_room(pid)
            players.append(
                {
                    "playerId": pid,
                    "nickname": nickname,
                    "registered": registered,
                    "roomId": found[0].id if found else None,
                    "location": found[0].name if found else "In Lobby",
                }
            )
        players.sort(key=lambda p: (not p["registered"], p["nickname"].lower()))
        return players

    async def broadcast_online_players(self, manager: RoomManager) -> None:
        payload = {
            "type": "online_players",
            "players": self.online_players_snapshot(manager),
        }
        for pid in list(self.connections.keys()):
            await self.send_json(pid, payload)


class AuthCredentials(BaseModel):
    """Payload for registration and login endpoints."""

    nickname: str
    password: str


def create_app(config: ServerConfig | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = config or load_config()
    app = FastAPI(title="La Boca Online")
    manager = RoomManager(num_rooms=cfg.num_rooms)
    hub = ConnectionHub()
    user_store = UserStore(cfg.db_path)
    token_manager = TokenManager(cfg.secret_path, env_secret=cfg.auth_secret)

    app.state.config = cfg
    app.state.manager = manager
    app.state.hub = hub
    app.state.user_store = user_store
    app.state.token_manager = token_manager

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "numRooms": cfg.num_rooms}

    @app.post("/api/auth/register")
    async def register_user(body: AuthCredentials) -> dict:
        ok, err, user = user_store.register(body.nickname, body.password)
        if not ok or user is None:
            status = 409 if err == "Questo nickname è già registrato." else 400
            raise HTTPException(status_code=status, detail=err or "Registrazione non riuscita.")
        token = token_manager.create_token(user.id, user.nickname)
        return {"token": token, "nickname": user.nickname, "registered": True}

    @app.post("/api/auth/login")
    async def login_user(body: AuthCredentials) -> dict:
        ok, err, user = user_store.authenticate(body.nickname, body.password)
        if not ok or user is None:
            raise HTTPException(status_code=401, detail=err or "Credenziali non valide.")
        token = token_manager.create_token(user.id, user.nickname)
        return {"token": token, "nickname": user.nickname, "registered": True}

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        player_id = ws.query_params.get("player_id") or str(uuid.uuid4())
        token = ws.query_params.get("token")
        await hub.connect(player_id, ws)

        # Authenticate via token if provided and valid
        authenticated_user = None
        if token:
            verified = token_manager.verify_token(token)
            if verified is not None:
                authenticated_user = user_store.get_user_by_id(verified[0])

        if authenticated_user is not None:
            manager.set_nickname(player_id, authenticated_user.nickname, registered=True)
        else:
            if player_id not in manager.nicknames or manager.registered_players.get(player_id):
                manager.set_nickname(player_id, f"Giocatore-{player_id[:4]}", registered=False)

        # Restore connection state if player was already in a room
        rejoined_room = manager.set_connection_state(player_id, True)
        await hub.send_json(
            player_id,
            {
                "type": "welcome",
                "playerId": player_id,
                "nickname": manager.nicknames.get(player_id),
                "registered": bool(manager.registered_players.get(player_id, False)),
                "rooms": manager.lobby_snapshot(),
                "onlinePlayers": hub.online_players_snapshot(manager),
                "iceServers": list(cfg.ice_servers),
            },
        )
        if rejoined_room is not None:
            await hub.broadcast_room(rejoined_room)
            await hub.broadcast_lobby(manager)
        await hub.broadcast_online_players(manager)

        try:
            while True:
                raw = await ws.receive_text()
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    await hub.send_json(player_id, {"type": "error", "message": "JSON non valido."})
                    continue

                msg_type = data.get("type")

                if msg_type == "set_nickname":
                    if manager.registered_players.get(player_id):
                        await hub.send_json(
                            player_id,
                            {"type": "error", "message": "Sei autenticato come utente registrato."},
                        )
                        continue
                    raw_nick = str(data.get("nickname", "")).strip()
                    if not raw_nick:
                        nick = manager.set_nickname(player_id, f"Giocatore-{player_id[:4]}", registered=False)
                    else:
                        ok_nick, nick_err, clean_nick = validate_nickname(raw_nick)
                        if not ok_nick:
                            await hub.send_json(
                                player_id,
                                {"type": "nickname_error", "code": "invalid", "message": nick_err},
                            )
                            continue
                        if user_store.is_nickname_registered(clean_nick):
                            await hub.send_json(
                                player_id,
                                {
                                    "type": "nickname_error",
                                    "code": "reserved",
                                    "nickname": clean_nick,
                                    "message": f"Il nickname '{clean_nick}' è registrato. Accedi con la password o scegline un altro.",
                                },
                            )
                            continue
                        nick = manager.set_nickname(player_id, clean_nick, registered=False)
                    await hub.send_json(player_id, {"type": "nickname_ack", "nickname": nick})
                    found = manager.find_player_room(player_id)
                    if found:
                        await hub.broadcast_room(found[0])
                    await hub.broadcast_lobby(manager)
                    await hub.broadcast_online_players(manager)

                elif msg_type == "authenticate":
                    tok = str(data.get("token", ""))
                    verified = token_manager.verify_token(tok)
                    user = user_store.get_user_by_id(verified[0]) if verified is not None else None
                    if user is None:
                        await hub.send_json(
                            player_id,
                            {"type": "error", "message": "Sessione non valida o scaduta."},
                        )
                        continue
                    manager.set_nickname(player_id, user.nickname, registered=True)
                    await hub.send_json(
                        player_id,
                        {"type": "auth_state", "nickname": user.nickname, "registered": True},
                    )
                    found = manager.find_player_room(player_id)
                    if found:
                        await hub.broadcast_room(found[0])
                    await hub.broadcast_lobby(manager)
                    await hub.broadcast_online_players(manager)

                elif msg_type == "logout":
                    guest_nick = f"Giocatore-{player_id[:4]}"
                    manager.set_nickname(player_id, guest_nick, registered=False)
                    await hub.send_json(
                        player_id,
                        {"type": "auth_state", "nickname": guest_nick, "registered": False},
                    )
                    found = manager.find_player_room(player_id)
                    if found:
                        await hub.broadcast_room(found[0])
                    await hub.broadcast_lobby(manager)
                    await hub.broadcast_online_players(manager)

                elif msg_type == "claim_slot":
                    room_id = str(data.get("roomId", ""))
                    side = data.get("side")
                    if side not in ("A", "B"):
                        await hub.send_json(player_id, {"type": "error", "message": "Slot non valido."})
                        continue
                    prev = manager.find_player_room(player_id)
                    ok, err = manager.claim_slot(player_id, room_id, side)
                    if not ok:
                        await hub.send_json(player_id, {"type": "error", "message": err})
                        continue
                    if prev and prev[0].id != room_id:
                        await hub.broadcast_room(prev[0])
                    room = manager.rooms[room_id]
                    await hub.broadcast_room(room)
                    await hub.broadcast_lobby(manager)
                    await hub.broadcast_online_players(manager)

                elif msg_type == "toggle_ready":
                    room = manager.toggle_ready(player_id, bool(data.get("ready", False)))
                    if room is not None:
                        await hub.broadcast_room(room)
                        await hub.broadcast_lobby(manager)

                elif msg_type == "leave_room":
                    room = manager.leave_room(player_id)
                    await hub.send_json(player_id, {"type": "left_room"})
                    if room is not None:
                        await hub.broadcast_room(room)
                        await hub.broadcast_lobby(manager)
                    await hub.broadcast_online_players(manager)

                elif msg_type == "select_piece":
                    room, err = manager.select_piece(player_id, str(data.get("pieceId", "")))
                    if err:
                        await hub.send_json(player_id, {"type": "error", "message": err})
                    if room is not None:
                        await hub.broadcast_room(room)

                elif msg_type == "move_piece":
                    room, err = manager.move_piece(
                        player_id,
                        str(data.get("pieceId", "")),
                        int(data.get("x", 0)),
                        int(data.get("y", 0)),
                    )
                    if err:
                        await hub.send_json(player_id, {"type": "error", "message": err})
                    if room is not None:
                        await hub.broadcast_room(room)

                elif msg_type == "rotate_piece":
                    action = str(data.get("action", ""))
                    if action not in (
                        "yaw_left",
                        "yaw_right",
                        "pitch_up",
                        "pitch_down",
                        "roll_cw",
                        "roll_ccw",
                    ):
                        await hub.send_json(player_id, {"type": "error", "message": "Azione non valida."})
                        continue
                    room, err = manager.rotate_piece(
                        player_id,
                        str(data.get("pieceId", "")),
                        action,  # type: ignore[arg-type]
                    )
                    if err:
                        await hub.send_json(player_id, {"type": "error", "message": err})
                    if room is not None:
                        await hub.broadcast_room(room)

                elif msg_type == "release_piece":
                    room, err = manager.release_piece(player_id, str(data.get("pieceId", "")))
                    if err:
                        await hub.send_json(player_id, {"type": "error", "message": err})
                    if room is not None:
                        await hub.broadcast_room(room)

                elif msg_type == "set_difficulty":
                    room, err = manager.set_next_difficulty(player_id, data.get("difficulty"))
                    if err:
                        await hub.send_json(player_id, {"type": "error", "message": err})
                    if room is not None:
                        await hub.broadcast_room(room)

                elif msg_type == "return_to_reserve":
                    room, err = manager.return_to_reserve(player_id, str(data.get("pieceId", "")))
                    if err:
                        await hub.send_json(player_id, {"type": "error", "message": err})
                    if room is not None:
                        await hub.broadcast_room(room)

                elif msg_type == "clear_base":
                    room = manager.clear_base(player_id)
                    if room is not None:
                        await hub.broadcast_room(room)

                elif msg_type == "finish_game":
                    room = manager.finish_game(player_id)
                    if room is not None:
                        await hub.broadcast_room(room)
                        await hub.broadcast_lobby(manager)

                elif msg_type == "show_solution":
                    room, err = manager.show_solution(player_id)
                    if err:
                        await hub.send_json(player_id, {"type": "error", "message": err})
                    if room is not None:
                        await hub.broadcast_room(room)

                elif msg_type == "play_again":
                    room = manager.play_again(player_id)
                    if room is not None:
                        await hub.broadcast_room(room)
                        await hub.broadcast_lobby(manager)

                elif msg_type == "chat_message":
                    raw_text = str(data.get("text", "")).strip()
                    low_text = raw_text.lower()
                    if low_text.startswith("/card ") or low_text.startswith("/carta "):
                        arg = raw_text.split(None, 1)[1].strip()
                        room, err = manager.start_specific_card(player_id, arg)
                        if err:
                            await hub.send_json(player_id, {"type": "error", "message": err})
                        elif room is not None:
                            await hub.broadcast_room(room)
                            await hub.broadcast_lobby(manager)
                        continue

                    room, chat_msg = manager.add_chat_message(player_id, raw_text)
                    if room is not None and chat_msg is not None:
                        for slot in room.slots.values():
                            if slot.player_id:
                                await hub.send_json(
                                    slot.player_id,
                                    {"type": "chat_message", "message": chat_msg},
                                )

                elif msg_type == "voice_status":
                    room, err = manager.set_voice_state(player_id, str(data.get("state", "")))
                    if err:
                        await hub.send_json(player_id, {"type": "error", "message": err})
                    elif room is not None:
                        await hub.broadcast_voice_state(room)

                elif msg_type == "voice_signal":
                    partner_info = manager.get_partner_player_id(player_id)
                    signal = data.get("signal")
                    if partner_info is None or not isinstance(signal, dict):
                        continue
                    if signal.get("kind") not in ("offer", "answer", "ice", "renegotiate"):
                        continue
                    _room, side, target_id = partner_info
                    if target_id and target_id in hub.connections:
                        await hub.send_json(
                            target_id,
                            {
                                "type": "voice_signal",
                                "fromSide": side,
                                "signal": signal,
                            },
                        )

        except WebSocketDisconnect:
            hub.disconnect(player_id)
            room = manager.set_connection_state(player_id, False)
            if room is not None:
                await hub.broadcast_room(room)
                await hub.broadcast_lobby(manager)
            await hub.broadcast_online_players(manager)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    cfg = load_config()
    uvicorn.run("server.main:app", host=cfg.host, port=cfg.port, reload=False)
