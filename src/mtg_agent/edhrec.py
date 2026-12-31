"""EDHREC (unofficial public JSON): popular cards, inclusion rate, synergy and lift per commander."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .http import DAY, client

BASE = "https://json.edhrec.com/pages"
BRACKET_PAGE = {1: "exhibition", 2: "core", 3: "upgraded", 4: "optimized", 5: "cedh"}


@dataclass
class EdhrecCard:
    name: str
    category: str
    num_decks: int
    potential_decks: int
    synergy: float
    lift: float | None

    @property
    def inclusion(self) -> float:
        return self.num_decks / self.potential_decks if self.potential_decks else 0.0


def slugify(name: str) -> str:
    front = name.split(" // ")[0]
    s = unicodedata.normalize("NFKD", front).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"['’,.]", "", s)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def _fetch(slug: str, suffix: str | None):
    path = f"{BASE}/commanders/{slug}" + (f"/{suffix}" if suffix else "") + ".json"
    return client().request_json("GET", path, ttl=DAY, allow_404=True)


def commander_page(commander_name: str, bracket: int | None = None) -> dict:
    """Return EDHREC recommendations. Uses the bracket-specific page when it has enough data."""
    slug = slugify(commander_name)
    base = _fetch(slug, None)
    if not base:
        raise LookupError(f"EDHREC non ha una pagina per '{commander_name}' (slug '{slug}').")

    page, source = base, "all"
    if bracket in BRACKET_PAGE:
        bp = _fetch(slug, BRACKET_PAGE[bracket])
        bp_decks = ((bp or {}).get("container", {}).get("json_dict", {}).get("card") or {}).get("num_decks") or 0
        if bp and bp_decks >= 30 and bp.get("container", {}).get("json_dict", {}).get("cardlists"):
            page, source = bp, BRACKET_PAGE[bracket]

    cards: dict[str, EdhrecCard] = {}
    for pg in ([page, base] if page is not base else [page]):
        for cl in pg.get("container", {}).get("json_dict", {}).get("cardlists", []):
            for cv in cl.get("cardviews", []):
                name = cv.get("name")
                if not name or name.lower() in cards:
                    continue
                cards[name.lower()] = EdhrecCard(
                    name=name,
                    category=cl.get("tag", ""),
                    num_decks=int(cv.get("num_decks") or 0),
                    potential_decks=int(cv.get("potential_decks") or 0),
                    synergy=float(cv.get("synergy") or 0.0),
                    lift=cv.get("lift"),
                )

    avg_lands = None
    for slice_ in (page.get("panels", {}).get("piechart", {}) or {}).get("content", []) or []:
        if slice_.get("label") == "Land":
            avg_lands = slice_.get("value")

    themes = []
    for t in page.get("panels", {}).get("taglinks", []) or []:
        if isinstance(t, dict) and t.get("value"):
            themes.append({"theme": t["value"], "decks": t.get("count")})

    card_info = page.get("container", {}).get("json_dict", {}).get("card") or {}
    return {
        "slug": slug,
        "source_page": source,
        "url": f"https://edhrec.com/commanders/{slug}" + ("" if source == "all" else f"/{source}"),
        "num_decks": card_info.get("num_decks"),
        "avg_lands": avg_lands,
        "mana_curve": page.get("panels", {}).get("mana_curve"),
        "themes": themes[:10],
        "cards": list(cards.values()),
    }
