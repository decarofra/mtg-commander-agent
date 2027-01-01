"""Card roles (ramp, draw, removal, wipes, tutors) from Scryfall Tagger, with oracle-text heuristics as fallback,
plus bracket-sensitive effects."""

from __future__ import annotations

import re

from . import tagger
from .scryfall import Card

CORE_ROLES = ("ramp", "draw", "removal", "wipe")

_RAMP = [
    r"(^|\n)\{t\}: add ",
    r"(^|\n)sacrifice (a|another) (creature|artifact)[^:\n]*: add ",
    r"search your library for (a|up to \w+) (basic )?(land|forest|plains|island|swamp|mountain)[^.]*onto the battlefield",
    r"put (a|up to \w+) land cards? from your hand onto the battlefield",
    r"you may play (an )?additional lands?",
    r"create (a|two|three|x) treasure",
]
_DRAW = [
    r"draws? (two|three|four|five|seven|x|that many) cards",
    r"draw cards equal",
    r"whenever [^.]*(you )?(may )?draws? a card",
    r"(^|\n)[^\n]*\{t\}[^\n:]*: [^\n]*draw a card",
    r"exile the top [^.]* you may (play|cast)",
    r"look at the top [^.]* put [^.]* into your hand",
]
_REMOVAL = [
    r"(destroy|exile) target (creature|artifact|enchantment|planeswalker|permanent|nonland|nonartifact|noncreature|nonenchantment|battle)",
    r"(destroy|exile) (up to \w+ )?target",
    r"counter target (spell|noncreature|creature|activated|ability)",
    r"deals? (\d+|x) damage to (target|any target|up to)",
    r"(target|each) (opponent|player) sacrifices",
    r"return target nonland permanent",
]
_WIPE = [
    r"(destroy|exile) all (creatures|nonland|permanents|artifacts|enchantments|other|non)",
    r"deals? (\d+|x) damage to each creature",
    r"return all (nonland|creatures)",
    r"each creature gets -",
    r"all creatures get -",
]
_TUTOR = [r"search your library for (a|an|up to \w+) (card|creature|artifact|enchantment|instant|sorcery|planeswalker)(?! .*land)"]

MASS_LAND_DENIAL_NAMES = {
    "Armageddon", "Ravages of War", "Catastrophe", "Jokulhaups", "Obliterate", "Decree of Annihilation",
    "Ruination", "Sunder", "Devastation", "Wildfire", "Burning of Xinye", "Impending Disaster",
    "Winter Orb", "Static Orb", "Rising Waters", "Hokori, Dust Drinker", "Back to Basics", "Blood Moon",
    "Magus of the Moon", "Contamination", "Epicenter", "Tectonic Break", "Boom // Bust", "Global Ruin",
    "Keldon Firebombers", "Numot, the Devastator", "Myojin of Infinite Rage", "Death Cloud", "Destructive Force",
}
_MLD = [
    r"(destroy|exile|return) all (non\w+ )?lands",
    r"each player sacrifices (all|\w+) lands",
    r"lands don't untap",
]


def _match(patterns, text: str) -> bool:
    return any(re.search(p, text) for p in patterns)


def roles(card: Card) -> set[str]:
    """Roles of a card: Scryfall Tagger when the card is tagged, oracle-text heuristics otherwise."""
    if card.is_land:
        return {"land"}
    tagged = tagger.roles_for(card.name)
    out: set[str] = set()
    if tagged is not None:
        out = set(tagged)
        if "wipe" in out:
            out.discard("removal")
        if card.cmc > 4:
            out.discard("ramp")
    else:
        t = re.sub(r"\([^)]*\)", "", card.oracle_text.lower()).replace(card.front_name.lower(), "~")
        if _match(_RAMP, t) and card.cmc <= 4:
            out.add("ramp")
        if _match(_DRAW, t):
            out.add("draw")
        if _match(_WIPE, t):
            out.add("wipe")
        elif _match(_REMOVAL, t):
            out.add("removal")
        if _match(_TUTOR, t):
            out.add("tutor")
    if is_extra_turn(card):
        out.add("extra_turn")
    if is_mass_land_denial(card):
        out.add("mass_land_denial")
    return out


def is_extra_turn(card: Card) -> bool:
    return "extra turn" in card.oracle_text.lower() and "Land" not in card.front_type


def is_mass_land_denial(card: Card) -> bool:
    return card.name in MASS_LAND_DENIAL_NAMES or _match(_MLD, card.oracle_text.lower())


def color_pips(card: Card) -> dict[str, int]:
    return {c: card.mana_cost.count("{" + c) + card.mana_cost.count("/" + c + "}") for c in "WUBRG"}
