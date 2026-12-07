"""Offline card generator, inverse solver, difficulty scorer, and deck selector."""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from server.game_logic import (
    CARD_1,
    GRID_SIZE,
    PIECE_DEF_BY_ID,
    PIECE_DEFS,
    PieceState,
    RotationAction,
    _build_card_1_solution,
    compute_projections,
    create_initial_pieces,
    has_overhang,
    normalize_voxels,
    rotate_voxels,
)

Voxel = tuple[int, int, int]
Grid2D = list[list[str | None]]

ALLOWED_HEIGHTS = (3, 4)
MAX_HEIGHT = 4
TOTAL_VOXELS = sum(len(p.base_voxels) for p in PIECE_DEFS)
ROTATION_ACTIONS: tuple[RotationAction, ...] = (
    "yaw_left",
    "yaw_right",
    "pitch_up",
    "pitch_down",
    "roll_cw",
    "roll_ccw",
)

MAX_SOLUTIONS = 50
MAX_SOLVER_NODES = 150_000


@dataclass(frozen=True)
class PieceOrientation:
    """One unique 3D orientation of a piece reachable via proper 90-deg rotations."""

    piece_id: str
    color: str
    voxels: tuple[Voxel, ...]
    dx: int
    dy: int
    dz: int
    is_vertical: bool


@dataclass(frozen=True)
class Placement:
    """One concrete placement of a piece in the 4x4x4 volume."""

    piece_id: str
    color: str
    orientation_idx: int
    origin: Voxel
    voxels: frozenset[Voxel]
    mask: int = 0


def _voxels_mask(voxels: frozenset[Voxel] | tuple[Voxel, ...]) -> int:
    m = 0
    for x, y, z in voxels:
        m |= 1 << ((z << 4) | (y << 2) | x)
    return m


@dataclass
class CardMetrics:
    """Objective difficulty and structural metrics for a generated card."""

    height: int
    solution_count: int
    solver_truncated: bool
    hidden_pieces: int
    hidden_piece_ids: list[str]
    occluded_voxel_ratio: float
    one_sided_pieces: int
    asymmetric_ray_ratio: float
    vertical_pieces: int
    bridge_pieces: int
    scores: dict[str, float]


def precompute_orbits() -> dict[str, list[PieceOrientation]]:
    """Compute all unique proper 3D orientations for every piece in PIECE_DEFS."""
    orbits: dict[str, list[PieceOrientation]] = {}
    for pdef in PIECE_DEFS:
        start = normalize_voxels(pdef.base_voxels)
        seen: set[tuple[Voxel, ...]] = {start}
        queue: deque[tuple[Voxel, ...]] = deque([start])
        raw_shapes: list[tuple[Voxel, ...]] = []

        while queue:
            cur = queue.popleft()
            raw_shapes.append(cur)
            for action in ROTATION_ACTIONS:
                nxt = rotate_voxels(cur, action, "A")
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)

        raw_shapes.sort()
        dims = [
            (
                max(v[0] for v in s) + 1,
                max(v[1] for v in s) + 1,
                max(v[2] for v in s) + 1,
            )
            for s in raw_shapes
        ]
        min_dz = min(d[2] for d in dims)
        orbits[pdef.id] = [
            PieceOrientation(
                piece_id=pdef.id,
                color=pdef.hex_color,
                voxels=shape,
                dx=dx,
                dy=dy,
                dz=dz,
                is_vertical=(dz > min_dz),
            )
            for shape, (dx, dy, dz) in zip(raw_shapes, dims)
        ]
    return orbits


def precompute_placements(
    orbits: dict[str, list[PieceOrientation]],
    max_height: int = MAX_HEIGHT,
) -> dict[str, list[Placement]]:
    """Pre-compute all legal placements inside the 4x4xmax_height grid."""
    placements: dict[str, list[Placement]] = {}
    for pid, ori_list in orbits.items():
        plist: list[Placement] = []
        for ori_idx, ori in enumerate(ori_list):
            if ori.dz > max_height:
                continue
            for ox in range(GRID_SIZE - ori.dx + 1):
                for oy in range(GRID_SIZE - ori.dy + 1):
                    for oz in range(max_height - ori.dz + 1):
                        vox = frozenset((ox + dx, oy + dy, oz + dz) for dx, dy, dz in ori.voxels)
                        plist.append(
                            Placement(
                                piece_id=pid,
                                color=ori.color,
                                orientation_idx=ori_idx,
                                origin=(ox, oy, oz),
                                voxels=vox,
                                mask=_voxels_mask(vox),
                            )
                        )
        placements[pid] = plist
    return placements


