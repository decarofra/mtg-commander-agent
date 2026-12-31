"""Scryfall card data: Oracle text, legality, Game Changers and cheapest Cardmarket (EUR) price.

Lookups go to the local bulk database (see bulk.py). The live API is only a fallback for names not found
(e.g. misspellings), throttled to Scryfall's limit of 2 requests/second on those endpoints.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import bulk
from .http import DAY, client

API = "https://api.scryfall.com"
USD_TO_EUR_FALLBACK = 0.92


@dataclass
class Card:
    name: str
    type_line: str
    oracle_text: str
    mana_cost: str
    cmc: float
    color_identity: list[str]
    legal_commander: bool
    game_changer: bool
    can_be_commander: bool
    eur: float | None
    usd: float | None
    eur_set: str | None
    scryfall_uri: str
    produced_mana: list[str] = field(default_factory=list)

    @property
    def front_name(self) -> str:
        return self.name.split(" // ")[0]

    @property
    def front_type(self) -> str:
        return self.type_line.split(" // ")[0]

    @property
    def is_land(self) -> bool:
        return "Land" in self.front_type

    @property
    def is_basic(self) -> bool:
        return "Basic" in self.front_type and self.is_land

    @property
    def main_type(self) -> str:
        t = self.front_type
        for kind in ("Creature", "Land", "Planeswalker", "Battle", "Instant", "Sorcery", "Artifact", "Enchantment"):
            if kind in t:
                return kind
        return "Other"


def _parse_price(value) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def card_from_json(d: dict) -> Card:
    faces = d.get("card_faces") or []
    oracle = d.get("oracle_text") or "\n//\n".join((f.get("oracle_text") or "") for f in faces)
    mana_cost = d.get("mana_cost") or ((faces[0].get("mana_cost") or "") if faces else "")
    type_line = d.get("type_line") or " // ".join((f.get("type_line") or "") for f in faces)
    front_type = type_line.split(" // ")[0]
    can_cmd = ("Legendary" in front_type and "Creature" in front_type) or "can be your commander" in oracle.lower()
    cheapest = d.get("cheapest")
    prices = d.get("prices") or {}
    return Card(
        name=d["name"],
        type_line=type_line,
        oracle_text=oracle,
        mana_cost=mana_cost,
        cmc=float(d.get("cmc") or 0),
        color_identity=list(d.get("color_identity") or []),
        legal_commander=(d.get("legalities") or {}).get("commander") == "legal",
        game_changer=bool(d.get("game_changer")),
        can_be_commander=can_cmd,
        eur=cheapest["eur"] if cheapest else _parse_price(prices.get("eur")),
        usd=cheapest["usd"] if cheapest else _parse_price(prices.get("usd")),
        eur_set=cheapest["eur_set"] if cheapest else d.get("set"),
        scryfall_uri=d.get("scryfall_uri") or "",
        produced_mana=list(d.get("produced_mana") or []),
    )


def _api(path: str, **kw):
    # /cards/named and /cards/collection are limited to 2 req/s by Scryfall.
    client().set_min_interval("api.scryfall.com", 0.55)
    return client().request_json(kw.pop("method", "GET"), f"{API}{path}", ttl=DAY, **kw)


def get_cards(names: list[str]) -> dict[str, Card]:
    """Bulk lookup; returns a dict keyed by lowercase full name AND lowercase front-face name."""
    unique = list(dict.fromkeys(n.strip() for n in names if n.strip()))
    found = bulk.find(unique)
    out: dict[str, Card] = {}
    for d in found.values():
        c = card_from_json(d)
        out[c.name.lower()] = c
        out[c.front_name.lower()] = c
    missing = [n for n in unique if n.lower() not in found]
    for i in range(0, len(missing), 75):
        body = {"identifiers": [{"name": n.split(" // ")[0]} for n in missing[i : i + 75]]}
        d = _api("/cards/collection", method="POST", json_body=body)
        for cj in d.get("data", []):
            c = card_from_json(bulk.find([cj["name"]]).get(cj["name"].lower()) or cj)
            out[c.name.lower()] = c
            out[c.front_name.lower()] = c
    return out


def get_card(name: str) -> Card | None:
    """Exact lookup in the local DB, falling back to Scryfall fuzzy search for typos."""
    hit = bulk.find([name])
    if hit:
        return card_from_json(next(iter(hit.values())))
    d = _api("/cards/named", params={"fuzzy": name}, allow_404=True)
    if d and d.get("object") == "card":
        local = bulk.find([d["name"]])
        return card_from_json(next(iter(local.values())) if local else d)
    return None


def lookup(cards: dict[str, Card], name: str) -> Card | None:
    return cards.get(name.lower()) or cards.get(name.split(" // ")[0].lower())


def price_eur(card: Card) -> tuple[float | None, bool]:
    """Cheapest paper printing on Cardmarket in EUR. Returns (price, estimated_from_usd)."""
    if card.is_basic:
        return 0.0, False
    if card.eur is not None:
        return card.eur, False
    if card.usd is not None:
        return round(card.usd * USD_TO_EUR_FALLBACK, 2), True
    return None, False


def game_changers() -> set[str]:
    return bulk.game_changer_names()
