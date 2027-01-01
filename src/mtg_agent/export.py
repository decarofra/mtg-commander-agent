"""Annotated decklist rows (owned / price) and the files written to output/: .txt, to-buy .txt and .xlsx."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from urllib.parse import quote_plus

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import roles as R
from . import scryfall
from .collection import Collection

TYPE_ORDER = ["Creature", "Instant", "Sorcery", "Artifact", "Enchantment", "Planeswalker", "Battle", "Other", "Land"]
TYPE_IT = {"Creature": "Creature", "Instant": "Istantanei", "Sorcery": "Stregonerie", "Artifact": "Artefatti",
           "Enchantment": "Incantesimi", "Planeswalker": "Planeswalker", "Battle": "Battaglie", "Other": "Altro", "Land": "Terre"}
STATUS_IT = {"collection": "In collezione", "deck": "Già nel mazzo", "buy": "Da comprare", "basic": "Terra base"}


def cardmarket_url(name: str) -> str:
    return "https://www.cardmarket.com/it/Magic/Products/Search?searchString=" + quote_plus(name.split(" // ")[0])


def annotate(qty: int, card: scryfall.Card, collection: Collection, base: set[str] = frozenset()) -> dict:
    """One decklist row. status: collection | deck (in the starting deck) | buy | basic."""
    row = {"qty": qty, "name": card.name, "type": card.main_type, "cmc": card.cmc, "basic": card.is_basic,
           "roles": sorted(R.roles(card) - {"land"}), "game_changer": card.game_changer}
    if card.is_basic:
        return row | {"status": "basic", "owned": True, "eur": None, "price_estimated": False}
    if card.name in base:
        return row | {"status": "deck", "owned": True, "owned_from": "deck", "eur": None, "price_estimated": False}
    if collection.owns(card.name):
        return row | {"status": "collection", "owned": True, "owned_from": "collection", "eur": None, "price_estimated": False}
    price, est = scryfall.price_eur(card)
    return row | {"status": "buy", "owned": False, "owned_from": None, "eur": price, "price_estimated": est}


def annotate_deck(commander: scryfall.Card, deck: list[tuple[int, scryfall.Card]], collection: Collection,
                  base: set[str] = frozenset()) -> tuple[dict, list[dict]]:
    rows = [annotate(q, c, collection, base) for q, c in deck]
    rows.sort(key=lambda r: (TYPE_ORDER.index(r["type"]) if r["type"] in TYPE_ORDER else 99, r["name"]))
    return annotate(1, commander, collection, base), rows


def annotated_text(commander: dict, rows: list[dict]) -> str:
    def fmt(r: dict) -> str:
        if r.get("basic"):
            return f"{r['qty']} {r['name']} — terra base"
        if r["owned"]:
            where = "già nel mazzo" if r.get("owned_from") == "deck" else "in collezione"
            return f"{r['qty']} {r['name']} — ✅ {where}"
        if r["eur"] is None:
            return f"{r['qty']} {r['name']} — 🛒 da comprare (prezzo n.d.)"
        return f"{r['qty']} {r['name']} — 🛒 da comprare {r['eur']:.2f}€" + (" (stima da USD)" if r["price_estimated"] else "")

    lines = ["Comandante:", fmt(commander)]
    for t in TYPE_ORDER:
        group = [r for r in rows if r["type"] == t]
        if group:
            lines += ["", f"{TYPE_IT[t]} ({sum(r['qty'] for r in group)}):", *map(fmt, group)]
    return "\n".join(lines)


_HEADER_FONT = Font(bold=True, color="FFFFFF")
_HEADER_FILL = PatternFill("solid", fgColor="4F3A78")
_BUY_FILL = PatternFill("solid", fgColor="FDE9D9")
_OWNED_FILL = PatternFill("solid", fgColor="E2EFDA")
_EUR = '#,##0.00 "€"'


def _sheet(ws, headers: list[str], widths: list[int]) -> None:
    ws.append(headers)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
        cell = ws.cell(row=1, column=i)
        cell.font, cell.fill = _HEADER_FONT, _HEADER_FILL
    ws.freeze_panes = "A2"


def write_xlsx(path: Path, commander: dict, rows: list[dict], summary: dict) -> None:
    wb = Workbook()

    ws = wb.active
    ws.title = "Riepilogo"
    _sheet(ws, ["Voce", "Valore"], [34, 60])
    for k, v in summary.items():
        ws.append([k, v])
        if isinstance(v, float):
            ws.cell(row=ws.max_row, column=2).number_format = _EUR

    ws = wb.create_sheet("Decklist")
    _sheet(ws, ["Sezione", "Qtà", "Carta", "Stato", "Prezzo €", "Ruoli", "Game Changer", "Cardmarket"],
           [14, 6, 38, 16, 11, 28, 13, 14])
    for section, r in [("Comandante", commander)] + [(TYPE_IT.get(r["type"], r["type"]), r) for r in rows]:
        ws.append([section, r["qty"], r["name"], STATUS_IT[r["status"]], r["eur"] if r["status"] == "buy" else None,
                   ", ".join(r["roles"]), "Sì" if r["game_changer"] else "",
                   "Cerca" if r["status"] == "buy" else None])
        n = ws.max_row
        ws.cell(row=n, column=5).number_format = _EUR
        if r["status"] == "buy":
            link = ws.cell(row=n, column=8)
            link.hyperlink, link.style = cardmarket_url(r["name"]), "Hyperlink"
        fill = _BUY_FILL if r["status"] == "buy" else _OWNED_FILL if r["status"] in ("collection", "deck") else None
        if fill:
            for col in range(1, 5):
                ws.cell(row=n, column=col).fill = fill
    ws.auto_filter.ref = f"A1:H{ws.max_row}"

    ws = wb.create_sheet("Da comprare")
    _sheet(ws, ["Carta", "Tipo", "Prezzo €", "Nota", "Cardmarket"], [38, 14, 11, 18, 14])
    to_buy = sorted((r for r in [commander, *rows] if r["status"] == "buy"), key=lambda r: -(r["eur"] or 0))
    for r in to_buy:
        note = "stima da USD" if r["price_estimated"] else ("prezzo n.d." if r["eur"] is None else "")
        ws.append([r["name"], TYPE_IT.get(r["type"], r["type"]), r["eur"], note, "Cerca"])
        n = ws.max_row
        ws.cell(row=n, column=3).number_format = _EUR
        link = ws.cell(row=n, column=5)
        link.hyperlink, link.style = cardmarket_url(r["name"]), "Hyperlink"
    ws.append(["Totale", f"{len(to_buy)} carte", f"=SUM(C2:C{ws.max_row})" if to_buy else 0])
    total = ws.max_row
    ws.cell(row=total, column=1).font = ws.cell(row=total, column=3).font = Font(bold=True)
    ws.cell(row=total, column=3).number_format = _EUR

    wb.save(path)


def write_deck_files(out_dir: Path, stem: str, commander: dict, rows: list[dict], summary: dict) -> dict:
    """Write <stem>.txt (full list, importable), <stem>-da-comprare.txt (Cardmarket wants list) and <stem>.xlsx."""
    out_dir.mkdir(parents=True, exist_ok=True)
    full = out_dir / f"{stem}.txt"
    lines = [f"1 {commander['name']} *CMDR*"] + [f"{r['qty']} {r['name']}" for r in sorted(rows, key=lambda r: r["name"])]
    full.write_text("\n".join(lines) + "\n", encoding="utf-8")

    buy = out_dir / f"{stem}-da-comprare.txt"
    to_buy = [r for r in [commander, *rows] if r["status"] == "buy"]
    buy.write_text("".join(f"1 {r['name']}\n" for r in sorted(to_buy, key=lambda r: r["name"])), encoding="utf-8")

    xlsx = out_dir / f"{stem}.xlsx"
    write_xlsx(xlsx, commander, rows, summary)
    return {"decklist_txt": str(full), "to_buy_txt": str(buy), "excel": str(xlsx)}


def summary_rows(commander: str, bracket: int, budget_eur: float | None, rep: dict, commander_row: dict,
                 rows: list[dict]) -> dict:
    """Key/value pairs for the 'Riepilogo' sheet."""
    all_rows = [commander_row, *rows]
    out = {
        "Comandante": commander,
        "Bracket": bracket,
        "Budget": float(budget_eur) if budget_eur is not None else "—",
        "Spesa per le carte da comprare": float(rep["cost_to_buy_eur"]),
    }
    if budget_eur is not None:
        out["Budget residuo"] = round(float(budget_eur) - rep["cost_to_buy_eur"], 2)
    out |= {
        "Carte da comprare": sum(1 for r in all_rows if r["status"] == "buy"),
        "Carte dalla collezione": sum(1 for r in all_rows if r["status"] == "collection"),
        "Carte già nel mazzo di partenza": sum(1 for r in all_rows if r["status"] == "deck"),
        "Numero di carte": rep["card_count"],
        "Mazzo valido": "Sì" if rep["legal"] else "No: " + "; ".join(rep["errors"]),
        "Bracket stimato da Commander Spellbook": rep.get("spellbook_bracket") or "n/d",
        "Game Changers": ", ".join(rep.get("game_changers") or []) or "nessuna",
        "Prezzi": f"Cardmarket, stampa più economica (via Scryfall), {date.today():%d/%m/%Y}",
    }
    if not out["Carte già nel mazzo di partenza"]:
        del out["Carte già nel mazzo di partenza"]
    return out