def sample_heightmap(rng: random.Random, profile: str) -> tuple[list[list[int]], int]:
    """Sample a 4x4 heightmap grid summing to TOTAL_VOXELS with max == 3 or 4."""
    h_target = 3 if profile == "compact" else 4
    if profile == "compact":
        zeros_target = rng.randint(4, 7)
        max_target = rng.randint(2, 4)
    elif profile == "stepped":
        zeros_target = rng.randint(5, 8)
        max_target = rng.randint(1, 3)
    else:  # skyline
        zeros_target = rng.randint(7, 10)
        max_target = rng.randint(2, 4)

    # Start near-uniform summing to TOTAL_VOXELS
    base_val = TOTAL_VOXELS // 16
    cells = [base_val] * 16
    rem = TOTAL_VOXELS - sum(cells)
    for idx in rng.sample(range(16), rem):
        cells[idx] += 1

    # Perturb via +1 / -1 transfers preserving sum == TOTAL_VOXELS
    for _ in range(180):
        cur_zeros = sum(1 for c in cells if c == 0)
        cur_max = sum(1 for c in cells if c == h_target)

        donors = [i for i, c in enumerate(cells) if c > 0]
        receivers = [i for i, c in enumerate(cells) if c < h_target]
        if not donors or not receivers:
            break

        # Bias donor/receiver selection toward profile targets
        if cur_zeros < zeros_target:
            low = [i for i in donors if cells[i] == 1]
            if low and rng.random() < 0.7:
                donors = low
        elif cur_zeros > zeros_target:
            non_zero_receivers = [i for i in receivers if cells[i] == 0]
            if non_zero_receivers and rng.random() < 0.7:
                receivers = non_zero_receivers

        if cur_max < max_target:
            near_max = [i for i in receivers if cells[i] == h_target - 1]
            if near_max and rng.random() < 0.7:
                receivers = near_max
        elif cur_max > max_target:
            at_max = [i for i in donors if cells[i] == h_target]
            if at_max and rng.random() < 0.7:
                donors = at_max

        d = rng.choice(donors)
        r = rng.choice(receivers)
        if d == r:
            continue
        cells[d] -= 1
        cells[r] += 1

    # Guarantee max(cells) == h_target while preserving sum == TOTAL_VOXELS
    if max(cells) < h_target:
        while max(cells) < h_target:
            r = max(range(16), key=lambda i: cells[i])
            donors = [i for i in range(16) if i != r and cells[i] > 0]
            d = rng.choice(donors)
            cells[r] += 1
            cells[d] -= 1

    rng.shuffle(cells)
    grid = [cells[x * 4 : (x + 1) * 4] for x in range(4)]
    assert sum(sum(col) for col in grid) == TOTAL_VOXELS
    assert max(max(col) for col in grid) == h_target
    return grid, h_target


def heightmap_to_volume(grid: list[list[int]]) -> frozenset[Voxel]:
    """Convert a 4x4 heightmap into an overhang-free set of target voxels."""
    return frozenset(
        (x, y, z)
        for x in range(4)
        for y in range(4)
        for z in range(grid[x][y])
    )


def tile_volume(
    target_volume: frozenset[Voxel],
    all_placements: dict[str, list[Placement]],
    rng: random.Random,
    max_nodes: int = 4_000,
) -> list[Placement] | None:
    """Exact-cover 3D tiling of target_volume using all 11 pieces with MRV."""
    valid_by_piece = {
        pid: [p for p in plist if p.voxels.issubset(target_volume)]
        for pid, plist in all_placements.items()
    }
    if any(len(plist) == 0 for plist in valid_by_piece.values()):
        return None

    by_voxel: dict[Voxel, list[Placement]] = {v: [] for v in target_volume}
    for plist in valid_by_piece.values():
        for p in plist:
            for v in p.voxels:
                by_voxel[v].append(p)

    nodes = 0
    used_pieces: set[str] = set()
    covered: set[Voxel] = set()
    chosen: list[Placement] = []

    def backtrack() -> bool:
        nonlocal nodes
        if len(covered) == len(target_volume):
            return True
        nodes += 1
        if nodes > max_nodes:
            return False

        best_candidates: list[Placement] | None = None
        for v in target_volume:
            if v in covered:
                continue
            cands = [
                p
                for p in by_voxel[v]
                if p.piece_id not in used_pieces and p.voxels.isdisjoint(covered)
            ]
            if not cands:
                return False
            if best_candidates is None or len(cands) < len(best_candidates):
                best_candidates = cands
                if len(best_candidates) == 1:
                    break

        assert best_candidates is not None
        rng.shuffle(best_candidates)
        for p in best_candidates:
            used_pieces.add(p.piece_id)
            covered.update(p.voxels)
            chosen.append(p)
            if backtrack():
                return True
            chosen.pop()
            covered.difference_update(p.voxels)
            used_pieces.remove(p.piece_id)
        return False

    if backtrack():
        return chosen
    return None


def placements_to_pieces(
    placements: list[Placement],
    orbits: dict[str, list[PieceOrientation]],
) -> dict[str, PieceState]:
    """Convert a list of Placement objects to a PieceState dictionary."""
    pieces = create_initial_pieces()
    for pl in placements:
        ori = orbits[pl.piece_id][pl.orientation_idx]
        st = pieces[pl.piece_id]
        st.voxels = ori.voxels
        st.on_base = True
        st.x, st.y, st.z = pl.origin
    return pieces


