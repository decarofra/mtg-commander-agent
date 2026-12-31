"""Load the user's collection from a CSV export with Name/Quantity-style columns
(Archidekt, Moxfield, ManaBox, Deckbox, Dragon Shield)."""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from pathlib import Path

from . import PROJECT_ROOT

COLOR_WORDS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}


@dataclass
class OwnedCard:
    name: str
    quantity: int
    identity: set[str] | None


class Collection:
    def __init__(self, cards: dict[str, OwnedCard]):
        self.cards = cards
        self._index = {}
        for key, c in cards.items():
            self._index[key] = c
            self._index.setdefault(c.name.split(" // ")[0].lower(), c)

    def owns(self, name: str) -> bool:
        return self.get(name) is not None

    def get(self, name: str) -> OwnedCard | None:
        return self._index.get(name.lower()) or self._index.get(name.split(" // ")[0].lower())

    def in_identity(self, identity: set[str]) -> list[OwnedCard]:
        return [c for c in self.cards.values() if c.identity is None or c.identity <= identity]

    def __len__(self) -> int:
        return len(self.cards)


def default_collection_path() -> Path:
    return Path(os.environ.get("MTG_COLLECTION_CSV", PROJECT_ROOT / "data" / "collection.csv"))


def load_collection(path: str | Path | None = None) -> Collection:
    path = Path(path) if path else default_collection_path()
    if not path.exists():
        return Collection({})
    cards: dict[str, OwnedCard] = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            name = (row.get("Name") or row.get("name") or row.get("Card Name") or "").strip()
            if not name:
                continue
            try:
                qty = int(row.get("Quantity") or row.get("Count") or row.get("quantity") or 1)
            except ValueError:
                qty = 1
            identity = None
            if "Identities" in row:
                identity = {COLOR_WORDS[w.strip().lower()] for w in (row["Identities"] or "").split(",") if w.strip().lower() in COLOR_WORDS}
            key = name.lower()
            if key in cards:
                cards[key].quantity += qty
            else:
                cards[key] = OwnedCard(name=name, quantity=qty, identity=identity)
    return Collection(cards)
