"""Unit and integration tests for La Boca Online."""

from __future__ import annotations

from fastapi.testclient import TestClient

from server.game_logic import (
    CARD_1,
    PIECE_DEFS,
    _build_card_1_solution,
    apply_gravity,
    check_victory,
    create_initial_pieces,
    has_overhang,
    place_or_move_piece,
    rotate_voxels,
)
from server.main import create_app
from server.room_manager import RoomManager


def test_eleven_standard_pieces():
    assert len(PIECE_DEFS) == 11
    ids = {p.id for p in PIECE_DEFS}
    assert len(ids) == 11


def test_rotations_four_times_identity():
    pieces = create_initial_pieces()
    for p in pieces.values():
        for action in ("yaw_left", "yaw_right", "pitch_up", "pitch_down", "roll_cw", "roll_ccw"):
            for side in ("A", "B"):
                v = p.voxels
                for _ in range(4):
                    v = rotate_voxels(v, action, side)  # type: ignore[arg-type]
                assert v == p.voxels


def test_gravity_and_no_interpenetration():
    pieces = create_initial_pieces()
    place_or_move_piece(pieces, "yellow_3", 0, 0)
    assert pieces["yellow_3"].z == 0

    # Place green_2 on top of yellow_3 at (0, 0) -> must stack at z = 1
    place_or_move_piece(pieces, "green_2", 0, 0)
    assert pieces["green_2"].z == 1

    # Move yellow_3 away -> green_2 stays at z = 1 until apply_gravity() is called
    place_or_move_piece(pieces, "yellow_3", 0, 2)
    assert pieces["green_2"].z == 1

    apply_gravity(pieces)
    assert pieces["green_2"].z == 0


def test_overhang_allowed_temporarily_but_blocks_victory():
    sol = _build_card_1_solution()
    assert not has_overhang(sol)
    assert check_victory(sol, CARD_1)

    # Create an overhang: yellow_3 resting only on brown_1 at (0, 0, 0) -> z=1, overhanging x=1,2
    pieces = create_initial_pieces()
    place_or_move_piece(pieces, "brown_1", 0, 0)
    place_or_move_piece(pieces, "yellow_3", 0, 0)
    apply_gravity(pieces)
    assert pieces["yellow_3"].z == 1
    assert has_overhang(pieces)
    assert not check_victory(pieces, CARD_1)


def test_card_1_solution_is_valid():
    sol = _build_card_1_solution()
    assert check_victory(sol, CARD_1)


def test_room_manager_lobby_and_start():
    mgr = RoomManager(num_rooms=4)
    assert len(mgr.rooms) == 4

    ok, _ = mgr.claim_slot("p1", "room-1", "A")
    assert ok
    ok, _ = mgr.claim_slot("p2", "room-1", "B")
    assert ok

    room = mgr.toggle_ready("p1", True)
    assert room is not None
    assert room.status == "waiting"

    room = mgr.toggle_ready("p2", True)
    assert room is not None
    assert room.status == "playing"


def test_websocket_end_to_end():
    app = create_app()
    client = TestClient(app)

    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["numRooms"] == 4

    with client.websocket_connect("/ws?player_id=p1") as ws1, client.websocket_connect(
        "/ws?player_id=p2"
    ) as ws2:
        w1 = ws1.receive_json()
        w2 = ws2.receive_json()
        assert w1["type"] == "welcome"
        assert w2["type"] == "welcome"
        assert len(w1["rooms"]) == 4

        ws1.send_json({"type": "set_nickname", "nickname": "Alice"})
        ws1.receive_json()  # nickname_ack

        ws1.send_json({"type": "claim_slot", "roomId": "room-1", "side": "A"})
        ws2.send_json({"type": "claim_slot", "roomId": "room-1", "side": "B"})

        # Drain until both are ready and start
        ws1.send_json({"type": "toggle_ready", "ready": True})
        ws2.send_json({"type": "toggle_ready", "ready": True})

        # Verify chat works
        ws1.send_json({"type": "chat_message", "text": "Ciao!"})
        found_chat = False
        for _ in range(15):
            msg = ws2.receive_json()
            if msg.get("type") == "chat_message":
                assert msg["message"]["text"] == "Ciao!"
                found_chat = True
                break
        assert found_chat