def pieces_to_placements(
    pieces: dict[str, PieceState],
    orbits: dict[str, list[PieceOrientation]],
) -> list[Placement]:
    """Convert a PieceState dictionary into Placement objects."""
    result: list[Placement] = []
    for pid, st in pieces.items():
        if not st.on_base:
            continue
        norm = normalize_voxels(st.voxels)
        ori_idx = next(
            i for i, ori in enumerate(orbits[pid]) if ori.voxels == norm
        )
        vox = frozenset(st.world_voxels())
        result.append(
            Placement(
                piece_id=pid,
                color=st.definition.hex_color,
                orientation_idx=ori_idx,
                origin=(st.x, st.y, st.z),
                voxels=vox,
                mask=_voxels_mask(vox),
            )
        )
    return result


@dataclass
class SolverResult:
    """Output of the inverse solver from (side_a, side_b)."""

    solutions: list[list[Placement]]
    truncated: bool
    timed_out: bool
    nodes: int


def solve_from_projections(
    side_a: Grid2D,
    side_b: Grid2D,
    all_placements: dict[str, list[Placement]],
    max_solutions: int = MAX_SOLUTIONS,
    max_nodes: int = MAX_SOLVER_NODES,
) -> SolverResult:
    """Find all distinct 3D overhang-free placements matching (side_a, side_b)."""
    height = len(side_a)
    if len(side_b) != height:
        return SolverResult([], truncated=False, timed_out=False, nodes=0)

    # 1. Static pruning: build FORBIDDEN voxels and bitmask
    forbidden: set[Voxel] = set()
    non_empty_rays: list[tuple[int, int, str, str, tuple[int, int, int, int], int]] = []
    for z in range(height):
        for x in range(GRID_SIZE):
            c_a = side_a[z][x]
            c_b = side_b[z][GRID_SIZE - 1 - x]
            if (c_a is None) != (c_b is None):
                return SolverResult([], truncated=False, timed_out=False, nodes=0)
            if c_a is None:
                for y in range(GRID_SIZE):
                    forbidden.add((x, y, z))
            else:
                assert c_b is not None
                b0 = (z << 4) | x
                b1 = b0 | 4
                b2 = b0 | 8
                b3 = b0 | 12
                rmask = (1 << b0) | (1 << b1) | (1 << b2) | (1 << b3)
                non_empty_rays.append((x, z, c_a, c_b, (b0, b1, b2, b3), rmask))

    # Upward anti-overhang closure
    for x in range(GRID_SIZE):
        for y in range(GRID_SIZE):
            blocked = False
            for z in range(height):
                if (x, y, z) in forbidden:
                    blocked = True
                elif blocked:
                    forbidden.add((x, y, z))

    forbidden_mask = _voxels_mask(tuple(forbidden))

    # Color -> piece_ids map built dynamically from PIECE_DEFS
    color_to_pieces: dict[str, list[str]] = {}
    for pdef in PIECE_DEFS:
        color_to_pieces.setdefault(pdef.hex_color, []).append(pdef.id)

    for _, _, c_a, c_b, _, _ in non_empty_rays:
        if c_a not in color_to_pieces or c_b not in color_to_pieces:
            return SolverResult([], truncated=False, timed_out=False, nodes=0)

    # Pre-filter static placements per piece using bitmasks
    static_cands: dict[str, list[Placement]] = {}
    piece_ids = [p.id for p in PIECE_DEFS]
    piece_colors = {p.id: p.hex_color for p in PIECE_DEFS}
    piece_voxel_count = {p.id: len(p.base_voxels) for p in PIECE_DEFS}

    for pid in piece_ids:
        c = piece_colors[pid]
        valid: list[Placement] = []
        for p in all_placements[pid]:
            if any(z >= height for _, _, z in p.voxels):
                continue
            if p.mask & forbidden_mask:
                continue
            if ((p.mask >> 16) & ~p.mask) & forbidden_mask:
                continue
            ok = True
            for x, y, z in p.voxels:
                c_a = side_a[z][x]
                c_b = side_b[z][GRID_SIZE - 1 - x]
                if c_a is None or c_b is None:
                    ok = False
                    break
                if c != c_a:
                    if not any(
                        (x, yy, z) not in forbidden and (x, yy, z) not in p.voxels
                        for yy in range(y)
                    ):
                        ok = False
                        break
                if c != c_b:
                    if not any(
                        (x, yy, z) not in forbidden and (x, yy, z) not in p.voxels
                        for yy in range(y + 1, GRID_SIZE)
                    ):
                        ok = False
                        break
            if ok:
                valid.append(p)
        if not valid:
            return SolverResult([], truncated=False, timed_out=False, nodes=0)
        static_cands[pid] = valid

    # Flat state during search
    occ_colors: list[str | None] = [None] * (height * 16)
    occ_mask = 0
    rem_voxels = TOTAL_VOXELS
    placed: dict[str, Placement] = {}
    remaining: set[str] = set(piece_ids)
    solutions: list[list[Placement]] = []
    seen_signatures: set[frozenset[tuple[str, int]]] = set()
    nodes = 0
    timed_out = False

    def _ray_bounds_and_forced() -> tuple[
        bool,
        int,
        dict[str, list[int]],
    ]:
        """Check ray compatibility, compute locked corridors and forced single-piece ray masks."""
        unplaced_by_color: dict[str, list[str]] = {}
        for pid in remaining:
            unplaced_by_color.setdefault(piece_colors[pid], []).append(pid)

        locked_mask = 0
        forced_masks: dict[str, list[int]] = {}

        for x, z, c_a, c_b, (b0, b1, b2, b3), rmask in non_empty_rays:
            bits = (b0, b1, b2, b3)
            if (occ_mask & rmask) == 0:
                avail_a = unplaced_by_color.get(c_a)
                if not avail_a:
                    return False, 0, forced_masks
                if len(avail_a) == 1:
                    forced_masks.setdefault(avail_a[0], []).append(rmask)

                avail_b = unplaced_by_color.get(c_b)
                if not avail_b:
                    return False, 0, forced_masks
                if len(avail_b) == 1:
                    forced_masks.setdefault(avail_b[0], []).append(rmask)
                continue

            # Side A: smallest occupied y
            first_y = 0
            while occ_colors[bits[first_y]] is None:
                first_y += 1
            first_c = occ_colors[bits[first_y]]

            if first_c == c_a:
                if not unplaced_by_color.get(c_a):
                    for yy in range(first_y):
                        locked_mask |= 1 << bits[yy]
            else:
                avail_a = unplaced_by_color.get(c_a)
                if not avail_a:
                    return False, 0, forced_masks
                front_mask = 0
                for yy in range(first_y):
                    bit = 1 << bits[yy]
                    if not (forbidden_mask & bit):
                        front_mask |= bit
                if front_mask == 0:
                    return False, 0, forced_masks
                if len(avail_a) == 1:
                    forced_masks.setdefault(avail_a[0], []).append(front_mask)

            # Side B: largest occupied y
            last_y = 3
            while occ_colors[bits[last_y]] is None:
                last_y -= 1
            last_c = occ_colors[bits[last_y]]

            if last_c == c_b:
                if not unplaced_by_color.get(c_b):
                    for yy in range(last_y + 1, GRID_SIZE):
                        locked_mask |= 1 << bits[yy]
            else:
                avail_b = unplaced_by_color.get(c_b)
                if not avail_b:
                    return False, 0, forced_masks
                back_mask = 0
                for yy in range(last_y + 1, GRID_SIZE):
                    bit = 1 << bits[yy]
                    if not (forbidden_mask & bit):
                        back_mask |= bit
                if back_mask == 0:
                    return False, 0, forced_masks
                if len(avail_b) == 1:
                    forced_masks.setdefault(avail_b[0], []).append(back_mask)

        return True, locked_mask, forced_masks

    def _support_ok(mask: int, budget: int) -> bool:
        m = (mask >> 16) & ~mask
        if m == 0:
            return True
        m |= (m >> 16) & ~mask
        m |= (m >> 16) & ~mask
        if m & forbidden_mask:
            return False
        return m.bit_count() <= budget

    def backtrack() -> None:
        nonlocal nodes, timed_out, occ_mask, rem_voxels
        if len(solutions) >= max_solutions or timed_out:
            return
        if not remaining:
            # Verify no overhang and exact projections
            if (occ_mask >> 16) & ~occ_mask:
                return
            for _, _, c_a, c_b, bits, _ in non_empty_rays:
                fy = 0
                while occ_colors[bits[fy]] is None:
                    fy += 1
                ly = 3
                while occ_colors[bits[ly]] is None:
                    ly -= 1
                if occ_colors[bits[fy]] != c_a or occ_colors[bits[ly]] != c_b:
                    return
            sig = frozenset((pid, pl.mask) for pid, pl in placed.items())
            if sig not in seen_signatures:
                seen_signatures.add(sig)
                solutions.append([placed[pid] for pid in piece_ids])
            return

        nodes += 1
        if nodes >= max_nodes:
            timed_out = True
            return

        ok_rays, locked_mask, forced_masks = _ray_bounds_and_forced()
        if not ok_rays or not _support_ok(occ_mask, rem_voxels):
            return

        blocked_mask = occ_mask | locked_mask
        # Any missing support below occ_mask cannot fall into locked_mask either
        sup_needed = (occ_mask >> 16) & ~occ_mask
        if sup_needed:
            sup_needed |= (sup_needed >> 16) & ~occ_mask
            sup_needed |= (sup_needed >> 16) & ~occ_mask
            if sup_needed & (forbidden_mask | locked_mask):
                return

        best_pid: str | None = None
        best_cands: list[Placement] | None = None
        for pid in remaining:
            req_list = forced_masks.get(pid)
            rem_after = rem_voxels - piece_voxel_count[pid]
            cands: list[Placement] = []
            for p in static_cands[pid]:
                pm = p.mask
                if pm & blocked_mask:
                    continue
                if req_list:
                    ok_req = True
                    for rm in req_list:
                        if (pm & rm) == 0:
                            ok_req = False
                            break
                    if not ok_req:
                        continue
                new_occ = occ_mask | pm
                m = (new_occ >> 16) & ~new_occ
                if m:
                    m |= (m >> 16) & ~new_occ
                    m |= (m >> 16) & ~new_occ
                    if (m & (forbidden_mask | locked_mask)) or m.bit_count() > rem_after:
                        continue
                cands.append(p)
            if not cands:
                return
            if best_cands is None or len(cands) < len(best_cands):
                best_pid = pid
                best_cands = cands
                if len(best_cands) == 1:
                    break

        assert best_pid is not None and best_cands is not None
        remaining.remove(best_pid)
        c = piece_colors[best_pid]
        vox_cnt = piece_voxel_count[best_pid]
        rem_voxels -= vox_cnt
        for p in best_cands:
            pm = p.mask
            occ_mask |= pm
            for x, y, z in p.voxels:
                occ_colors[(z << 4) | (y << 2) | x] = c
            placed[best_pid] = p
            backtrack()
            del placed[best_pid]
            for x, y, z in p.voxels:
                occ_colors[(z << 4) | (y << 2) | x] = None
            occ_mask ^= pm
            if len(solutions) >= max_solutions or timed_out:
                break
        rem_voxels += vox_cnt
        remaining.add(best_pid)

    backtrack()
    truncated = len(solutions) >= max_solutions
    return SolverResult(
        solutions=solutions,
        truncated=truncated,
        timed_out=timed_out and not truncated,
        nodes=nodes,
    )


