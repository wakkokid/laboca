"""FastAPI application and WebSocket server for La Boca Online."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from server.config import load_config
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


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = load_config()
    app = FastAPI(title="La Boca Online")
    manager = RoomManager(num_rooms=cfg.num_rooms)
    hub = ConnectionHub()

    app.state.config = cfg
    app.state.manager = manager
    app.state.hub = hub

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "numRooms": cfg.num_rooms}

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        player_id = ws.query_params.get("player_id") or str(uuid.uuid4())
        await hub.connect(player_id, ws)

        # Restore connection state if player was already in a room
        rejoined_room = manager.set_connection_state(player_id, True)
        await hub.send_json(
            player_id,
            {
                "type": "welcome",
                "playerId": player_id,
                "nickname": manager.nicknames.get(player_id),
                "rooms": manager.lobby_snapshot(),
            },
        )
        if rejoined_room is not None:
            await hub.broadcast_room(rejoined_room)
            await hub.broadcast_lobby(manager)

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
                    nick = manager.set_nickname(player_id, str(data.get("nickname", "")))
                    await hub.send_json(player_id, {"type": "nickname_ack", "nickname": nick})
                    found = manager.find_player_room(player_id)
                    if found:
                        await hub.broadcast_room(found[0])
                    await hub.broadcast_lobby(manager)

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
                        if room.status == "won":
                            await hub.broadcast_lobby(manager)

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

                elif msg_type == "play_again":
                    room = manager.play_again(player_id)
                    if room is not None:
                        await hub.broadcast_room(room)
                        await hub.broadcast_lobby(manager)

                elif msg_type == "chat_message":
                    room, chat_msg = manager.add_chat_message(player_id, str(data.get("text", "")))
                    if room is not None and chat_msg is not None:
                        for slot in room.slots.values():
                            if slot.player_id:
                                await hub.send_json(
                                    slot.player_id,
                                    {"type": "chat_message", "message": chat_msg},
                                )

        except WebSocketDisconnect:
            hub.disconnect(player_id)
            room = manager.set_connection_state(player_id, False)
            if room is not None:
                await hub.broadcast_room(room)
                await hub.broadcast_lobby(manager)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    cfg = load_config()
    uvicorn.run("server.main:app", host=cfg.host, port=cfg.port, reload=False)
