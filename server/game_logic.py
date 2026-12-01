"""Core domain logic for La Boca: pieces, 3D rotations, gravity, cards, and win check."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

GRID_SIZE = 4
MAX_CARD_HEIGHT = 5

Voxel = tuple[int, int, int]
Side = Literal["A", "B"]
RotationAction = Literal[
    "yaw_left",
    "yaw_right",
    "pitch_up",
    "pitch_down",
    "roll_cw",
    "roll_ccw",
]


@dataclass(frozen=True)
class PieceDef:
    """Immutable definition of one of the 11 standard La Boca pieces."""

    id: str
    name: str
    color_name: str
    hex_color: str
    base_voxels: tuple[Voxel, ...]


PIECE_DEFS: tuple[PieceDef, ...] = (
    PieceDef("yellow_3", "Barra Gialla 3", "yellow", "#facc15", ((0, 0, 0), (1, 0, 0), (2, 0, 0))),
    PieceDef("yellow_L3", "L Gialla 3", "yellow", "#eab308", ((0, 0, 0), (1, 0, 0), (0, 1, 0))),
    PieceDef("red_2", "Barra Rossa 2", "red", "#ef4444", ((0, 0, 0), (1, 0, 0))),
    PieceDef("red_L3", "L Rossa 3", "red", "#dc2626", ((0, 0, 0), (1, 0, 0), (0, 1, 0))),
    PieceDef("blue_2", "Barra Blu 2", "blue", "#3b82f6", ((0, 0, 0), (1, 0, 0))),
    PieceDef("blue_L4", "L Blu 4", "blue", "#2563eb", ((0, 0, 0), (1, 0, 0), (2, 0, 0), (0, 1, 0))),
    PieceDef("green_2", "Barra Verde 2", "green", "#22c55e", ((0, 0, 0), (1, 0, 0))),
    PieceDef("green_T4", "T Verde 4", "green", "#16a34a", ((0, 0, 0), (1, 0, 0), (2, 0, 0), (1, 1, 0))),
    PieceDef("orange_1", "Cubo Arancione 1", "orange", "#f97316", ((0, 0, 0),)),
    PieceDef("orange_L3", "L Arancione 3", "orange", "#ea580c", ((0, 0, 0), (1, 0, 0), (0, 1, 0))),
    PieceDef("purple_Z4", "Z Viola 4", "purple", "#a855f7", ((0, 0, 0), (1, 0, 0), (1, 1, 0), (2, 1, 0))),
)

PIECE_DEF_BY_ID: dict[str, PieceDef] = {p.id: p for p in PIECE_DEFS}


def normalize_voxels(voxels: list[Voxel] | tuple[Voxel, ...]) -> tuple[Voxel, ...]:
    """Shift voxels so their bounding-box minimum corner is (0, 0, 0)."""
    min_x = min(v[0] for v in voxels)
    min_y = min(v[1] for v in voxels)
    min_z = min(v[2] for v in voxels)
    shifted = sorted((v[0] - min_x, v[1] - min_y, v[2] - min_z) for v in voxels)
    return tuple(shifted)


def rotate_voxels(voxels: tuple[Voxel, ...], action: RotationAction, side: Side) -> tuple[Voxel, ...]:
    """Rotate a piece's local voxels by 90 degrees relative to the player's side."""
    effective_action = action
    if side == "B":
        # Side B faces -Y (180 deg around Z), so pitch and roll invert in world space.
        swap: dict[RotationAction, RotationAction] = {
            "pitch_up": "pitch_down",
            "pitch_down": "pitch_up",
            "roll_cw": "roll_ccw",
            "roll_ccw": "roll_cw",
        }
        effective_action = swap.get(action, action)

    if effective_action == "yaw_left":
        rotated = [(-y, x, z) for x, y, z in voxels]
    elif effective_action == "yaw_right":
        rotated = [(y, -x, z) for x, y, z in voxels]
    elif effective_action == "pitch_up":
        rotated = [(x, z, -y) for x, y, z in voxels]
    elif effective_action == "pitch_down":
        rotated = [(x, -z, y) for x, y, z in voxels]
    elif effective_action == "roll_cw":
        rotated = [(z, y, -x) for x, y, z in voxels]
    elif effective_action == "roll_ccw":
        rotated = [(-z, y, x) for x, y, z in voxels]
    else:
        raise ValueError(f"Unknown rotation action: {action}")

    return normalize_voxels(rotated)


@dataclass
class PieceState:
    """Mutable runtime state of one piece in a room."""

    id: str
    voxels: tuple[Voxel, ...]
    on_base: bool = False
    x: int = 0
    y: int = 0
    z: int = 0
    locked_by: Side | None = None

    @property
    def definition(self) -> PieceDef:
        return PIECE_DEF_BY_ID[self.id]

    def bounds(self) -> tuple[int, int, int]:
        """Return (width_x, depth_y, height_z) of the current orientation."""
        max_x = max(v[0] for v in self.voxels) + 1
        max_y = max(v[1] for v in self.voxels) + 1
        max_z = max(v[2] for v in self.voxels) + 1
        return max_x, max_y, max_z

    def world_voxels(self) -> list[Voxel]:
        """Return occupied world cells if placed on the Base."""
        if not self.on_base:
            return []
        return [(self.x + dx, self.y + dy, self.z + dz) for dx, dy, dz in self.voxels]

    def to_dict(self) -> dict:
        d = self.definition
        return {
            "id": self.id,
            "name": d.name,
            "colorName": d.color_name,
            "hexColor": d.hex_color,
            "voxels": [list(v) for v in self.voxels],
            "onBase": self.on_base,
            "x": self.x,
            "y": self.y,
            "z": self.z,
            "lockedBy": self.locked_by,
        }


def create_initial_pieces() -> dict[str, PieceState]:
    """Create all 11 pieces in the Reserve."""
    return {
        p.id: PieceState(id=p.id, voxels=normalize_voxels(p.base_voxels))
        for p in PIECE_DEFS
    }


def _occupied_cells(pieces: dict[str, PieceState], exclude_id: str | None = None) -> dict[Voxel, str]:
    """Map occupied world (x, y, z) cells on the Base to piece IDs."""
    cells: dict[Voxel, str] = {}
    for pid, piece in pieces.items():
        if pid == exclude_id or not piece.on_base:
            continue
        for cell in piece.world_voxels():
            cells[cell] = pid
    return cells


def clamp_xy_to_base(voxels: tuple[Voxel, ...], x: int, y: int) -> tuple[int, int]:
    """Clamp (x, y) so all voxels of the piece stay within the 4x4 Base."""
    max_x = max(v[0] for v in voxels)
    max_y = max(v[1] for v in voxels)
    clamped_x = max(0, min(GRID_SIZE - 1 - max_x, x))
    clamped_y = max(0, min(GRID_SIZE - 1 - max_y, y))
    return clamped_x, clamped_y


def lowest_valid_z(
    voxels: tuple[Voxel, ...],
    x: int,
    y: int,
    occupied: dict[Voxel, str],
) -> int:
    """Find the lowest z >= 0 where the piece does not overlap any occupied cell."""
    z = 0
    while True:
        collision = any((x + dx, y + dy, z + dz) in occupied for dx, dy, dz in voxels)
        if not collision:
            return z
        z += 1


def place_or_move_piece(
    pieces: dict[str, PieceState],
    piece_id: str,
    x: int,
    y: int,
) -> bool:
    """Move a piece onto (x, y) on the Base, snapping to lowest non-overlapping z.

    While the piece is In Manipolazione, surrounding pieces do NOT fall yet.
    """
    piece = pieces[piece_id]
    cx, cy = clamp_xy_to_base(piece.voxels, x, y)
    occupied = _occupied_cells(pieces, exclude_id=piece_id)
    target_z = lowest_valid_z(piece.voxels, cx, cy, occupied)
    piece.on_base = True
    piece.x = cx
    piece.y = cy
    piece.z = target_z
    return True


def apply_gravity(pieces: dict[str, PieceState]) -> None:
    """Settle all pieces on the Base downward until none has empty space below it.

    Rotation/tipping is ignored: a piece only falls straight down along -Z if
    every cell underneath its current position is empty.
    """
    changed = True
    while changed:
        changed = False
        on_base = [p for p in pieces.values() if p.on_base]
        on_base.sort(key=lambda p: p.z)
        for piece in on_base:
            occupied = _occupied_cells(pieces, exclude_id=piece.id)
            while piece.z > 0:
                below_clear = all(
                    (piece.x + dx, piece.y + dy, piece.z + dz - 1) not in occupied
                    for dx, dy, dz in piece.voxels
                )
                if below_clear:
                    piece.z -= 1
                    changed = True
                else:
                    break


def has_overhang(pieces: dict[str, PieceState]) -> bool:
    """Return True if any occupied cell at z > 0 has an empty cell directly below it."""
    occupied = _occupied_cells(pieces)
    return any(z > 0 and (x, y, z - 1) not in occupied for (x, y, z) in occupied)


def compute_projections(
    pieces: dict[str, PieceState],
    height: int,
) -> tuple[list[list[str | None]], list[list[str | None]]]:
    """Compute 2D front projections (width=4, height=height) for Side A and Side B.

    Row 0 is the bottom layer (z = 0); col 0 is leftmost from that player's view.
    """
    occupied_hex: dict[Voxel, str] = {}
    for piece in pieces.values():
        if not piece.on_base:
            continue
        hex_color = piece.definition.hex_color
        for cell in piece.world_voxels():
            occupied_hex[cell] = hex_color

    proj_a: list[list[str | None]] = []
    proj_b: list[list[str | None]] = []

    for z in range(height):
        row_a: list[str | None] = []
        for x in range(GRID_SIZE):
            color_a = None
            for y in range(GRID_SIZE):
                if (x, y, z) in occupied_hex:
                    color_a = occupied_hex[(x, y, z)]
                    break
            row_a.append(color_a)
        proj_a.append(row_a)

        row_b: list[str | None] = []
        for col in range(GRID_SIZE):
            x = GRID_SIZE - 1 - col
            color_b = None
            for y in range(GRID_SIZE - 1, -1, -1):
                if (x, y, z) in occupied_hex:
                    color_b = occupied_hex[(x, y, z)]
                    break
            row_b.append(color_b)
        proj_b.append(row_b)

    return proj_a, proj_b


@dataclass(frozen=True)
class Card:
    """A La Boca challenge card with opposite 2D projections for Side A and Side B."""

    id: str
    title: str
    height: int
    side_a: list[list[str | None]]
    side_b: list[list[str | None]]

    def to_dict_for_side(self, side: Side) -> dict:
        grid = self.side_a if side == "A" else self.side_b
        return {
            "id": self.id,
            "title": self.title,
            "height": self.height,
            "side": side,
            "grid": grid,
        }


def _build_card_1_solution() -> dict[str, PieceState]:
    """Construct a verified, overhang-free 3D solution using all 11 pieces."""
    pieces = create_initial_pieces()

    # Layer z = 0
    pieces["yellow_3"].on_base = True
    pieces["yellow_3"].x, pieces["yellow_3"].y, pieces["yellow_3"].z = 0, 0, 0

    pieces["orange_1"].on_base = True
    pieces["orange_1"].x, pieces["orange_1"].y, pieces["orange_1"].z = 3, 0, 0

    pieces["blue_L4"].on_base = True
    pieces["blue_L4"].x, pieces["blue_L4"].y, pieces["blue_L4"].z = 0, 1, 0

    pieces["red_2"].voxels = normalize_voxels([(0, 0, 0), (0, 1, 0)])
    pieces["red_2"].on_base = True
    pieces["red_2"].x, pieces["red_2"].y, pieces["red_2"].z = 3, 1, 0

    pieces["green_T4"].voxels = normalize_voxels([(1, 0, 0), (0, 1, 0), (1, 1, 0), (2, 1, 0)])
    pieces["green_T4"].on_base = True
    pieces["green_T4"].x, pieces["green_T4"].y, pieces["green_T4"].z = 0, 2, 0

    # Layer z = 1
    pieces["red_L3"].on_base = True
    pieces["red_L3"].x, pieces["red_L3"].y, pieces["red_L3"].z = 0, 0, 1

    pieces["green_2"].voxels = normalize_voxels([(0, 0, 0), (0, 1, 0)])
    pieces["green_2"].on_base = True
    pieces["green_2"].x, pieces["green_2"].y, pieces["green_2"].z = 2, 0, 1

    pieces["blue_2"].voxels = normalize_voxels([(0, 0, 0), (0, 1, 0)])
    pieces["blue_2"].on_base = True
    pieces["blue_2"].x, pieces["blue_2"].y, pieces["blue_2"].z = 3, 0, 1

    pieces["yellow_L3"].voxels = normalize_voxels([(1, 0, 0), (0, 1, 0), (1, 1, 0)])
    pieces["yellow_L3"].on_base = True
    pieces["yellow_L3"].x, pieces["yellow_L3"].y, pieces["yellow_L3"].z = 0, 2, 1

    pieces["orange_L3"].voxels = normalize_voxels([(1, 0, 0), (1, 0, 1), (0, 0, 1)])
    pieces["orange_L3"].on_base = True
    pieces["orange_L3"].x, pieces["orange_L3"].y, pieces["orange_L3"].z = 0, 1, 1

    # Layer z = 2..3
    pieces["purple_Z4"].voxels = normalize_voxels([(0, 0, 0), (1, 0, 0), (1, 1, 0), (1, 1, 1)])
    pieces["purple_Z4"].on_base = True
    pieces["purple_Z4"].x, pieces["purple_Z4"].y, pieces["purple_Z4"].z = 2, 0, 2

    return pieces


def _make_card_1() -> Card:
    sol = _build_card_1_solution()
    proj_a, proj_b = compute_projections(sol, height=4)
    return Card(
        id="card-1",
        title="Carta #1 - La Torre",
        height=4,
        side_a=proj_a,
        side_b=proj_b,
    )


CARD_1 = _make_card_1()


def check_victory(pieces: dict[str, PieceState], card: Card) -> bool:
    """Return True if all 11 pieces are on the Base, no overhang exists, and both views match."""
    if not all(p.on_base for p in pieces.values()):
        return False
    if any(p.locked_by is not None for p in pieces.values()):
        return False
    for piece in pieces.values():
        for x, y, z in piece.world_voxels():
            if not (0 <= x < GRID_SIZE and 0 <= y < GRID_SIZE and 0 <= z < card.height):
                return False
    if has_overhang(pieces):
        return False

    proj_a, proj_b = compute_projections(pieces, card.height)
    return proj_a == card.side_a and proj_b == card.side_b