def _solution_structural_stats(
    solution: list[Placement],
    side_a: Grid2D,
    side_b: Grid2D,
    orbits: dict[str, list[PieceOrientation]],
) -> dict[str, Any]:
    """Compute structural metrics for a single 3D solution."""
    height = len(side_a)
    occupied_pid: dict[Voxel, str] = {}
    for p in solution:
        for v in p.voxels:
            occupied_pid[v] = p.piece_id

    vis_a_pieces: set[str] = set()
    vis_b_pieces: set[str] = set()
    visible_voxels: set[Voxel] = set()
    non_empty_rays = 0
    asym_rays = 0

    for z in range(height):
        for x in range(GRID_SIZE):
            c_a = side_a[z][x]
            c_b = side_b[z][GRID_SIZE - 1 - x]
            if c_a is not None:
                non_empty_rays += 1
                if c_a != c_b:
                    asym_rays += 1
                for y in range(GRID_SIZE):
                    if (x, y, z) in occupied_pid:
                        visible_voxels.add((x, y, z))
                        vis_a_pieces.add(occupied_pid[(x, y, z)])
                        break
                for y in range(GRID_SIZE - 1, -1, -1):
                    if (x, y, z) in occupied_pid:
                        visible_voxels.add((x, y, z))
                        vis_b_pieces.add(occupied_pid[(x, y, z)])
                        break

    all_pids = sorted(p.piece_id for p in solution)
    vis_any = vis_a_pieces | vis_b_pieces
    hidden_piece_ids = [pid for pid in all_pids if pid not in vis_any]
    one_sided_pieces = sum(1 for pid in all_pids if (pid in vis_a_pieces) != (pid in vis_b_pieces))
    occluded_voxel_ratio = (TOTAL_VOXELS - len(visible_voxels)) / TOTAL_VOXELS
    asymmetric_ray_ratio = (asym_rays / non_empty_rays) if non_empty_rays else 0.0

    vertical_pieces = sum(
        1 for p in solution if orbits[p.piece_id][p.orientation_idx].is_vertical
    )
    bridge_pieces = 0
    for p in solution:
        supporters = {
            occupied_pid[(x, y, z - 1)]
            for (x, y, z) in p.voxels
            if z >= 1 and (x, y, z - 1) not in p.voxels and (x, y, z - 1) in occupied_pid
        }
        if len(supporters) >= 2:
            bridge_pieces += 1

    return {
        "hidden_pieces": len(hidden_piece_ids),
        "hidden_piece_ids": hidden_piece_ids,
        "occluded_voxel_ratio": occluded_voxel_ratio,
        "one_sided_pieces": one_sided_pieces,
        "asymmetric_ray_ratio": asymmetric_ray_ratio,
        "vertical_pieces": vertical_pieces,
        "bridge_pieces": bridge_pieces,
    }