def test_finish_game_won_and_lost():
    from server.card_store import CardStore
    from server.game_logic import CARD_1

    mgr = RoomManager(num_rooms=1, card_store=CardStore([CARD_1]))
    mgr.claim_slot("p1", "room-1", "A")
    mgr.claim_slot("p2", "room-1", "B")
    mgr.toggle_ready("p1", True)
    room = mgr.toggle_ready("p2", True)
    assert room is not None and room.status == "playing"

    # Forcing finish with empty base -> lost
    room_lost = mgr.finish_game("p1")
    assert room_lost is not None
    assert room_lost.status == "lost"

    # Play again with exact CARD_1 solution -> won
    room2 = mgr.play_again("p1")
    assert room2 is not None and room2.status == "playing"
    room2.pieces = _build_card_1_solution()
    room_won = mgr.finish_game("p2")
    assert room_won is not None
    assert room_won.status == "won"


def test_no_auto_win_on_release_and_next_difficulty():
    from server.card_store import load_card_store
    from server.game_logic import CARD_1

    store = load_card_store()
    mgr = RoomManager(num_rooms=1, card_store=store)
    mgr.claim_slot("p1", "room-1", "A")
    mgr.claim_slot("p2", "room-1", "B")
    mgr.toggle_ready("p1", True)
    room = mgr.toggle_ready("p2", True)
    assert room is not None and room.status == "playing"

    # Even if pieces match the card, releasing a piece must NOT auto-win
    room.card = CARD_1
    room.pieces = _build_card_1_solution()
    room.pieces["brown_1"].locked_by = "A"
    room_after_rel, err = mgr.release_piece("p1", "brown_1")
    assert err is None and room_after_rel is not None
    assert room_after_rel.status == "playing"

    # Clicking Finito! (finish_game) verifies and wins
    room_won = mgr.finish_game("p1")
    assert room_won is not None and room_won.status == "won"

    # Setting next difficulty to "hard" draws a hard card on play_again
    _, err_d = mgr.set_next_difficulty("p1", "hard")
    assert err_d is None
    room_hard = mgr.play_again("p1")
    assert room_hard is not None
    assert room_hard.card.difficulty == "hard"
    assert room_hard.to_room_dict_for_side("A")["nextDifficulty"] == "hard"


def test_show_solution_only_when_lost_and_valid():
    from server.card_store import load_card_store

    store = load_card_store()
    mgr = RoomManager(num_rooms=1, card_store=store)
    mgr.claim_slot("p1", "room-1", "A")
    mgr.claim_slot("p2", "room-1", "B")
    mgr.toggle_ready("p1", True)
    room = mgr.toggle_ready("p2", True)
    assert room is not None and room.status == "playing"

    # Cannot show solution while playing
    _, err_play = mgr.show_solution("p1")
    assert err_play is not None
    assert "reference_solution" not in room.to_room_dict_for_side("A")["card"]

    # Lose the game by forcing finish on empty base
    room_lost = mgr.finish_game("p1")
    assert room_lost is not None and room_lost.status == "lost"

    # Now show_solution succeeds and places a valid winning structure on the board
    room_sol, err_sol = mgr.show_solution("p1")
    assert err_sol is None and room_sol is not None
    assert room_sol.showing_solution is True
    assert check_victory(room_sol.pieces, room_sol.card)


def test_start_specific_card_command():
    from server.card_store import load_card_store

    store = load_card_store()
    mgr = RoomManager(num_rooms=1, card_store=store)
    mgr.claim_slot("p1", "room-1", "A")
    mgr.claim_slot("p2", "room-1", "B")

    room, err = mgr.start_specific_card("p1", "37")
    assert err is None and room is not None
    assert room.status == "playing"
    assert room.card.id == "card-37"

    _, err_missing = mgr.start_specific_card("p1", "9999")
    assert err_missing is not None
