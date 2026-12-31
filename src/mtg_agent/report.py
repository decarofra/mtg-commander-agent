"""Human-readable Markdown report for a built deck."""

from __future__ import annotations

TYPE_ORDER = ["Creature", "Instant", "Sorcery", "Artifact", "Enchantment", "Planeswalker", "Battle", "Other", "Land"]
TYPE_IT = {"Creature": "Creature", "Instant": "Istantanei", "Sorcery": "Stregonerie", "Artifact": "Artefatti",
           "Enchantment": "Incantesimi", "Planeswalker": "Planeswalker", "Battle": "Battaglie", "Other": "Altro", "Land": "Terre"}


def _fmt_card(c: dict) -> str:
    if c.get("basic"):
        return f"- {c['qty']} {c['name']}"
    bits = []
    bits.append("in collezione" if c.get("owned") else (f"{c['eur']:.2f}€" if c.get("eur") is not None else "prezzo n.d."))
    if c.get("inclusion_pct") is not None:
        bits.append(f"incl. {c['inclusion_pct']}%")
    if c.get("synergy_pct"):
        bits.append(f"syn. {c['synergy_pct']:+}%")
    if c.get("roles"):
        bits.append("/".join(c["roles"]))
    if c.get("game_changer"):
        bits.append("**Game Changer**")
    return f"- 1 {c['name']} — " + ", ".join(bits)


def render_markdown(r: dict) -> str:
    cmd = r["commander"]
    v = r["validation"]
    lines = [
        f"# {cmd['name']} — Bracket {r['bracket']}, budget {r['budget_eur']:.0f}€",
        "",
        f"- **Identità di colore:** {cmd['color_identity']}",
        f"- **Spesa stimata (Cardmarket, stampa più economica):** {r['cost_to_buy_eur']:.2f}€ su {r['budget_eur']:.2f}€ "
        f"(restano {r['budget_left_eur']:.2f}€)",
        f"- **Carte dalla tua collezione:** {r['owned_cards_used']}",
        f"- **Validazione:** {'✅ legale' if v['legal'] else '❌ non valida'} ({v['card_count']} carte)",
        f"- **Fonte EDHREC:** [{r['edhrec']['source_page']}]({r['edhrec']['url']}) su {r['edhrec']['num_decks']} mazzi",
        f"- **Regole bracket:** {r['bracket_rules']}",
        f"- **Bracket stimato da Commander Spellbook:** {v.get('spellbook_bracket') or 'n/d'} "
        "(si basa solo su combo e liste ufficiali: l'intento di gioco resta una valutazione tua)",
        "",
    ]
    for title, items in (("Errori", v["errors"]), ("Avvisi", v["warnings"]), ("Note del builder", r["notes"])):
        if items:
            lines += [f"### {title}", *[f"- {x}" for x in items], ""]

    lines += ["## Struttura", "",
              "| Terre | Ramp | Draw | Removal | Wipe | Tutor |", "|---|---|---|---|---|---|",
              "| {} | {} | {} | {} | {} | {} |".format(r["land_count"], *(r["role_counts"].get(k, 0) for k in ("ramp", "draw", "removal", "wipe", "tutor"))),
              "", "**Curva di mana (non-terre):** " + ", ".join(f"{k}: {n}" for k, n in r["mana_curve"].items()), ""]
    if r["game_changers"]:
        lines += ["**Game Changers:** " + ", ".join(r["game_changers"]), ""]
    combos = [c for c in r["combos"] if "error" not in c]
    if combos:
        lines += ["**Combo presenti (Commander Spellbook):**", *[f"- {' + '.join(c['cards'])} → {', '.join(c['produces'][:3])} [link]({c['url']})" for c in combos], ""]

    lines += ["## Decklist", "", f"**Comandante:** {cmd['name']}" + (" (in collezione)" if cmd["owned"] else f" ({cmd['eur']}€)"), ""]
    for t in TYPE_ORDER:
        cards = r["deck"].get(t)
        if cards:
            n = sum(c.get("qty", 1) for c in cards)
            lines += [f"### {TYPE_IT[t]} ({n})", *[_fmt_card(c) for c in cards], ""]

    if r["to_buy"]:
        lines += ["## Da comprare", "", "| Carta | € |", "|---|---|",
                  *[f"| {x['name']} | {x['eur']:.2f}{' (stima da USD)' if x['estimated'] else ''} |" for x in r["to_buy"] if x["eur"] is not None], ""]
    if r["top_cards_left_out_for_budget"]:
        lines += ["## Upgrade consigliati (esclusi per budget)", "",
                  *[f"- {x['name']} — {x['eur']:.2f}€, incl. {x['inclusion_pct']}%" for x in r["top_cards_left_out_for_budget"]], ""]
    return "\n".join(lines)