def _clamp01(val: float) -> float:
    return max(0.0, min(1.0, val))


def score_card(metrics: CardMetrics) -> tuple[float, dict[str, float]]:
    """Compute the 0..100 difficulty score calibrated for the 22-voxel physical set."""
    s_hidden = min(
        100.0,
        40.0 * metrics.hidden_pieces
        + 45.0 * _clamp01((metrics.occluded_voxel_ratio - 0.08) / 0.28),
    )
    s_rigidity = 100.0 / math.log2(1.0 + max(1, metrics.solution_count))
    s_comm = 0.65 * min(100.0, 100.0 * (metrics.one_sided_pieces / 7.0)) + 0.35 * (
        100.0 * metrics.asymmetric_ray_ratio
    )
    s_geom = (
        (30.0 if metrics.height == 4 else 0.0)
        + min(45.0, 45.0 * (metrics.vertical_pieces / 5.0))
        + min(25.0, 25.0 * (metrics.bridge_pieces / 4.0))
    )
    total = 0.30 * s_hidden + 0.30 * s_rigidity + 0.25 * s_comm + 0.15 * s_geom
    scores = {
        "s_hidden": round(s_hidden, 2),
        "s_rigidity": round(s_rigidity, 2),
        "s_comm": round(s_comm, 2),
        "s_geom": round(s_geom, 2),
    }
    return round(total, 1), scores


