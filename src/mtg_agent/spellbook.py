"""Commander Spellbook: combos contained in a deck and the deck-level bracket estimate."""

from __future__ import annotations

from .http import DAY, client

BASE = "https://backend.commanderspellbook.com"


def _body(commander: str, cards: list[str]) -> dict:
    return {"commanders": [{"card": commander}], "main": [{"card": c} for c in sorted(set(cards))]}


def find_combos(commander: str, cards: list[str]) -> list[dict]:
    try:
        d = client().request_json("POST", f"{BASE}/find-my-combos", json_body=_body(commander, cards), ttl=DAY)
    except Exception as exc:  # combos are advisory; never fail a build because of them
        return [{"error": f"Commander Spellbook non raggiungibile: {exc}"}]
    out = []
    for combo in (d or {}).get("results", {}).get("included", []):
        uses = [u["card"]["name"] for u in combo.get("uses", [])]
        out.append({
            "id": combo.get("id"),
            "cards": uses,
            "num_cards": len(uses),
            "produces": [p["feature"]["name"] for p in combo.get("produces", [])],
            "url": f"https://commanderspellbook.com/combo/{combo.get('id')}/",
        })
    return out


def estimate_bracket(commander: str, cards: list[str]) -> dict | None:
    """Spellbook's bracket estimate: {'bracket', 'verdicts': {n: verdict}, 'reasons': [...]}; None if unavailable."""
    try:
        d = client().request_json("POST", f"{BASE}/estimate-bracket", json_body=_body(commander, cards), ttl=DAY)
    except Exception:
        return None
    if not d:
        return None
    return {
        "bracket": d.get("bracket"),
        "verdicts": {int(v["bracket"]): v["verdict"] for v in d.get("verdicts", [])},
        "reasons": [
            {
                "rule": r.get("rule"),
                "not_allowed_in": r.get("notAllowed") or [],
                "judgement_call_in": r.get("judgementCall") or [],
                "cards": r.get("cards") or [],
                "variants": r.get("variants") or [],
            }
            for r in d.get("reasons", [])
        ],
    }


def violations(estimate: dict | None, combos: list[dict], bracket: int) -> tuple[list[dict], list[dict]]:
    """Split Spellbook reasons into (hard violations, judgement calls) for the target bracket,
    resolving combo variant ids into card names."""
    if not estimate:
        return [], []
    by_id = {c.get("id"): c["cards"] for c in combos if "cards" in c}
    hard, soft = [], []
    for r in estimate["reasons"]:
        cards = [c if isinstance(c, str) else (c.get("name") or (c.get("card") or {}).get("name") or "") for c in r["cards"]]
        if r["variants"]:
            groups = [([v], by_id.get(v, [])) for v in r["variants"]]
        else:
            groups = [([], [c for c in cards if c])]
        target = hard if bracket in r["not_allowed_in"] else soft if bracket in r["judgement_call_in"] else None
        if target is None:
            continue
        for variants, g in groups:
            target.append({"rule": r["rule"], "cards": g, "variants": variants})
    hard_variants = {v for h in hard for v in h["variants"]}
    soft = [s for s in soft if not (set(s["variants"]) & hard_variants)]
    return hard, soft
