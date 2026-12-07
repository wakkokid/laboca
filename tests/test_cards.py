"""Pytest suite verifying invariants, solver consistency, and determinism for generated cards."""

from __future__ import annotations

import json
from pathlib import Path

from server.card_generator import (
    TOTAL_VOXELS,
    canonical_key,
    generate_deck,
    mirror_h,
    precompute_orbits,
    precompute_placements,
    solve_from_projections,
)
from server.game_logic import (
    GRID_SIZE,
    PIECE_DEFS,
    PieceState,
    compute_projections,
    has_overhang,
    normalize_voxels,
)

CARDS_JSON_PATH = Path(__file__).resolve().parent.parent / "server" / "cards.json"


def _load_deck() -> dict:
    assert CARDS_JSON_PATH.exists(), f"Missing {CARDS_JSON_PATH}"
    return json.loads(CARDS_JSON_PATH.read_text(encoding="utf-8"))


def _ref_to_pieces(ref_list: list[dict]) -> dict[str, PieceState]:
    pieces: dict[str, PieceState] = {}
    for entry in ref_list:
        pid = entry["piece_id"]
        vox = [tuple(v) for v in entry["voxels"]]
        min_x = min(v[0] for v in vox)
        min_y = min(v[1] for v in vox)
        min_z = min(v[2] for v in vox)
        pieces[pid] = PieceState(
            id=pid,
            voxels=normalize_voxels(vox),
            on_base=True,
            x=min_x,
            y=min_y,
            z=min_z,
        )
    return pieces


def test_schema_and_metadata():
    deck = _load_deck()
    assert deck["schema_version"] == 1
    assert deck["piece_count"] == len(PIECE_DEFS)
    cards = deck["cards"]
    assert len(cards) >= 30

    ids = [c["id"] for c in cards]
    assert len(ids) == len(set(ids))

    for card in cards:
        assert card["difficulty"] in {"easy", "medium", "hard"}
        h = card["height"]
        assert h in {3, 4}
        assert len(card["side_a"]) == h
        assert len(card["side_b"]) == h
        assert all(len(row) == GRID_SIZE for row in card["side_a"])
        assert all(len(row) == GRID_SIZE for row in card["side_b"])


def test_reference_solution_geometry():
    deck = _load_deck()
    orbits = precompute_orbits()
    orbit_shapes = {pid: {o.voxels for o in olist} for pid, olist in orbits.items()}
    expected_pids = {p.id for p in PIECE_DEFS}

    for card in deck["cards"]:
        h = card["height"]
        ref = card["reference_solution"]
        pids = {e["piece_id"] for e in ref}
        assert pids == expected_pids

        all_voxels: list[tuple[int, int, int]] = []
        for entry in ref:
            pid = entry["piece_id"]
            vox = [tuple(v) for v in entry["voxels"]]
            all_voxels.extend(vox)
            assert normalize_voxels(vox) in orbit_shapes[pid], f"{card['id']} piece {pid} not in orbit"

        assert len(all_voxels) == TOTAL_VOXELS
        assert len(set(all_voxels)) == TOTAL_VOXELS
        assert all(0 <= x < GRID_SIZE and 0 <= y < GRID_SIZE and 0 <= z < h for x, y, z in all_voxels)
        assert max(z for _, _, z in all_voxels) == h - 1

        pieces = _ref_to_pieces(ref)
        assert has_overhang(pieces) is False


def test_projections_match():
    deck = _load_deck()
    for card in deck["cards"]:
        pieces = _ref_to_pieces(card["reference_solution"])
        proj_a, proj_b = compute_projections(pieces, card["height"])
        assert proj_a == card["side_a"], f"{card['id']} side_a mismatch"
        assert proj_b == card["side_b"], f"{card['id']} side_b mismatch"


def test_silhouette_mirror_invariant():
    deck = _load_deck()
    for card in deck["cards"]:
        sa = card["side_a"]
        sb = card["side_b"]
        for r in range(card["height"]):
            for c in range(GRID_SIZE):
                assert (sa[r][c] is None) == (sb[r][GRID_SIZE - 1 - c] is None)


def test_canonical_uniqueness_and_quality():
    deck = _load_deck()
    seen = set()
    for card in deck["cards"]:
        sa = card["side_a"]
        sb = card["side_b"]
        ck = canonical_key(sa, sb)
        assert ck not in seen, f"Duplicate canonical key on {card['id']}"
        seen.add(ck)
        assert sa != mirror_h(sb), f"Degenerate symmetric card {card['id']}"


def test_solver_consistency_sample():
    deck = _load_deck()
    orbits = precompute_orbits()
    all_placements = precompute_placements(orbits)

    sample: list[dict] = []
    for tier in ("easy", "medium", "hard"):
        tier_cards = [c for c in deck["cards"] if c["difficulty"] == tier]
        sample.extend(tier_cards[:3])
    assert len(sample) > 0

    for card in sample:
        res = solve_from_projections(card["side_a"], card["side_b"], all_placements)
        assert not res.timed_out
        assert len(res.solutions) == card["metrics"]["solution_count"]
        ref_sig = frozenset(
            (e["piece_id"], frozenset(tuple(v) for v in e["voxels"]))
            for e in card["reference_solution"]
        )
        sol_sigs = {
            frozenset((p.piece_id, p.voxels) for p in sol)
            for sol in res.solutions
        }
        assert ref_sig in sol_sigs, f"{card['id']} reference_solution not found by solver"


def test_generator_determinism_smoke():
    d1 = generate_deck(target_easy=1, target_medium=1, target_hard=1, pool_size=25, seed=123, preserve_card_1=False)
    d2 = generate_deck(target_easy=1, target_medium=1, target_hard=1, pool_size=25, seed=123, preserve_card_1=False)
    assert d1 == d2


def test_card_store_and_room_manager_anti_repeat(tmp_path: Path):
    from server.card_store import CardStore, load_card_store
    from server.room_manager import RoomManager

    store = load_card_store()
    assert len(store.cards) == 50

    # Ensure shuffle bag draws all cards without repeats before resetting
    small_store = CardStore(store.cards[:3], seed=7)
    recent: list[str] = []
    drawn = [small_store.draw_card(recent_ids=recent).id for _ in range(3)]
    assert len(set(drawn)) == 3
    # Fourth draw avoids the immediately preceding card
    fourth = small_store.draw_card(recent_ids=recent).id
    assert fourth != drawn[-1]

    # RoomManager draws cards and never leaks reference_solution to clients
    mgr = RoomManager(num_rooms=1, card_store=store)
    mgr.claim_slot("p1", "room-1", "A")
    mgr.claim_slot("p2", "room-1", "B")
    mgr.toggle_ready("p1", True)
    room = mgr.toggle_ready("p2", True)
    assert room is not None and room.status == "playing"
    first_id = room.card.id
    payload = room.to_room_dict_for_side("A")
    assert "reference_solution" not in payload["card"]
    assert payload["card"]["difficulty"] in {"easy", "medium", "hard"}

    room2 = mgr.play_again("p1")
    assert room2 is not None
    assert room2.card.id != first_id