def classify_difficulty(score: float, m: CardMetrics) -> str:
    """Classify a card into 'easy', 'medium', or 'hard' with guardrails."""
    if score < 36.0 and m.hidden_pieces == 0 and m.solution_count >= 4:
        return "easy"
    if (score >= 55.0 and m.solution_count <= 16) or (
        score >= 47.0
        and (m.solution_count <= 4 or (m.hidden_pieces >= 1 and m.solution_count <= 8))
    ):
        return "hard"
    return "medium"


def evaluate_card(
    side_a: Grid2D,
    side_b: Grid2D,
    all_placements: dict[str, list[Placement]],
    orbits: dict[str, list[PieceOrientation]],
) -> tuple[CardMetrics, list[Placement], float, str] | None:
    """Run the inverse solver and score a card. Returns None if solver times out."""
    res = solve_from_projections(side_a, side_b, all_placements)
    if res.timed_out or not res.solutions:
        return None

    best_sol: list[Placement] | None = None
    best_stats: dict[str, Any] | None = None
    best_key: tuple[int, int, int, float] | None = None

    for sol in res.solutions:
        st = _solution_structural_stats(sol, side_a, side_b, orbits)
        key = (
            st["hidden_pieces"],
            st["vertical_pieces"],
            st["bridge_pieces"],
            st["occluded_voxel_ratio"],
        )
        if best_key is None or key < best_key:
            best_key = key
            best_sol = sol
            best_stats = st

    assert best_sol is not None and best_stats is not None
    metrics = CardMetrics(
        height=len(side_a),
        solution_count=len(res.solutions),
        solver_truncated=res.truncated,
        hidden_pieces=best_stats["hidden_pieces"],
        hidden_piece_ids=best_stats["hidden_piece_ids"],
        occluded_voxel_ratio=round(best_stats["occluded_voxel_ratio"], 4),
        one_sided_pieces=best_stats["one_sided_pieces"],
        asymmetric_ray_ratio=round(best_stats["asymmetric_ray_ratio"], 4),
        vertical_pieces=best_stats["vertical_pieces"],
        bridge_pieces=best_stats["bridge_pieces"],
        scores={},
    )
    score, subscores = score_card(metrics)
    metrics.scores = subscores
    difficulty = classify_difficulty(score, metrics)
    return metrics, best_sol, score, difficulty


def mirror_h(grid: Grid2D) -> Grid2D:
    """Return grid with every row reversed horizontally."""
    return [list(reversed(row)) for row in grid]


def canonical_key(
    side_a: Grid2D,
    side_b: Grid2D,
) -> tuple[tuple[tuple[str, ...], ...], tuple[tuple[str, ...], ...]]:
    """Canonical deduplication key invariant under A/B swap and horizontal mirror."""
    a_t = tuple(tuple(c or "" for c in r) for r in side_a)
    b_t = tuple(tuple(c or "" for c in r) for r in side_b)
    ma_t = tuple(tuple(c or "" for c in reversed(r)) for r in side_a)
    mb_t = tuple(tuple(c or "" for c in reversed(r)) for r in side_b)
    return min((a_t, b_t), (b_t, a_t), (ma_t, mb_t), (mb_t, ma_t))


def is_degenerate(side_a: Grid2D, side_b: Grid2D, metrics: CardMetrics) -> bool:
    """Return True if the card fails quality guardrails."""
    if side_a == mirror_h(side_b):
        return True
    if metrics.one_sided_pieces < 2:
        return True
    colors = {
        cell
        for grid in (side_a, side_b)
        for row in grid
        for cell in row
        if cell is not None
    }
    if len(colors) < 6:
        return True
    return False


