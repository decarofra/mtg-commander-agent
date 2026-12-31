"""MCP server exposing the deckbuilding tools (stdio transport, runs locally)."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from . import tools
from .builder import build_deck
from .rules import combo_check

mcp = FastMCP("mtg-commander")


@mcp.tool()
def build_commander_deck(commander: str, budget_eur: float, bracket: int = 3) -> dict:
    """Build a draft 100-card Commander deck from EDHREC data, the user's collection, a EUR budget
    (Cardmarket prices, owned cards are free) and bracket 3 or 4. Returns deck by type, cost, roles,
    combos, validation and cards left out for budget. Also writes decklist .txt and .json in output/."""
    return build_deck(commander, budget_eur, bracket, tools.collection())


@mcp.tool()
def validate_decklist(commander: str, decklist: str, bracket: int = 3, budget_eur: float | None = None) -> dict:
    """Validate a decklist (one card per line, e.g. '1 Sol Ring'; commander optional) against Commander rules,
    bracket limits (Game Changers, mass land denial, extra turns, combos) and the EUR budget. Also returns each card
    with its owned flag and Cardmarket EUR price ('decklist') and a ready-to-show annotated list ('decklist_annotated')."""
    return tools.validate_decklist(commander, decklist, bracket, budget_eur)


@mcp.tool()
def edhrec_recommendations(commander: str, bracket: int | None = 3, category: str | None = None,
                           limit: int = 60, max_price_eur: float | None = None) -> dict:
    """EDHREC recommendations for a commander (bracket page when available), ranked by inclusion + synergy,
    with lift, ownership and cheapest Cardmarket price. Optional category filter (e.g. 'creatures',
    'instants', 'lands', 'manaartifacts') and max price."""
    return tools.edhrec_recommendations(commander, bracket, category, limit, max_price_eur)


@mcp.tool()
def card_details(names: list[str]) -> list[dict]:
    """Oracle text, color identity, legality, Game Changer flag, roles, cheapest EUR price and ownership."""
    return tools.card_details(names)


@mcp.tool()
def search_my_collection(color_identity: str = "WUBRG", role: str | None = None, name_contains: str | None = None,
                         limit: int = 100) -> list[dict]:
    """Search the user's collection within a color identity (e.g. 'BG'; default all colors). Roles: ramp, draw,
    removal, wipe, tutor, land, extra_turn."""
    return tools.search_collection(color_identity, role, name_contains, limit)


@mcp.tool()
def find_combos(commander: str, cards: list[str], bracket: int = 3) -> dict:
    """Combos in the deck (Commander Spellbook) plus Spellbook's deck bracket estimate. 'not_allowed' lists combos
    forbidden at the target bracket; 'judgement_calls' lists combos the playgroup should agree on."""
    combos, hard, soft, est = combo_check(commander, cards, bracket, with_estimate=True)
    return {
        "spellbook_bracket": est.get("bracket") if est else None,
        "not_allowed": hard,
        "judgement_calls": soft,
        "combos": combos,
    }


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
