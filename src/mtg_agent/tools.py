"""High-level tool functions shared by the CLI and the MCP server."""

from __future__ import annotations

from functools import lru_cache

from . import PROJECT_ROOT, archidekt, edhrec
from . import export as X
from . import roles as R
from . import scryfall
from .builder import ARCHIDEKT_MIN_SHARE, ARCHIDEKT_WEIGHT
from .collection import Collection, OwnedCard, default_collection_path, load_collection
from .rules import bracket_rules, detect_commander, parse_decklist, validate


@lru_cache(maxsize=4)
def _collection_at(path: str, mtime: float) -> Collection:
    return load_collection(path)


def collection() -> Collection:
    """The user's collection, re-read automatically when the CSV file changes."""
    path = default_collection_path()
    return _collection_at(str(path), path.stat().st_mtime if path.exists() else 0.0)


def _with_base_deck(base: set[str]) -> Collection:
    """The collection plus the cards of the starting deck (which the user already owns)."""
    cards = dict(collection().cards)
    for name in base:
        cards.setdefault(name.lower(), OwnedCard(name=name, quantity=1, identity=None))
    return Collection(cards)


def _commander(name: str) -> scryfall.Card:
    card = scryfall.get_card(name)
    if not card:
        raise LookupError(f"Carta '{name}' non trovata su Scryfall.")
    return card


def _resolve(commander: str | None, decklist: str) -> tuple[scryfall.Card, list[tuple[int, scryfall.Card]], list[str]]:
    """Commander card (given or detected from the export), the other cards, and names Scryfall doesn't know."""
    name = (commander or "").strip() or detect_commander(decklist)
    if not name:
        raise LookupError("Comandante non indicato e non riconoscibile dalla lista (manca *CMDR* o la sezione 'Commander').")
    cmd = _commander(name)
    entries = parse_decklist(decklist)
    data = scryfall.get_cards([n for _, n in entries])
    deck, not_found = [], []
    for qty, n in entries:
        card = scryfall.lookup(data, n)
        if not card:
            not_found.append(n)
        elif card.name != cmd.name:
            deck.append((qty, card))
    return cmd, deck, not_found


def validate_decklist(commander: str | None, decklist: str, bracket: int = 3, budget_eur: float | None = None,
                      base_decklist: str | None = None, save_as: str | None = None) -> dict:
    """Validate a list; with save_as, also write <save_as>.txt, <save_as>-da-comprare.txt and <save_as>.xlsx in output/."""
    cmd, deck, not_found = _resolve(commander, decklist)
    base: set[str] = set()
    if base_decklist:
        base_cmd, base_deck, _ = _resolve(cmd.name, base_decklist)
        base = {c.name for _, c in base_deck if not c.is_basic} | {base_cmd.name}
    coll = _with_base_deck(base) if base else collection()
    rep = validate(cmd, deck, bracket, budget_eur, coll).as_dict()
    commander_row, rows = X.annotate_deck(cmd, deck, collection(), base)
    rep["commander"] = commander_row
    rep["decklist"] = rows
    rep["decklist_annotated"] = X.annotated_text(commander_row, rows)
    if base:
        final = {c.name for _, c in deck if not c.is_basic}
        rep["swaps"] = {"out": sorted(base - final - {cmd.name}), "in": sorted(final - base)}
    if not_found:
        rep["legal"] = False
        rep["errors"].insert(0, f"Carte non riconosciute: {', '.join(not_found)}")
    if save_as:
        stem = edhrec.slugify(save_as) or edhrec.slugify(cmd.name)
        summary = X.summary_rows(cmd.name, bracket, budget_eur, rep, commander_row, rows)
        rep["files"] = X.write_deck_files(PROJECT_ROOT / "output", stem, commander_row, rows, summary)
    return rep