@dataclass
class CandidateCard:
    """Evaluated candidate card ready for diversified selection."""

    side_a: Grid2D
    side_b: Grid2D
    height: int
    difficulty: str
    difficulty_score: float
    metrics: CardMetrics
    reference_solution: list[Placement]
    canon_key: tuple[tuple[tuple[str | None, ...], ...], tuple[tuple[str | None, ...], ...]]


def _card_hamming_distance(c1: CandidateCard, c2: CandidateCard) -> int:
    """Cell-wise difference across (side_a, side_b) up to max height."""
    max_h = max(c1.height, c2.height)
    diff = 0
    for z in range(max_h):
        row1_a = c1.side_a[z] if z < c1.height else [None] * GRID_SIZE
        row2_a = c2.side_a[z] if z < c2.height else [None] * GRID_SIZE
        row1_b = c1.side_b[z] if z < c1.height else [None] * GRID_SIZE
        row2_b = c2.side_b[z] if z < c2.height else [None] * GRID_SIZE
        for c in range(GRID_SIZE):
            if row1_a[c] != row2_a[c]:
                diff += 1
            if row1_b[c] != row2_b[c]:
                diff += 1
    return diff


def _select_diversified_for_tier(
    candidates: list[CandidateCard],
    needed: int,
    already_selected: list[CandidateCard],
    tier: str,
) -> list[CandidateCard]:
    """Greedy selection maximizing min Hamming distance and penalizing repeated hidden pieces."""
    if needed <= 0 or not candidates:
        return []

    hidden_counts: dict[str, int] = {}
    for card in already_selected:
        for pid in card.metrics.hidden_piece_ids:
            hidden_counts[pid] = hidden_counts.get(pid, 0) + 1

    remaining_pool = list(candidates)
    chosen: list[CandidateCard] = []
    reference_set = list(already_selected)

    while len(chosen) < needed and remaining_pool:
        best_idx = 0
        best_val = -1e9
        for i, cand in enumerate(remaining_pool):
            if reference_set:
                min_dist = min(_card_hamming_distance(cand, sel) for sel in reference_set)
            else:
                min_dist = 32
            hidden_pen = sum(hidden_counts.get(pid, 0) for pid in cand.metrics.hidden_piece_ids)
            height_bonus = 0.0
            if tier == "easy" and cand.height == 3:
                height_bonus = 1.5
            elif tier == "hard" and cand.height == 4:
                height_bonus = 1.5
            val = float(min_dist) - 2.0 * hidden_pen + height_bonus
            if val > best_val:
                best_val = val
                best_idx = i

        picked = remaining_pool.pop(best_idx)
        chosen.append(picked)
        reference_set.append(picked)
        for pid in picked.metrics.hidden_piece_ids:
            hidden_counts[pid] = hidden_counts.get(pid, 0) + 1

    return chosen


