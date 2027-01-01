"""Card roles from Scryfall Tagger (community "oracle tags", searchable with otag: on Scryfall).

One search per role over all Commander-legal cards; only the card names are kept, cached for 30 days.
Cards without any of these tags (e.g. from a brand-new set not tagged yet) fall back to the oracle-text heuristics.
"""

from __future__ import annotations

import logging
import os

from .http import DAY, client
from .scryfall import API

log = logging.getLogger(__name__)

TTL = 30 * DAY
QUERIES = {
    "ramp": "otag:ramp -otag:ritual",
    "draw": "otag:draw -otag:cantrip",
    "removal": "(otag:removal or otag:counterspell)",
    "wipe": "otag:sweeper",
    "tutor": "otag:tutor -otag:ramp -t:land",
}
BASE_QUERY = "f:commander -is:digital"

_tags: dict[str, frozenset[str]] | None = None
_failed = False


def _search_names(query: str) -> list[str]:
    client().set_min_interval("api.scryfall.com", 0.55)
    names: list[str] = []
    url, params = f"{API}/cards/search", {"q": f"{query} {BASE_QUERY}", "unique": "cards"}
    while url:
        page = client().request_json("GET", url, params=params, allow_404=True, store=False)
        if not page:
            break
        names += [c["name"] for c in page.get("data", [])]
        url, params = (page.get("next_page"), None) if page.get("has_more") else (None, None)
    return names


def _fetch() -> dict[str, list[str]]:
    log.info("Scarico i ruoli delle carte da Scryfall Tagger (una volta ogni 30 giorni, circa un minuto)...")
    return {role: _search_names(q) for role, q in QUERIES.items()}


def tags() -> dict[str, frozenset[str]] | None:
    """{role: card names}, or None when disabled (MTG_AGENT_NO_TAGGER=1) or unreachable."""
    global _tags, _failed
    if _tags is None and not _failed and not os.environ.get("MTG_AGENT_NO_TAGGER"):
        try:
            data = client().memo("scryfall-tagger-v1", TTL, _fetch)
            _tags = {role: frozenset(names) for role, names in data.items()}
        except Exception as e:  # network down: heuristics only
            log.warning("Scryfall Tagger non raggiungibile (%s): uso solo le euristiche.", e)
            _failed = True
    return _tags


def roles_for(name: str) -> set[str] | None:
    """Tagger roles of a card, or None if the card has no tags (unknown to Tagger)."""
    t = tags()
    if not t:
        return None
    found = {role for role, names in t.items() if name in names}
    return found or None
