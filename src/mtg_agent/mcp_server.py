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
    combos, validation and cards left out for budget. Also writes to output/ a draft .xlsx (decklist with owned
    status and prices + 'Da comprare' sheet), a full .txt, a to-buy .txt, .json and .md."""
    return build_deck(commander, budget_eur, bracket, tools.collection())


@mcp.tool()
def validate_decklist(decklist: str, commander: str = "", bracket: int = 3, budget_eur: float | None = None,
                      base_decklist: str | None = None) -> dict:
    """Validate a decklist (one card per line, e.g. '1 Sol Ring'; Archidekt/Moxfield exports accepted) against
    Commander rules, bracket limits (Game Changers, mass land denial, extra turns, combos) and the EUR budget.
    commander: leave empty to detect it from the list (*CMDR* or 'Commander' section).
    base_decklist: when upgrading an existing deck, pass the ORIGINAL list here: its cards count as owned, so the
    budget only covers new purchases, and 'swaps' reports cards out/in.
    Also returns each card with its owned flag and Cardmarket EUR price ('decklist') and a ready-to-show annotated
    list ('decklist_annotated')."""
    return tools.validate_decklist(commander, decklist, bracket, budget_eur, base_decklist)


@mcp.tool()
def save_deck_files(decklist: str, name: str, commander: str = "", bracket: int = 3, budget_eur: float | None = None,
                    base_decklist: str | None = None) -> dict:
    """Save the FINAL decklist (after your swaps) to output/: '<name>.xlsx' (sheets Riepilogo, Decklist with
    owned status + Cardmarket price + link, Da comprare with total), '<name>.txt' (full list to import) and
    '<name>-da-comprare.txt' (only cards to buy, importable as a Cardmarket wants list). Same arguments as
    validate_decklist, plus name (e.g. 'meren-b3-100eur' or 'precon-upgrade'). Returns the validation and 'files'."""
    return tools.validate_decklist(commander, decklist, bracket, budget_eur, base_decklist, save_as=name)


@mcp.tool()
def analyze_deck(decklist: str, commander: str = "", bracket: int = 3, upgrade_budget_eur: float | None = None,
                 limit: int = 40) -> dict:
    """Analyze an existing deck (e.g. a precon) for upgrades. Returns the current deck state (legality, roles, lands,
    Game Changers, combos), every card rated with EDHREC inclusion/synergy for this commander sorted weakest first
    (cut candidates; score -1 = not on EDHREC), and the best missing cards: 'upgrades_owned' (in the user's
    collection, free) and 'upgrades_to_buy' (with Cardmarket EUR price, filtered to <= upgrade_budget_eur).
    commander: leave empty to detect it from the list."""
    return tools.analyze_deck(decklist, commander, bracket, upgrade_budget_eur, limit)


@mcp.tool()
def edhrec_recommendations(commander: str, bracket: int | None = 3, category: str | None = None,
                           limit: int = 60, max_price_eur: float | None = None) -> dict:
    """EDHREC recommendations for a commander (bracket page when available), ranked by inclusion + synergy,
    with lift, ownership and cheapest Cardmarket price. Optional category filter (e.g. 'creatures',
    'instants', 'lands', 'manaartifacts') and max price."""
    return tools.edhrec_recommendations(commander, bracket, category, limit, max_price_eur)


@mcp.tool()
def archidekt_decks(commander: str, bracket: int | None = 3, limit: int = 60, max_price_eur: float | None = None) -> dict:
    """Second opinion next to EDHREC: card frequencies in the most recently updated real decks on Archidekt for this
    commander and bracket (falls back to all brackets if too few). Each card has archidekt_pct (share of sampled
    decks), edhrec_inclusion_pct for comparison, ownership and cheapest Cardmarket EUR price. 'not_on_edhrec' lists
    cards played there but absent from EDHREC (new trends or niche tech); 'decks' links the sampled lists."""
    return tools.archidekt_decks(commander, bracket, limit, max_price_eur)


@mcp.tool()
def import_from_archidekt(url: str) -> dict:
    """Use this when the user pastes an Archidekt link (archidekt.com/decks/<id>/... or archidekt.com/collection/...).
    Deck link: returns 'decklist' as text (commander marked *CMDR*) plus 'commanders': pass that text to
    analyze_deck / validate_decklist as if the user had attached it. Collection link: downloads the whole public
    collection (about 1 second every 25 cards) and makes it the user's collection for all other tools
    (data/collection.csv, previous file kept as collection.bak.csv). Both must be public on Archidekt."""
    return tools.import_from_archidekt(url)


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