def generate_deck(
    *,
    target_easy: int = 15,
    target_medium: int = 20,
    target_hard: int = 15,
    pool_size: int = 3000,
    seed: int = 42,
    preserve_card_1: bool = True,
) -> dict[str, Any]:
    """Generate a verified, diversified deck of La Boca cards."""
    rng = random.Random(seed)
    orbits = precompute_orbits()
    all_placements = precompute_placements(orbits)

    seen_keys: set[tuple[Any, Any]] = set()
    selected_cards: list[tuple[str, str, CandidateCard]] = []  # (id, title, card)
    targets = {"easy": target_easy, "medium": target_medium, "hard": target_hard}
    pools: dict[str, list[CandidateCard]] = {"easy": [], "medium": [], "hard": []}

    if preserve_card_1:
        ev1 = evaluate_card(CARD_1.side_a, CARD_1.side_b, all_placements, orbits)
        if ev1 is not None:
            m1, sol1, sc1, diff1 = ev1
            ck1 = canonical_key(CARD_1.side_a, CARD_1.side_b)
            seen_keys.add(ck1)
            c1 = CandidateCard(
                side_a=CARD_1.side_a,
                side_b=CARD_1.side_b,
                height=CARD_1.height,
                difficulty=diff1,
                difficulty_score=sc1,
                metrics=m1,
                reference_solution=sol1,
                canon_key=ck1,
            )
            selected_cards.append((CARD_1.id, CARD_1.title, c1))
            if targets[diff1] > 0:
                targets[diff1] -= 1

    profiles_all = ("compact", "stepped", "skyline")
    profiles_hard = ("stepped", "skyline")

    def _sample_one(prof: str) -> None:
        grid, h = sample_heightmap(rng, prof)
        vol = heightmap_to_volume(grid)
        sol = tile_volume(vol, all_placements, rng)
        if sol is None:
            return
        pieces = placements_to_pieces(sol, orbits)
        sa, sb = compute_projections(pieces, h)
        ck = canonical_key(sa, sb)
        if ck in seen_keys:
            return
        ev = evaluate_card(sa, sb, all_placements, orbits)
        if ev is None:
            return
        metrics, best_sol, score, diff = ev
        if is_degenerate(sa, sb, metrics):
            return
        seen_keys.add(ck)
        pools[diff].append(
            CandidateCard(
                side_a=sa,
                side_b=sb,
                height=h,
                difficulty=diff,
                difficulty_score=score,
                metrics=metrics,
                reference_solution=best_sol,
                canon_key=ck,
            )
        )

    for i in range(pool_size):
        _sample_one(profiles_all[i % 3])

    # Top-up sampling if any tier (typically 'hard') still lacks candidates
    extra_budget = pool_size * 2
    extra = 0
    while extra < extra_budget and any(len(pools[t]) < targets[t] for t in ("easy", "medium", "hard")):
        if len(pools["hard"]) < targets["hard"]:
            prof = profiles_hard[extra % 2]
        elif len(pools["easy"]) < targets["easy"]:
            prof = "compact"
        else:
            prof = profiles_all[extra % 3]
        _sample_one(prof)
        extra += 1

    already = [c for _, _, c in selected_cards]
    chosen_by_tier: list[CandidateCard] = []
    for tier in ("easy", "medium", "hard"):
        picked = _select_diversified_for_tier(pools[tier], targets[tier], already + chosen_by_tier, tier)
        chosen_by_tier.extend(picked)

    # Order: card-1 (if preserved), then easy -> medium -> hard
    next_num = 2 if preserve_card_1 and selected_cards else 1
    for card in chosen_by_tier:
        selected_cards.append((f"card-{next_num}", f"Carta #{next_num}", card))
        next_num += 1

    cards_json: list[dict[str, Any]] = []
    for cid, title, card in selected_cards:
        m = card.metrics
        cards_json.append(
            {
                "id": cid,
                "title": title,
                "height": card.height,
                "difficulty": card.difficulty,
                "difficulty_score": card.difficulty_score,
                "side_a": card.side_a,
                "side_b": card.side_b,
                "metrics": {
                    "solution_count": m.solution_count,
                    "solver_truncated": m.solver_truncated,
                    "hidden_pieces": m.hidden_pieces,
                    "hidden_piece_ids": m.hidden_piece_ids,
                    "occluded_voxel_ratio": m.occluded_voxel_ratio,
                    "one_sided_pieces": m.one_sided_pieces,
                    "asymmetric_ray_ratio": m.asymmetric_ray_ratio,
                    "vertical_pieces": m.vertical_pieces,
                    "bridge_pieces": m.bridge_pieces,
                    "scores": m.scores,
                },
                "reference_solution": [
                    {
                        "piece_id": pl.piece_id,
                        "voxels": [list(v) for v in sorted(pl.voxels)],
                    }
                    for pl in sorted(card.reference_solution, key=lambda x: x.piece_id)
                ],
            }
        )

    return {
        "schema_version": 1,
        "generator_seed": seed,
        "max_height": MAX_HEIGHT,
        "piece_count": len(PIECE_DEFS),
        "cards": cards_json,
    }


def _print_deck_summary(deck: dict[str, Any], elapsed_s: float) -> None:
    cards = deck["cards"]
    print(f"Generated {len(cards)} cards in {elapsed_s:.2f}s (seed={deck['generator_seed']})")
    print(f"{'Tier':<8} {'Count':>5} {'h=3':>5} {'h=4':>5} {'AvgSol':>8} {'AvgHid':>8} {'AvgScore':>9}")
    print("-" * 54)
    for tier in ("easy", "medium", "hard"):
        sub = [c for c in cards if c["difficulty"] == tier]
        if not sub:
            continue
        h3 = sum(1 for c in sub if c["height"] == 3)
        h4 = sum(1 for c in sub if c["height"] == 4)
        avg_sol = sum(c["metrics"]["solution_count"] for c in sub) / len(sub)
        avg_hid = sum(c["metrics"]["hidden_pieces"] for c in sub) / len(sub)
        avg_sc = sum(c["difficulty_score"] for c in sub) / len(sub)
        print(f"{tier:<8} {len(sub):>5} {h3:>5} {h4:>5} {avg_sol:>8.2f} {avg_hid:>8.2f} {avg_sc:>9.1f}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate La Boca static card deck.")
    parser.add_argument("--target-easy", type=int, default=15)
    parser.add_argument("--target-medium", type=int, default=20)
    parser.add_argument("--target-hard", type=int, default=15)
    parser.add_argument("--pool-size", type=int, default=3000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--preserve-card-1", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("server/cards.json"))
    args = parser.parse_args(argv)

    t0 = time.perf_counter()
    deck = generate_deck(
        target_easy=args.target_easy,
        target_medium=args.target_medium,
        target_hard=args.target_hard,
        pool_size=args.pool_size,
        seed=args.seed,
        preserve_card_1=args.preserve_card_1,
    )
    dt = time.perf_counter() - t0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(deck, indent=2), encoding="utf-8")
    _print_deck_summary(deck, dt)
    print(f"Saved deck to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
