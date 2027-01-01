"""Recent real decks from Archidekt's public API: a second opinion next to EDHREC's aggregate numbers.

Search: latest updated Commander decks with this commander, the requested bracket and 99+ cards. Then each deck
is read and cards are counted (commander, basics, maybeboard and sideboard excluded). Only the aggregate is cached.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from urllib.parse import quote

from .http import DAY, client

log = logging.getLogger(__name__)

API = "https://archidekt.com/api"
TTL = 3 * DAY
COMMANDER_FORMAT = 3
BASICS = {"Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes"}
_SKIP_CATEGORIES = {"maybeboard", "sideboard", "considering"}


def _deck_cards(deck: dict) -> tuple[set[str], set[str]]:
    """(commanders, other card names) of an Archidekt deck, basics excluded."""
    commanders, cards = _deck_entries(deck)
    return {n for _, n in commanders}, {n for _, n in cards} - BASICS


def _collect(commander: str, bracket: int | None, max_decks: int) -> dict:
    client().set_min_interval("archidekt.com", 1.0)
    params = {"commanderName": commander, "deckFormat": COMMANDER_FORMAT, "orderBy": "-updatedAt",
              "size": 99, "sizeLogic": "GTE"}
    if bracket:
        params["edhBracket"] = bracket
    found = client().request_json("GET", f"{API}/decks/v3/", params=params, store=False)
    counts: Counter[str] = Counter()
    decks = []
    for d in found.get("results", []):
        if len(decks) >= max_decks:
            break
        if not 99 <= (d.get("size") or 0) <= 101:
            continue
        try:
            deck = client().request_json("GET", f"{API}/decks/{d['id']}/", store=False, allow_404=True)
        except Exception:  # private or deleted deck
            continue
        if not deck:
            continue
        commanders, cards = _deck_cards(deck)
        if commander.lower() not in {c.lower() for c in commanders} or len(cards) < 50:
            continue
        counts.update(cards)
        decks.append({"name": d.get("name"), "url": f"https://archidekt.com/decks/{d['id']}",
                      "updated": (d.get("updatedAt") or "")[:10], "views": d.get("viewCount")})
    n = len(decks)
    return {
        "source": f"https://archidekt.com/search/decks?commanderName={quote(commander)}&orderBy=-updatedAt",
        "bracket": bracket,
        "decks_sampled": n,
        "decks": decks,
        "cards": [{"name": name, "decks": k, "share": round(k / n, 3)} for name, k in counts.most_common()] if n else [],
    }


def recent_decks(commander: str, bracket: int | None = 3, max_decks: int = 15) -> dict:
    """Card frequencies over the most recently updated Archidekt decks for this commander and bracket.
    Falls back to all brackets when there are too few decks at the requested one."""
    key = f"archidekt-v1:{commander.lower()}:{bracket}:{max_decks}"
    data = client().memo(key, TTL, lambda: _collect(commander, bracket, max_decks))
    if bracket and data["decks_sampled"] < 5:
        data = client().memo(f"archidekt-v1:{commander.lower()}:None:{max_decks}", TTL,
                             lambda: _collect(commander, None, max_decks))
    return data


def shares(commander: str, bracket: int | None = 3) -> tuple[dict[str, float], dict]:
    """({card name: share of recent Archidekt decks}, info about the sample); empty if Archidekt is unreachable."""
    try:
        data = recent_decks(commander, bracket)
    except Exception as e:
        log.warning("Archidekt non raggiungibile (%s): uso solo EDHREC.", e)
        return {}, {"decks_sampled": 0, "error": str(e)}
    info = {k: data[k] for k in ("source", "bracket", "decks_sampled")}
    return {c["name"]: c["share"] for c in data["cards"]}, info


# ---------------------------------------------------------------------------------------------------------------
# Import from a link pasted by the user

_URL = re.compile(r"archidekt\.com/(?:api/)?(decks|collection)(?:/v2)?/(\d+)", re.I)


def parse_url(url: str) -> tuple[str, int]:
    """('deck' | 'collection', id) from an Archidekt deck or collection link."""
    m = _URL.search(url or "")
    if not m:
        raise ValueError(f"Non è un link Archidekt a un mazzo o a una collezione: {url!r}")
    return ("deck" if m.group(1).lower() == "decks" else "collection"), int(m.group(2))


def _deck_entries(deck: dict) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """(commanders, other cards) with quantities; maybeboard, sideboard and excluded categories are skipped."""
    excluded = {c["name"].lower() for c in deck.get("categories", []) if not c.get("includedInDeck", True)}
    excluded |= _SKIP_CATEGORIES
    commanders: Counter[str] = Counter()
    cards: Counter[str] = Counter()
    for entry in deck.get("cards", []):
        cats = {c.lower() for c in entry.get("categories") or []}
        name = (entry.get("card", {}).get("oracleCard") or {}).get("name")
        if not name or cats & excluded:
            continue
        (commanders if "commander" in cats else cards)[name] += int(entry.get("quantity") or 1)
    return [(q, n) for n, q in commanders.items()], sorted(((q, n) for n, q in cards.items()), key=lambda x: x[1])


def fetch_deck(deck_id: int) -> dict:
    """A public Archidekt deck as a plain decklist (commander marked with *CMDR*)."""
    client().set_min_interval("archidekt.com", 1.0)
    deck = client().request_json("GET", f"{API}/decks/{deck_id}/", store=False, allow_404=True)
    if not deck:
        raise ValueError(f"Mazzo Archidekt {deck_id} non trovato o privato: rendilo pubblico o non in elenco.")
    commanders, cards = _deck_entries(deck)
    lines = [f"{q} {n} *CMDR*" for q, n in commanders] + [f"{q} {n}" for q, n in cards]
    return {"name": deck.get("name"), "url": f"https://archidekt.com/decks/{deck_id}",
            "commanders": [n for _, n in commanders], "cards": sum(q for q, _ in commanders + cards),
            "decklist": "\n".join(lines)}


def fetch_collection(collection_id: int) -> list[dict]:
    """All cards of a public Archidekt collection, merged by card name: [{name, quantity, identity}]."""
    client().set_min_interval("archidekt.com", 1.0)
    url: str | None = f"{API}/collection/{collection_id}/?page=1"
    merged: dict[str, dict] = {}
    while url:
        page = client().request_json("GET", url.replace("http://", "https://"), store=False, allow_404=True)
        if not page:
            raise ValueError(f"Collezione Archidekt {collection_id} non trovata o privata: rendila pubblica.")
        for e in page.get("results", []):
            oc = (e.get("card") or {}).get("oracleCard") or {}
            name = oc.get("name")
            if not name:
                continue
            row = merged.setdefault(name.lower(), {"name": name, "quantity": 0,
                                                   "identity": list(oc.get("colorIdentity") or [])})
            row["quantity"] += int(e.get("quantity") or 1)
        url = page.get("next")
    return sorted(merged.values(), key=lambda r: r["name"])
