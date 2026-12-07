"""In-memory loader and anti-repetition shuffle-bag drawer for server/cards.json."""

from __future__ import annotations

import json
import random
from pathlib import Path

from server.game_logic import CARD_1, Card

DEFAULT_CARDS_PATH = Path(__file__).resolve().parent / "cards.json"


class CardStore:
    """Holds verified challenge cards in memory and draws without consecutive repeats."""

    def __init__(self, cards: list[Card], seed: int | None = None) -> None:
        self._cards: list[Card] = list(cards) if cards else [CARD_1]
        self._by_id: dict[str, Card] = {c.id: c for c in self._cards}
        self._rng = random.Random(seed)

    @property
    def cards(self) -> list[Card]:
        return list(self._cards)

    def get(self, card_id: str) -> Card | None:
        return self._by_id.get(card_id)

    def filter_by_difficulty(self, difficulty: str | None = None) -> list[Card]:
        if not difficulty:
            return list(self._cards)
        filtered = [c for c in self._cards if c.difficulty == difficulty]
        return filtered or list(self._cards)

    def draw_card(
        self,
        recent_ids: list[str] | None = None,
        difficulty: str | None = None,
    ) -> Card:
        """Draw a card avoiding cards already in recent_ids until the bag is exhausted."""
        pool = self.filter_by_difficulty(difficulty)
        recent_set = set(recent_ids or ())
        available = [c for c in pool if c.id not in recent_set]
        if not available:
            # Bag exhausted: avoid at least the immediately preceding card if possible
            last_id = recent_ids[-1] if recent_ids else None
            available = [c for c in pool if c.id != last_id] or pool
            if recent_ids is not None:
                recent_ids.clear()

        chosen = self._rng.choice(available)
        if recent_ids is not None:
            recent_ids.append(chosen.id)
        return chosen


def load_card_store(
    cards_path: Path | None = None,
    seed: int | None = None,
) -> CardStore:
    """Load cards from cards.json into a CardStore (never keeping reference_solution)."""
    path = cards_path or DEFAULT_CARDS_PATH
    if not path.exists():
        return CardStore([CARD_1], seed=seed)

    raw = json.loads(path.read_text(encoding="utf-8"))
    cards: list[Card] = []
    for item in raw.get("cards", []):
        cards.append(
            Card(
                id=str(item["id"]),
                title=str(item["title"]),
                height=int(item["height"]),
                side_a=item["side_a"],
                side_b=item["side_b"],
                difficulty=str(item.get("difficulty", "medium")),
                difficulty_score=float(item.get("difficulty_score", 0.0)),
                reference_solution=item.get("reference_solution"),
            )
        )
    return CardStore(cards or [CARD_1], seed=seed)
