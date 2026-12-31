"""High-level tool functions shared by the CLI and the MCP server."""

from __future__ import annotations

from functools import lru_cache

from . import edhrec
from . import roles as R
from . import scryfall
from .collection import Collection, default_collection_path, load_collection
from .report import TYPE_IT, TYPE_ORDER
from .rules import parse_decklist, validate


@lru_cache(maxsize=4)
def _collection_at(path: str, mtime: float) -> Collection:
    return load_collection(path)


def collection() -> Collection:
    """The user's collection, re-read automatically when the CSV file changes."""
    path = default_collection_path()
    return _collection_at(str(path), path.stat().st_mtime if path.exists() else 0.0)


def _annotate(qty: int, card: scryfall.Card) -> dict:
    row = {"qty": qty, "name": card.name, "type": card.main_type, "basic": card.is_basic}
    if card.is_basic:
        return row
    owned = collection().owns(card.name)
    price, est = (None, False) if owned else scryfall.price_eur(card)
    return row | {"owned": owned, "eur": price, "price_estimated": est}


def _annotated_text(commander: dict, rows: list[dict]) -> str:
    def fmt(r: dict) -> str:
        if r.get("basic"):
            return f"{r['qty']} {r['name']} — terra base"
        if r["owned"]:
            return f"{r['qty']} {r['name']} — ✅ in collezione"
        if r["eur"] is None:
            return f"{r['qty']} {r['name']} — 🛒 da comprare (prezzo n.d.)"
        return f"{r['qty']} {r['name']} — 🛒 da comprare {r['eur']:.2f}€" + (" (stima da USD)" if r["price_estimated"] else "")

    lines = ["Comandante:", fmt(commander)]
    for t in TYPE_ORDER:
        group = [r for r in rows if r["type"] == t]
        if group:
            lines += ["", f"{TYPE_IT[t]} ({sum(r['qty'] for r in group)}):", *map(fmt, group)]
    return "\n".join(lines)


def _commander(name: str) -> scryfall.Card:
    card = scryfall.get_card(name)
    if not card:
        raise LookupError(f"Carta '{name}' non trovata su Scryfall.")
    return card


def validate_decklist(commander: str, decklist: str, bracket: int = 3, budget_eur: float | None = None) -> dict:
    cmd = _commander(commander)
    entries = parse_decklist(decklist)
    data = scryfall.get_cards([n for _, n in entries])
    deck, not_found = [], []
    for qty, name in entries:
        card = scryfall.lookup(data, name)
        if not card:
            not_found.append(name)
        elif card.name != cmd.name:
            deck.append((qty, card))
    rep = validate(cmd, deck, bracket, budget_eur, collection()).as_dict()
    commander_row = _annotate(1, cmd)
    rows = sorted((_annotate(q, c) for q, c in deck), key=lambda r: (TYPE_ORDER.index(r["type"]) if r["type"] in TYPE_ORDER else 99, r["name"]))
    rep["commander"] = commander_row
    rep["decklist"] = rows
    rep["decklist_annotated"] = _annotated_text(commander_row, rows)
    if not_found:
        rep["legal"] = False
        rep["errors"].insert(0, f"Carte non riconosciute: {', '.join(not_found)}")
    return rep


def card_details(names: list[str]) -> list[dict]:
    data = scryfall.get_cards(names)
    out = []
    for name in names:
        c = scryfall.lookup(data, name)
        if not c:
            out.append({"name": name, "error": "non trovata"})
            continue
        price, est = scryfall.price_eur(c)
        out.append({
            "name": c.name,
            "type_line": c.type_line,
            "mana_cost": c.mana_cost,
            "cmc": c.cmc,
            "color_identity": "".join(c.color_identity) or "C",
            "oracle_text": c.oracle_text,
            "legal_commander": c.legal_commander,
            "game_changer": c.game_changer,
            "roles": sorted(R.roles(c)),
            "cheapest_eur": price,
            "price_estimated": est,
            "owned": collection().owns(c.name),
            "scryfall": c.scryfall_uri,
        })
    return out


def edhrec_recommendations(commander: str, bracket: int | None = 3, category: str | None = None, limit: int = 60,
                           max_price_eur: float | None = None) -> dict:
    cmd = _commander(commander)
    page = edhrec.commander_page(cmd.name, bracket)
    cards = sorted(page["cards"], key=lambda c: c.inclusion + 0.5 * c.synergy, reverse=True)
    if category:
        cards = [c for c in cards if c.category == category]
    data = scryfall.get_cards([c.name for c in cards[: limit * 2]])
    rows = []
    for e in cards:
        if len(rows) >= limit:
            break
        card = scryfall.lookup(data, e.name)
        owned = collection().owns(e.name)
        price = None
        if card and not owned:
            price, _ = scryfall.price_eur(card)
            if max_price_eur is not None and (price is None or price > max_price_eur):
                continue
        rows.append({
            "name": e.name, "category": e.category, "inclusion_pct": round(e.inclusion * 100, 1),
            "synergy_pct": round(e.synergy * 100, 1), "lift": round(e.lift, 2) if e.lift else None,
            "owned": owned, "eur": 0.0 if owned else price,
            "game_changer": bool(card and card.game_changer),
        })
    return {k: page[k] for k in ("url", "source_page", "num_decks", "avg_lands", "mana_curve", "themes")} | {
        "categories": sorted({c.category for c in page["cards"]}),
        "cards": rows,
    }


def search_collection(color_identity: str = "WUBRG", role: str | None = None, name_contains: str | None = None,
                      limit: int = 100) -> list[dict]:
    """Owned cards inside a color identity (e.g. 'WUBG', '' = colorless only), optionally filtered by role."""
    identity = set(color_identity.upper()) - {"C"}
    owned = collection().in_identity(identity)
    if name_contains:
        owned = [o for o in owned if name_contains.lower() in o.name.lower()]
    data = scryfall.get_cards([o.name for o in owned])
    out = []
    for o in owned:
        c = scryfall.lookup(data, o.name)
        if not c or not set(c.color_identity) <= identity:
            continue
        rl = R.roles(c)
        if role and role not in rl:
            continue
        out.append({"name": c.name, "type": c.main_type, "cmc": c.cmc, "roles": sorted(rl), "game_changer": c.game_changer})
        if len(out) >= limit:
            break
    return out