def analyze_deck(decklist: str, commander: str | None = None, bracket: int = 3,
                 upgrade_budget_eur: float | None = None, limit: int = 40) -> dict:
    """Rate every card of an existing deck against EDHREC + recent Archidekt decks and list the best missing cards."""
    cmd, deck, not_found = _resolve(commander, decklist)
    in_deck = {c.name for _, c in deck} | {cmd.name}
    current = validate(cmd, deck, bracket, None, _with_base_deck(in_deck)).as_dict()
    page = edhrec.commander_page(cmd.name, bracket)
    ed = {e.name.lower(): e for e in page["cards"]}
    arch, arch_info = archidekt.shares(cmd.name, bracket)
    arch_l = {n.lower(): s for n, s in arch.items()}

    def info(name: str) -> dict:
        keys = (name.lower(), name.split(" // ")[0].lower())
        e = next((ed[k] for k in keys if k in ed), None)
        share = next((arch_l[k] for k in keys if k in arch_l), None)
        out = {"inclusion_pct": round(e.inclusion * 100, 1) if e else None,
               "synergy_pct": round(e.synergy * 100, 1) if e else None,
               "archidekt_pct": round(share * 100, 1) if share is not None else None}
        if e:
            score = e.inclusion + 0.5 * e.synergy + ARCHIDEKT_WEIGHT * (share or 0.0)
        elif share:
            score = share
        else:
            score = -1.0
        return out | {"score": round(score, 3)}

    cards = []
    for qty, c in deck:
        if c.is_basic:
            continue
        cards.append({"name": c.name, "type": c.main_type, "cmc": c.cmc, "roles": sorted(R.roles(c)),
                      "game_changer": c.game_changer} | info(c.name))
    cards.sort(key=lambda r: (r["type"] == "Land", r["score"]))

    rules = bracket_rules(bracket)
    identity = set(cmd.color_identity)
    names = [e.name for e in page["cards"]] + [n for n, s in arch.items() if s >= ARCHIDEKT_MIN_SHARE and n.lower() not in ed]
    pool = sorted((n for n in dict.fromkeys(names) if n not in in_deck), key=lambda n: info(n)["score"], reverse=True)
    data = scryfall.get_cards(pool)
    owned_rows, buy_rows = [], []
    for name in pool:
        if len(owned_rows) >= limit and len(buy_rows) >= limit:
            break
        c = scryfall.lookup(data, name)
        if not c or c.name in in_deck or c.is_basic or not c.legal_commander or not set(c.color_identity) <= identity:
            continue
        if (not rules["mass_land_denial"] and R.is_mass_land_denial(c)) or (
                rules["max_extra_turn_cards"] == 0 and R.is_extra_turn(c)):
            continue
        row = {"name": c.name, "type": c.main_type, "cmc": c.cmc, "roles": sorted(R.roles(c)),
               "game_changer": c.game_changer} | info(c.name)
        if collection().owns(c.name):
            owned_rows.append(row | {"owned": True, "eur": 0.0})
        else:
            price, est = scryfall.price_eur(c)
            if upgrade_budget_eur is not None and (price is None or price > upgrade_budget_eur):
                continue
            buy_rows.append(row | {"owned": False, "eur": price, "price_estimated": est})

    return {
        "commander": cmd.name,
        "commander_detected": not (commander or "").strip(),
        "not_found": not_found,
        "edhrec": {k: page[k] for k in ("url", "source_page", "num_decks", "avg_lands", "themes")},
        "archidekt": arch_info,
        "current": {k: current[k] for k in ("legal", "errors", "warnings", "card_count", "land_count", "role_counts",
                                            "game_changers", "spellbook_bracket", "combos")},
        "deck_cards_weakest_first": cards,
        "upgrades_owned": owned_rows[:limit],
        "upgrades_to_buy": buy_rows[:limit],
    }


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


def archidekt_decks(commander: str, bracket: int | None = 3, limit: int = 60,
                    max_price_eur: float | None = None) -> dict:
    """Cards of the most recently updated Archidekt decks for the commander, compared with EDHREC inclusion."""
    cmd = _commander(commander)
    data = archidekt.recent_decks(cmd.name, bracket)
    ed = {e.name.lower(): e for e in edhrec.commander_page(cmd.name, bracket)["cards"]}
    cards = [c for c in data["cards"] if c["name"] != cmd.name]
    sf = scryfall.get_cards([c["name"] for c in cards[: limit * 2]])
    rows = []
    for c in cards:
        if len(rows) >= limit:
            break
        card = scryfall.lookup(sf, c["name"])
        owned = collection().owns(c["name"])
        price = None
        if card and not owned:
            price, _ = scryfall.price_eur(card)
            if max_price_eur is not None and (price is None or price > max_price_eur):
                continue
        e = ed.get(c["name"].lower())
        rows.append({"name": c["name"], "archidekt_pct": round(c["share"] * 100, 1), "decks": c["decks"],
                     "edhrec_inclusion_pct": round(e.inclusion * 100, 1) if e else None,
                     "owned": owned, "eur": 0.0 if owned else price,
                     "game_changer": bool(card and card.game_changer)})
    return {k: data[k] for k in ("source", "bracket", "decks_sampled", "decks")} | {
        "cards": rows,
        "not_on_edhrec": [r["name"] for r in rows if r["edhrec_inclusion_pct"] is None],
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


def import_from_archidekt(url: str) -> dict:
    """Read a public Archidekt deck or collection from its link.

    Deck: returns the decklist as text (commander marked *CMDR*), ready for analyze_deck / validate_decklist.
    Collection: becomes the user's collection (data/collection.csv); the previous file is kept as .bak.csv."""
    import csv

    import httpx

    kind, ident = archidekt.parse_url(url)
    try:
        if kind == "deck":
            return {"kind": "deck"} | archidekt.fetch_deck(ident)
        cards = archidekt.fetch_collection(ident)
    except httpx.HTTPStatusError as e:
        if e.response.status_code in (401, 403):
            raise ValueError(f"Archidekt non consente di leggere questo {'mazzo' if kind == 'deck' else 'collezione'}: "
                             "deve essere pubblico (impostazioni di privacy su Archidekt).") from e
        raise
    if not cards:
        raise ValueError("La collezione Archidekt è vuota: non sostituisco quella attuale.")
    path = default_collection_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if path.exists():
        backup = path.with_name(path.stem + ".bak.csv")
        backup.write_bytes(path.read_bytes())
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Quantity", "Name", "Identities"])
        for c in cards:
            w.writerow([c["quantity"], c["name"], ",".join(c["identity"])])
    return {"kind": "collection", "url": f"https://archidekt.com/collection/v2/{ident}",
            "unique_cards": len(cards), "total_cards": sum(c["quantity"] for c in cards),
            "saved_to": str(path), "previous_collection_backup": str(backup) if backup else None}
