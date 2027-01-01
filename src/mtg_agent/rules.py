"""Commander deck validation: construction rules, bracket constraints and budget."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import roles as R
from . import scryfall
from .collection import Collection
from .scryfall import Card

SUPPORTED_BRACKETS = (3, 4)


def bracket_rules(bracket: int) -> dict:
    if bracket == 3:
        return {
            "max_game_changers": 3,
            "mass_land_denial": False,
            "max_extra_turn_cards": 1,
            "check_combos": True,
            "summary": "Max 3 Game Changers; niente mass land denial; niente catene di turni extra; "
            "niente combo a 2 carte che vincono/generano infinito presto (verdetto 'estimate-bracket' di Commander Spellbook).",
        }
    if bracket == 4:
        return {
            "max_game_changers": None,
            "mass_land_denial": True,
            "max_extra_turn_cards": None,
            "check_combos": False,
            "summary": "Nessuna restrizione oltre a banlist e regole di costruzione (deck ottimizzato, non cEDH).",
        }
    raise ValueError(f"Bracket {bracket} non supportato: usa 3 o 4.")


_RULE_IT = {
    "two_card_combo": "combo infinita a 2 carte",
    "contextual_two_card_combo": "combo a 2 carte contestuale",
    "three_card_combo_with_commander": "combo a 3 carte con il comandante",
    "win_from_one_permanent": "vittoria da un singolo permanente",
    "game_changer": "Game Changer",
    "mass_land_denial": "mass land denial",
    "extra_turn": "turni extra",
}


def combo_check(commander: str, cards: list[str], bracket: int, with_estimate: bool = False):
    """Combos in the deck plus Spellbook's verdicts for the target bracket: (combos, hard, soft[, estimate])."""
    from . import spellbook

    combos = spellbook.find_combos(commander, cards)
    est = spellbook.estimate_bracket(commander, cards)
    hard, soft = spellbook.violations(est, combos, bracket)
    # Card-count rules (GC, MLD, extra turns) are enforced by our own checks.
    hard = [v for v in hard if v["variants"]]
    soft = [v for v in soft if v["variants"]]
    return (combos, hard, soft, est) if with_estimate else (combos, hard, soft)


@dataclass
class ValidationReport:
    legal: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    card_count: int = 0
    game_changers: list[str] = field(default_factory=list)
    extra_turn_cards: list[str] = field(default_factory=list)
    mass_land_denial: list[str] = field(default_factory=list)
    combos: list[dict] = field(default_factory=list)
    spellbook_bracket: int | None = None
    cost_to_buy_eur: float = 0.0
    owned_value_eur: float = 0.0
    budget_eur: float | None = None
    to_buy: list[dict] = field(default_factory=list)
    role_counts: dict[str, int] = field(default_factory=dict)
    land_count: int = 0

    def as_dict(self) -> dict:
        return self.__dict__.copy()


_MARKERS = re.compile(r"\s*(\*[A-Za-z]+\*|\[[^\]]*\]|\^[^^]*\^)")
_LINE = re.compile(r"^\s*(?:(\d+)\s*x?\s+)?(.+?)\s*(?:\([A-Za-z0-9]+\).*)?\s*$")


def parse_decklist(text: str) -> list[tuple[int, str]]:
    """Parse '1 Sol Ring', '1x Sol Ring (C17) 223 *F*', 'Sol Ring [Ramp]'. Ignores headers and comments."""
    out = []
    for raw in text.lstrip("\ufeff").splitlines():
        line = _MARKERS.sub("", raw).strip()
        if not line or line.startswith(("//", "#")) or line.endswith(":") or line.lower() in {"deck", "commander", "sideboard"}:
            continue
        m = _LINE.match(line)
        if m:
            out.append((int(m.group(1) or 1), m.group(2).strip()))
    return out


_CMDR_TAG = re.compile(r"\*CMDR\*|\[[^\]]*commander", re.I)
_CMDR_HEADER = re.compile(r"^\s*(commanders?|comandanti?)\s*(\(\d+\))?\s*:?\s*$", re.I)


def detect_commander(text: str) -> str | None:
    """Find the commander in an Archidekt/Moxfield/MTGO-style export (*CMDR*, [Commander] tag or 'Commander' header)."""
    lines = text.lstrip("\ufeff").splitlines()
    for raw in lines:
        if _CMDR_TAG.search(raw):
            entries = parse_decklist(raw)
            if entries:
                return entries[0][1]
    for i, raw in enumerate(lines):
        if _CMDR_HEADER.match(raw):
            for nxt in lines[i + 1:]:
                entries = parse_decklist(nxt)
                if entries:
                    return entries[0][1]
    return None


def _any_number_allowed(card: Card) -> bool:
    return card.is_basic or "a deck can have any number of cards named" in card.oracle_text.lower()


