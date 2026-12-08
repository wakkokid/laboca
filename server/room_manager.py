"""In-memory room, slot, chat, and cooperative game session management."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Literal

from server.card_store import CardStore, load_card_store
from server.game_logic import (
    CARD_1,
    Card,
    PieceState,
    RotationAction,
    Side,
    _build_card_1_solution,
    apply_gravity,
    check_victory,
    create_initial_pieces,
    normalize_voxels,
    place_or_move_piece,
    rotate_voxels,
)


VoiceState = Literal["off", "listen_only", "muted", "speaking"]
VALID_VOICE_STATES: tuple[str, ...] = ("off", "listen_only", "muted", "speaking")


@dataclass
class SlotState:
    """One of the two player slots (Side A or Side B) in a room."""

    side: Side
    player_id: str | None = None
    nickname: str | None = None
    registered: bool = False
    ready: bool = False
    connected: bool = False
    voice_state: VoiceState = "off"

    def to_dict(self) -> dict[str, Any]:
        return {
            "side": self.side,
            "playerId": self.player_id,
            "nickname": self.nickname,
            "registered": self.registered,
            "ready": self.ready,
            "connected": self.connected,
            "voiceState": self.voice_state,
        }


@dataclass
class Room:
    """A cooperative 2-player game room."""

    id: str
    name: str
    slots: dict[Side, SlotState] = field(
        default_factory=lambda: {"A": SlotState("A"), "B": SlotState("B")}
    )
    status: str = "waiting"  # "waiting" | "playing" | "won"
    pieces: dict[str, PieceState] = field(default_factory=create_initial_pieces)
    card: Card = CARD_1
    started_at: float | None = None
    elapsed_seconds: float | None = None
    chat: list[dict[str, Any]] = field(default_factory=list)
    recent_card_ids: list[str] = field(default_factory=list)
    next_difficulty: str | None = None
    showing_solution: bool = False

    def get_player_side(self, player_id: str) -> Side | None:
        for side, slot in self.slots.items():
            if slot.player_id == player_id:
                return side
        return None

    def to_lobby_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "status": self.status,
            "slots": {s: slot.to_dict() for s, slot in self.slots.items()},
        }

    def to_room_dict_for_side(self, side: Side) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "status": self.status,
            "mySide": side,
            "slots": {s: slot.to_dict() for s, slot in self.slots.items()},
            "pieces": [p.to_dict() for p in self.pieces.values()],
            "card": self.card.to_dict_for_side(side),
            "nextDifficulty": self.next_difficulty or "random",
            "showingSolution": self.showing_solution,
            "startedAt": self.started_at,
            "elapsedSeconds": self.elapsed_seconds,
            "chat": self.chat[-100:],
        }

    def start_game(self, card: Card | None = None) -> None:
        if card is not None:
            self.card = card
        self.status = "playing"
        self.showing_solution = False
        self.pieces = create_initial_pieces()
        self.started_at = time.time()
        self.elapsed_seconds = None

    def reset_to_waiting(self) -> None:
        self.status = "waiting"
        self.showing_solution = False
        self.pieces = create_initial_pieces()
        self.started_at = None
        self.elapsed_seconds = None
        for slot in self.slots.values():
            slot.ready = False


class RoomManager:
    """Manages all configurable rooms and player sessions."""

    def __init__(self, num_rooms: int = 4, card_store: CardStore | None = None) -> None:
        self.card_store = card_store or load_card_store()
        self.rooms: dict[str, Room] = {
            f"room-{i}": Room(id=f"room-{i}", name=f"Stanza {i}")
            for i in range(1, num_rooms + 1)
        }
        self.nicknames: dict[str, str] = {}
        self.registered_players: dict[str, bool] = {}

    def set_nickname(self, player_id: str, nickname: str, registered: bool = False) -> str:
        clean = nickname.strip()[:24] or f"Giocatore-{player_id[:4]}"
        self.nicknames[player_id] = clean
        self.registered_players[player_id] = registered
        for room in self.rooms.values():
            for slot in room.slots.values():
                if slot.player_id == player_id:
                    slot.nickname = clean
                    slot.registered = registered
        return clean

    def find_player_room(self, player_id: str) -> tuple[Room, Side] | None:
        for room in self.rooms.values():
            side = room.get_player_side(player_id)
            if side is not None:
                return room, side
        return None

    def lobby_snapshot(self) -> list[dict[str, Any]]:
        return [r.to_lobby_dict() for r in self.rooms.values()]

    def claim_slot(self, player_id: str, room_id: str, side: Side) -> tuple[bool, str | None]:
        room = self.rooms.get(room_id)
        if room is None:
            return False, "Stanza non trovata."
        target_slot = room.slots.get(side)
        if target_slot is None:
            return False, "Slot non valido."

        if target_slot.player_id is not None and target_slot.player_id != player_id:
            return False, "Questo slot è già occupato."

        # Leave any previous slot held by this player
        current = self.find_player_room(player_id)
        if current is not None:
            prev_room, prev_side = current
            if prev_room.id == room_id and prev_side == side:
                target_slot.connected = True
                return True, None
            self.leave_room(player_id)

        target_slot.player_id = player_id
        target_slot.nickname = self.nicknames.get(player_id, f"Giocatore-{player_id[:4]}")
        target_slot.registered = bool(self.registered_players.get(player_id, False))
        target_slot.ready = False
        target_slot.connected = True
        target_slot.voice_state = "off"
        return True, None

    def toggle_ready(self, player_id: str, ready: bool) -> Room | None:
        found = self.find_player_room(player_id)
        if found is None:
            return None
        room, side = found
        if room.status != "waiting":
            return room
        room.slots[side].ready = bool(ready)
        if (
            room.slots["A"].player_id is not None
            and room.slots["B"].player_id is not None
            and room.slots["A"].ready
            and room.slots["B"].ready
        ):
            next_card = self.card_store.draw_card(
                recent_ids=room.recent_card_ids,
                difficulty=room.next_difficulty,
            )
            room.start_game(next_card)
        return room

    def leave_room(self, player_id: str) -> Room | None:
        found = self.find_player_room(player_id)
        if found is None:
            return None
        room, side = found
        slot = room.slots[side]
        slot.player_id = None
        slot.nickname = None
        slot.registered = False
        slot.ready = False
        slot.connected = False
        slot.voice_state = "off"

        # Unlock any piece locked by this side
        for piece in room.pieces.values():
            if piece.locked_by == side:
                piece.locked_by = None

        if room.status in ("playing", "won", "lost"):
            room.reset_to_waiting()
        return room

    def set_connection_state(self, player_id: str, connected: bool) -> Room | None:
        found = self.find_player_room(player_id)
        if found is None:
            return None
        room, side = found
        room.slots[side].connected = connected
        if not connected:
            room.slots[side].voice_state = "off"
        return room

    def get_partner_player_id(self, player_id: str) -> tuple[Room, Side, str | None] | None:
        """Return (room, caller_side, partner_player_id) for the player's current room."""
        found = self.find_player_room(player_id)
        if found is None:
            return None
        room, side = found
        other_side: Side = "B" if side == "A" else "A"
        return room, side, room.slots[other_side].player_id

    def set_voice_state(self, player_id: str, state: str) -> tuple[Room | None, str | None]:
        """Update a slot's voice state after validating room occupancy and state name."""
        found = self.find_player_room(player_id)
        if found is None:
            return None, "Non sei in una stanza."
        room, side = found
        if state not in VALID_VOICE_STATES:
            return room, "Stato voice chat non valido."
        if state != "off" and not (room.slots["A"].player_id and room.slots["B"].player_id):
            return room, "Servono entrambi i giocatori nella stanza per attivare la voice chat."
        room.slots[side].voice_state = state  # type: ignore[assignment]
        return room, None

    def select_piece(self, player_id: str, piece_id: str) -> tuple[Room | None, str | None]:
        found = self.find_player_room(player_id)
        if found is None:
            return None, "Non sei in una stanza."
        room, side = found
        if room.status != "playing":
            return room, "La partita non è in corso."
        piece = room.pieces.get(piece_id)
        if piece is None:
            return room, "Pezzo non trovato."
        if piece.locked_by is not None and piece.locked_by != side:
            return room, "Pezzo già in manipolazione dall'altro giocatore."

        for p in room.pieces.values():
            if p.locked_by == side and p.id != piece_id:
                p.locked_by = None
        piece.locked_by = side
        return room, None

    def move_piece(self, player_id: str, piece_id: str, x: int, y: int) -> tuple[Room | None, str | None]:
        found = self.find_player_room(player_id)
        if found is None:
            return None, "Non sei in una stanza."
        room, side = found
        if room.status != "playing":
            return room, "La partita non è in corso."
        piece = room.pieces.get(piece_id)
        if piece is None:
            return room, "Pezzo non trovato."
        if piece.locked_by is not None and piece.locked_by != side:
            return room, "Pezzo bloccato dall'altro giocatore."

        # Auto-lock if player started dragging directly
        for p in room.pieces.values():
            if p.locked_by == side and p.id != piece_id:
                p.locked_by = None
        piece.locked_by = side
        place_or_move_piece(room.pieces, piece_id, int(x), int(y))
        return room, None

    def rotate_piece(
        self,
        player_id: str,
        piece_id: str,
        action: RotationAction,
    ) -> tuple[Room | None, str | None]:
        found = self.find_player_room(player_id)
        if found is None:
            return None, "Non sei in una stanza."
        room, side = found
        if room.status != "playing":
            return room, "La partita non è in corso."
        piece = room.pieces.get(piece_id)
        if piece is None:
            return room, "Pezzo non trovato."
        if piece.locked_by is not None and piece.locked_by != side:
            return room, "Pezzo bloccato dall'altro giocatore."

        piece.locked_by = side
        piece.voxels = rotate_voxels(piece.voxels, action, side)
        if piece.on_base:
            place_or_move_piece(room.pieces, piece_id, piece.x, piece.y)
        return room, None

    def release_piece(self, player_id: str, piece_id: str) -> tuple[Room | None, str | None]:
        found = self.find_player_room(player_id)
        if found is None:
            return None, "Non sei in una stanza."
        room, side = found
        if room.status != "playing":
            return room, "La partita non è in corso."
        piece = room.pieces.get(piece_id)
        if piece is None:
            return room, "Pezzo non trovato."
        if piece.locked_by not in (None, side):
            return room, "Pezzo bloccato dall'altro giocatore."

        piece.locked_by = None
        apply_gravity(room.pieces)
        return room, None

    def return_to_reserve(self, player_id: str, piece_id: str) -> tuple[Room | None, str | None]:
        found = self.find_player_room(player_id)
        if found is None:
            return None, "Non sei in una stanza."
        room, side = found
        if room.status != "playing":
            return room, "La partita non è in corso."
        piece = room.pieces.get(piece_id)
        if piece is None:
            return room, "Pezzo non trovato."
        if piece.locked_by not in (None, side):
            return room, "Pezzo bloccato dall'altro giocatore."

        piece.on_base = False
        piece.x = 0
        piece.y = 0
        piece.z = 0
        piece.locked_by = None
        apply_gravity(room.pieces)
        return room, None

    def clear_base(self, player_id: str) -> Room | None:
        found = self.find_player_room(player_id)
        if found is None:
            return None
        room, _ = found
        if room.status != "playing":
            return room
        room.pieces = create_initial_pieces()
        return room

    def finish_game(self, player_id: str) -> Room | None:
        """Force victory verification; if the board does not match the card, the game is lost."""
        found = self.find_player_room(player_id)
        if found is None:
            return None
        room, _ = found
        if room.status != "playing":
            return room

        for piece in room.pieces.values():
            piece.locked_by = None
        apply_gravity(room.pieces)

        if room.started_at is not None:
            room.elapsed_seconds = round(time.time() - room.started_at, 1)

        if check_victory(room.pieces, room.card):
            room.status = "won"
        else:
            room.status = "lost"
        return room

    def show_solution(self, player_id: str) -> tuple[Room | None, str | None]:
        """Place the card's reference solution onto the board after a lost game."""
        found = self.find_player_room(player_id)
        if found is None:
            return None, "Non sei in una stanza."
        room, _ = found
        if room.status != "lost":
            return room, "La soluzione è disponibile solo a partita persa."

        ref = room.card.reference_solution
        if ref:
            pieces = create_initial_pieces()
            for entry in ref:
                pid = str(entry["piece_id"])
                if pid not in pieces:
                    continue
                vox = [tuple(int(c) for c in v) for v in entry["voxels"]]
                min_x = min(v[0] for v in vox)
                min_y = min(v[1] for v in vox)
                min_z = min(v[2] for v in vox)
                st = pieces[pid]
                st.voxels = normalize_voxels(vox)  # type: ignore[arg-type]
                st.on_base = True
                st.x, st.y, st.z = min_x, min_y, min_z
                st.locked_by = None
            room.pieces = pieces
        elif room.card.id == "card-1":
            room.pieces = _build_card_1_solution()
        else:
            return room, "Soluzione non disponibile per questa carta."

        room.showing_solution = True
        return room, None

    def start_specific_card(self, player_id: str, card_spec: str) -> tuple[Room | None, str | None]:
        """Start a specific card by number (e.g. '37') or id (e.g. 'card-37')."""
        found = self.find_player_room(player_id)
        if found is None:
            return None, "Non sei in una stanza."
        room, _ = found
        if not (room.slots["A"].player_id and room.slots["B"].player_id):
            return room, "Servono entrambi i giocatori nella stanza per caricare una carta."

        raw = card_spec.strip().lower().lstrip("#")
        card_id = f"card-{raw}" if raw.isdigit() else raw
        card = self.card_store.get(card_id)
        if card is None:
            return room, f"Carta '{card_id}' non trovata."

        room.start_game(card)
        if card.id not in room.recent_card_ids:
            room.recent_card_ids.append(card.id)
        return room, None

    def set_next_difficulty(self, player_id: str, difficulty: str | None) -> tuple[Room | None, str | None]:
        found = self.find_player_room(player_id)
        if found is None:
            return None, "Non sei in una stanza."
        room, _ = found
        if difficulty in (None, "", "random"):
            room.next_difficulty = None
        elif difficulty in ("easy", "medium", "hard"):
            room.next_difficulty = difficulty
        else:
            return room, "Difficoltà non valida."
        return room, None

    def play_again(self, player_id: str) -> Room | None:
        found = self.find_player_room(player_id)
        if found is None:
            return None
        room, _ = found
        if room.slots["A"].player_id and room.slots["B"].player_id:
            next_card = self.card_store.draw_card(
                recent_ids=room.recent_card_ids,
                difficulty=room.next_difficulty,
            )
            room.start_game(next_card)
        return room

    def add_chat_message(self, player_id: str, text: str) -> tuple[Room | None, dict[str, Any] | None]:
        found = self.find_player_room(player_id)
        if found is None:
            return None, None
        room, side = found
        clean_text = text.strip()[:500]
        if not clean_text:
            return room, None
        msg = {
            "sender": room.slots[side].nickname or f"Giocatore {side}",
            "side": side,
            "text": clean_text,
            "ts": int(time.time() * 1000),
        }
        room.chat.append(msg)
        if len(room.chat) > 100:
            room.chat = room.chat[-100:]
        return room, msg
