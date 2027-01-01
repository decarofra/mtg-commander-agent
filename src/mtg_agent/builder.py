"""Draft deck builder: EDHREC data + collection + budget + bracket constraints.

The result is a solid, rules-valid starting point; the LLM agent then reviews and explains it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from . import PROJECT_ROOT
from . import archidekt, edhrec
from . import export as X
from . import roles as R
from . import scryfall
from .collection import Collection, load_collection
from .rules import bracket_rules, validate
from .scryfall import Card

OWNED_BONUS = 0.12
PRICE_WEIGHT = 2.0
ARCHIDEKT_WEIGHT = 0.3
ARCHIDEKT_MIN_SHARE = 0.25
RESERVE_PER_OPEN_SLOT = 0.25
ROLE_QUOTAS = {"ramp": 10, "draw": 10, "removal": 8, "wipe": 3}
ROLE_SOFT_CAPS = {"ramp": 13, "draw": 14, "removal": 13, "wipe": 4}
NONBASIC_CAP = {0: 8, 1: 8, 2: 12, 3: 16, 4: 18, 5: 20}
BASIC_FOR = {"W": "Plains", "U": "Island", "B": "Swamp", "R": "Mountain", "G": "Forest"}


@dataclass
class Candidate:
    card: Card
    owned: bool
    price: float | None
    price_estimated: bool
    score: float
    eff: float
    roles: set[str]
    source: str
    inclusion: float | None = None
    synergy: float | None = None
    lift: float | None = None
    archidekt_share: float | None = None
    reasons: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        return {
            "name": self.card.name,
            "type": self.card.main_type,
            "cmc": self.card.cmc,
            "roles": sorted(self.roles - {"land"}),
            "owned": self.owned,
            "eur": None if self.owned else self.price,
            "inclusion_pct": round(self.inclusion * 100, 1) if self.inclusion is not None else None,
            "synergy_pct": round(self.synergy * 100, 1) if self.synergy is not None else None,
            "lift": round(self.lift, 2) if self.lift else None,
            "archidekt_pct": round(self.archidekt_share * 100, 1) if self.archidekt_share is not None else None,
            "game_changer": self.card.game_changer,
            "source": self.source,
        }


def _make_candidate(card: Card, collection: Collection, budget: float, ed: edhrec.EdhrecCard | None,
                    arch_share: float | None = None) -> Candidate | None:
    owned = collection.owns(card.name)
    if owned:
        price, est = (card.eur or 0.0), False
    else:
        price, est = scryfall.price_eur(card)
        if price is None:
            return None
    rl = R.roles(card)
    if ed:
        score = ed.inclusion + 0.5 * ed.synergy + ARCHIDEKT_WEIGHT * (arch_share or 0.0)
        source = "edhrec"
    elif arch_share and arch_share >= ARCHIDEKT_MIN_SHARE:
        score = arch_share
        source = "archidekt"
    else:
        core = len(rl & set(R.CORE_ROLES))
        if not core and not card.is_land:
            score = 0.0
        else:
            score = 0.05 + 0.04 * core - 0.005 * card.cmc
        source = "collezione"
    eff = score + (OWNED_BONUS if owned else -PRICE_WEIGHT * price / max(budget, 1.0))
    return Candidate(
        card=card, owned=owned, price=price, price_estimated=est, score=score, eff=eff, roles=rl, source=source,
        inclusion=ed.inclusion if ed else None, synergy=ed.synergy if ed else None, lift=ed.lift if ed else None,
        archidekt_share=arch_share,
    )


def _basics(chosen: list[Candidate], identity: list[str], n: int) -> dict[str, int]:
    if n <= 0:
        return {}
    if not identity:
        return {"Wastes": n}
    pips = {c: 0 for c in identity}
    for cand in chosen:
        for color, k in R.color_pips(cand.card).items():
            if color in pips:
                pips[color] += k
    total = sum(pips.values()) or len(identity)
    raw = {c: (pips[c] or 1) / max(total, 1) * n for c in identity}
    alloc = {c: max(1, math.floor(v)) for c, v in raw.items()}
    while sum(alloc.values()) > n:
        alloc[max(alloc, key=alloc.get)] -= 1
    for c in sorted(identity, key=lambda c: raw[c] - math.floor(raw[c]), reverse=True):
        if sum(alloc.values()) >= n:
            break
        alloc[c] += 1
    return {BASIC_FOR[c]: k for c, k in alloc.items() if k > 0}


def build_deck(
    commander_name: str,
    budget_eur: float,
    bracket: int = 3,
    collection: Collection | None = None,
    output_dir: str | Path | None = None,
) -> dict:
    rules = bracket_rules(bracket)
    collection = collection if collection is not None else load_collection()
    notes: list[str] = []

    commander = scryfall.get_card(commander_name)
    if not commander:
        raise LookupError(f"Carta '{commander_name}' non trovata su Scryfall.")
    if not commander.can_be_commander:
        raise ValueError(f"{commander.name} non può essere un comandante.")
    identity = set(commander.color_identity)

    budget_left = float(budget_eur)
    commander_owned = collection.owns(commander.name)
    commander_price, _ = scryfall.price_eur(commander)
    if not commander_owned and commander_price:
        budget_left -= commander_price
        notes.append(f"Il comandante non è in collezione: {commander_price:.2f}€ scalati dal budget.")
    if budget_left < 0:
        raise ValueError(f"Il budget non basta nemmeno per il comandante ({commander_price:.2f}€).")

    page = edhrec.commander_page(commander.name, bracket)
    ed_by_name = {c.name.lower(): c for c in page["cards"]}
    arch, arch_info = archidekt.shares(commander.name, bracket)
    arch_by_name = {n.lower(): s for n, s in arch.items()}
    arch_extra = [n for n, s in arch.items() if s >= ARCHIDEKT_MIN_SHARE and n.lower() not in ed_by_name]
    if arch_info["decks_sampled"]:
        notes.append(f"Archidekt: {arch_info['decks_sampled']} mazzi recenti usati come seconda fonte "
                     f"({len(arch_extra)} carte frequenti lì ma assenti da EDHREC aggiunte ai candidati).")

    owned_in_id = [o.name for o in collection.in_identity(identity)]
    pool = [c.name for c in page["cards"]] + arch_extra + owned_in_id
    card_data = scryfall.get_cards(pool)

    candidates: dict[str, Candidate] = {}
    for name in pool:
        card = scryfall.lookup(card_data, name)
        if not card or card.name in candidates or card.name == commander.name or card.is_basic:
            continue
        if not card.legal_commander or not set(card.color_identity) <= identity:
            continue
        ed = ed_by_name.get(card.name.lower()) or ed_by_name.get(card.front_name.lower())
        share = arch_by_name.get(card.name.lower(), arch_by_name.get(card.front_name.lower()))
        cand = _make_candidate(card, collection, float(budget_eur), ed, share)
        if cand:
            candidates[card.name] = cand

    land_target = int(min(38, max(33, round(page.get("avg_lands") or 36))))
    nonland_slots = 99 - land_target
    nonbasic_cap = NONBASIC_CAP[len(identity)]

    chosen: list[Candidate] = []
    chosen_names: set[str] = set()
    gc_count = 1 if commander.game_changer else 0
    extra_turns = 0
    role_have = {r: 0 for r in ROLE_QUOTAS}
    skipped_budget: list[Candidate] = []
    combo_banned: set[str] = set()

    def n_nonland() -> int:
        return sum(1 for c in chosen if not c.card.is_land)

    def n_nonbasic() -> int:
        return sum(1 for c in chosen if c.card.is_land)

    def allowed(c: Candidate) -> str | None:
        nonlocal gc_count, extra_turns
        if c.card.name in chosen_names:
            return "dup"
        if c.card.name in combo_banned:
            return "combo"
        if rules["max_game_changers"] is not None and c.card.game_changer and gc_count >= rules["max_game_changers"]:
            return "gc"
        if not rules["mass_land_denial"] and "mass_land_denial" in c.roles:
            return "mld"
        if rules["max_extra_turn_cards"] is not None and "extra_turn" in c.roles and extra_turns >= rules["max_extra_turn_cards"]:
            return "extra"
        if not c.owned and (c.price or 0) > budget_left + 1e-9:
            return "budget"
        # Keep some money for the slots still open, so cheap staples are not priced out later.
        open_slots = max(0, nonland_slots - n_nonland() - 1)
        if not c.owned and (c.price or 0) > 1.0 and (c.price or 0) > budget_left - RESERVE_PER_OPEN_SLOT * open_slots:
            return "budget"
        core = c.roles & set(ROLE_SOFT_CAPS)
        if core and all(role_have[r] >= ROLE_SOFT_CAPS[r] for r in core) and (c.synergy or 0) < 0.15:
            return "role_cap"
        return None

    def take(c: Candidate) -> None:
        nonlocal budget_left, gc_count, extra_turns
        chosen.append(c)
        chosen_names.add(c.card.name)
        if not c.owned:
            budget_left -= c.price or 0
        gc_count += c.card.game_changer
        extra_turns += "extra_turn" in c.roles
        for r in ROLE_QUOTAS:
            role_have[r] += r in c.roles

    ordered = sorted(candidates.values(), key=lambda c: c.eff, reverse=True)

    # Phase 1: secure the role quotas (ramp, draw, removal, wipes) with the best value cards.
    for role, quota in ROLE_QUOTAS.items():
        for c in ordered:
            if role_have[role] >= quota or n_nonland() >= nonland_slots:
                break
            if role in c.roles and c.score > 0 and not c.card.is_land and not allowed(c):
                take(c)

    # Phase 2: best remaining cards by value (synergy + popularity, owned bonus, price penalty).
    for strict in (True, False):
        for c in ordered:
            if c.score <= 0:
                continue
            if c.card.is_land:
                if n_nonbasic() >= nonbasic_cap:
                    continue
                # Owned lands not on EDHREC/Archidekt are only used when they fix 2+ of the commander's colors.
                if c.source == "collezione" and len(set(c.card.produced_mana) & identity) < 2:
                    continue
            else:
                if n_nonland() >= nonland_slots:
                    continue
                deficit = sum(max(0, q - role_have[r]) for r, q in ROLE_QUOTAS.items())
                fills = any(role_have[r] < q for r, q in ROLE_QUOTAS.items() if r in c.roles)
                if strict and nonland_slots - n_nonland() <= deficit and not fills:
                    continue
            why = allowed(c)
            if why == "budget":
                skipped_budget.append(c)
            if why:
                continue
            take(c)

    if n_nonland() < nonland_slots:
        fillers = sorted((c for c in ordered if c.owned and not c.card.is_land), key=lambda c: (len(c.roles), -c.card.cmc), reverse=True)
        for c in fillers:
            if n_nonland() >= nonland_slots:
                break
            if not allowed(c):
                take(c)
                c.reasons.append("riempitivo dalla collezione")
    missing = nonland_slots - n_nonland()
    if missing > 0:
        notes.append(f"Non ci sono abbastanza carte affordable: aggiunte {missing} terre base in più. Aumenta il budget o la collezione.")

    commander_cand = Candidate(commander, commander_owned, commander_price, False, 0, 0, R.roles(commander), "commander")
    if rules["check_combos"]:
        from .rules import combo_check

        for _ in range(6):
            _, hard, _ = combo_check(commander.name, sorted(chosen_names), bracket)
            if not hard:
                break
            for v in hard:
                pieces = [c for c in chosen if c.card.name in v["cards"]]
                if not pieces:
                    continue
                victim = min(pieces, key=lambda c: c.eff)
                chosen.remove(victim)
                chosen_names.discard(victim.card.name)
                combo_banned.add(victim.card.name)
                if not victim.owned:
                    budget_left += victim.price or 0
                gc_count -= victim.card.game_changer
                extra_turns -= "extra_turn" in victim.roles
                for r in ROLE_QUOTAS:
                    role_have[r] -= r in victim.roles
                notes.append(
                    f"Rimossa {victim.card.name}: con {' + '.join(n for n in v['cards'] if n != victim.card.name)} "
                    f"forma una combo non ammessa in bracket {bracket} (regola Spellbook: {v['rule']})."
                )
                for c in ordered:
                    if c.card.is_land == victim.card.is_land and not allowed(c):
                        take(c)
                        break

    basics_n = 99 - len(chosen)
    basics = _basics([c for c in chosen if not c.card.is_land] + [commander_cand], commander.color_identity, basics_n)
    basic_cards = scryfall.get_cards(list(basics))
    deck: list[tuple[int, Card]] = [(1, c.card) for c in chosen] + [
        (q, scryfall.lookup(basic_cards, n)) for n, q in basics.items()
    ]

    report = validate(commander, deck, bracket, float(budget_eur), collection)

    sections: dict[str, list[dict]] = {}
    for c in sorted(chosen, key=lambda c: (c.card.main_type, c.card.cmc, c.card.name)):
        sections.setdefault(c.card.main_type, []).append(c.summary())
    sections.setdefault("Land", []).extend({"name": n, "qty": q, "type": "Land", "owned": True, "basic": True} for n, q in basics.items())

    curve: dict[str, int] = {}
    for c in chosen:
        if not c.card.is_land:
            k = str(min(int(c.card.cmc), 7)) + ("+" if c.card.cmc >= 7 else "")
            curve[k] = curve.get(k, 0) + 1

    left_out = list({
        c.card.name: {"name": c.card.name, "eur": c.price, "inclusion_pct": round((c.inclusion or 0) * 100, 1),
                      "archidekt_pct": round((c.archidekt_share or 0) * 100, 1), "source": c.source}
        for c in sorted(skipped_budget, key=lambda c: c.score, reverse=True)
        if c.card.name not in chosen_names and c.source in ("edhrec", "archidekt")
    }.values())[:15]

    result = {
        "commander": {"name": commander.name, "color_identity": "".join(commander.color_identity) or "C",
                      "owned": commander_owned, "eur": commander_price, "game_changer": commander.game_changer},
        "bracket": bracket,
        "bracket_rules": rules["summary"],
        "budget_eur": budget_eur,
        "cost_to_buy_eur": report.cost_to_buy_eur,
        "budget_left_eur": round(budget_eur - report.cost_to_buy_eur, 2),
        "owned_cards_used": sum(1 for c in chosen if c.owned) + (1 if commander_owned else 0),
        "to_buy": report.to_buy,
        "edhrec": {k: page[k] for k in ("url", "source_page", "num_decks", "avg_lands", "themes")},
        "archidekt": arch_info,
        "land_count": report.land_count,
        "role_counts": report.role_counts,
        "mana_curve": dict(sorted(curve.items())),
        "game_changers": report.game_changers,
        "combos": report.combos,
        "deck": sections,
        "top_cards_left_out_for_budget": left_out,
        "validation": {"legal": report.legal, "errors": report.errors, "warnings": report.warnings, "card_count": report.card_count, "spellbook_bracket": report.spellbook_bracket},
        "notes": notes,
    }
    result["files"] = write_outputs(result, deck, commander, output_dir, collection, report.as_dict())
    return result


def write_outputs(result: dict, deck: list[tuple[int, Card]], commander: Card, output_dir: str | Path | None,
                  collection: Collection, report: dict) -> dict:
    out = Path(output_dir) if output_dir else PROJECT_ROOT / "output"
    stem = f"{edhrec.slugify(commander.name)}-b{result['bracket']}-{int(result['budget_eur'])}eur"
    commander_row, rows = X.annotate_deck(commander, deck, collection)
    summary = X.summary_rows(commander.name, result["bracket"], result["budget_eur"], report, commander_row, rows)
    files = X.write_deck_files(out, stem, commander_row, rows, summary)
    json_path = out / f"{stem}.json"
    import json

    json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    from .report import render_markdown

    md_path = out / f"{stem}.md"
    md_path.write_text(render_markdown(result), encoding="utf-8")
    return files | {"report_json": str(json_path), "report_md": str(md_path)}