def validate(
    commander: Card,
    deck: list[tuple[int, Card]],
    bracket: int,
    budget_eur: float | None,
    collection: Collection,
    check_combos: bool = True,
) -> ValidationReport:
    rules = bracket_rules(bracket)
    rep = ValidationReport(legal=True, budget_eur=budget_eur)
    identity = set(commander.color_identity)

    if not commander.can_be_commander:
        rep.errors.append(f"{commander.name} non può essere comandante (non è una creatura leggendaria).")
    if not commander.legal_commander:
        rep.errors.append(f"{commander.name} è bannato in Commander.")

    rep.card_count = 1 + sum(q for q, _ in deck)
    if rep.card_count != 100:
        rep.errors.append(f"Il mazzo ha {rep.card_count} carte (comandante incluso): devono essere esattamente 100.")

    seen: dict[str, int] = {}
    for qty, c in deck:
        seen[c.name] = seen.get(c.name, 0) + qty
    for name, qty in seen.items():
        card = next(c for _, c in deck if c.name == name)
        if name == commander.name:
            rep.errors.append(f"{name} è il comandante: non può essere anche nelle 99.")
        if qty > 1 and not _any_number_allowed(card):
            rep.errors.append(f"{name} compare {qty} volte (regola singleton).")
        if not card.legal_commander:
            rep.errors.append(f"{name} non è legale in Commander (bannato o non valido).")
        outside = set(card.color_identity) - identity
        if outside:
            rep.errors.append(f"{name} ha identità {''.join(card.color_identity)}, fuori da quella del comandante ({''.join(commander.color_identity) or 'C'}).")

    cards = [c for _, c in deck]
    rep.game_changers = sorted({c.name for c in cards if c.game_changer} | ({commander.name} if commander.game_changer else set()))
    rep.extra_turn_cards = sorted({c.name for c in cards if R.is_extra_turn(c)})
    rep.mass_land_denial = sorted({c.name for c in cards if R.is_mass_land_denial(c)})

    if rules["max_game_changers"] is not None and len(rep.game_changers) > rules["max_game_changers"]:
        rep.errors.append(f"Bracket {bracket}: {len(rep.game_changers)} Game Changers (max {rules['max_game_changers']}).")
    if not rules["mass_land_denial"] and rep.mass_land_denial:
        rep.errors.append(f"Bracket {bracket}: mass land denial non ammessa ({', '.join(rep.mass_land_denial)}).")
    if rules["max_extra_turn_cards"] is not None and len(rep.extra_turn_cards) > rules["max_extra_turn_cards"]:
        rep.errors.append(f"Bracket {bracket}: troppe carte da turno extra, rischio di catene ({', '.join(rep.extra_turn_cards)}).")
    if bracket == 4 and not rep.game_changers:
        rep.warnings.append("Nessuna Game Changer: per contenuto il mazzo potrebbe essere più vicino al bracket 3.")

    if check_combos:
        combos, hard, soft, est = combo_check(commander.name, sorted(seen), bracket, with_estimate=True)
        rep.combos = combos
        rep.spellbook_bracket = est.get("bracket") if est else None
        if est is None:
            rep.warnings.append("Stima del bracket di Commander Spellbook non disponibile: combo non verificate.")
        for v in hard:
            rep.errors.append(f"Bracket {bracket}: combo/pattern non ammesso ({_RULE_IT.get(v['rule'], v['rule'])}: {' + '.join(v['cards']) or '?'}).")
        for v in soft:
            rep.warnings.append(f"Da valutare al tavolo ({_RULE_IT.get(v['rule'], v['rule'])}: {' + '.join(v['cards']) or '?'}).")

    for c in [commander] + list({c.name: c for c in cards}.values()):
        if c.is_basic:
            continue
        price, estimated = scryfall.price_eur(c)
        if collection.owns(c.name):
            rep.owned_value_eur += price or 0
            continue
        if price is None:
            rep.warnings.append(f"Prezzo EUR non disponibile per {c.name}.")
        rep.cost_to_buy_eur += price or 0
        rep.to_buy.append({"name": c.name, "eur": price, "estimated": estimated})
    rep.cost_to_buy_eur = round(rep.cost_to_buy_eur, 2)
    rep.owned_value_eur = round(rep.owned_value_eur, 2)
    rep.to_buy.sort(key=lambda x: -(x["eur"] or 0))
    if budget_eur is not None and rep.cost_to_buy_eur > budget_eur:
        rep.errors.append(f"Budget superato: {rep.cost_to_buy_eur:.2f}€ da comprare, budget {budget_eur:.2f}€.")

    counts: dict[str, int] = {}
    for qty, c in deck:
        for role in R.roles(c):
            counts[role] = counts.get(role, 0) + (qty if role == "land" else 1)
    rep.role_counts = counts
    rep.land_count = counts.get("land", 0)
    for role, minimum in (("ramp", 8), ("draw", 8), ("removal", 6)):
        if counts.get(role, 0) < minimum:
            rep.warnings.append(f"Pochi slot di {role}: {counts.get(role, 0)} (consigliati almeno {minimum}).")
    if not 32 <= rep.land_count <= 40:
        rep.warnings.append(f"Numero di terre insolito: {rep.land_count}.")

    rep.legal = not rep.errors
    return rep
