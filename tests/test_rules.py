"""Offline tests for deck validation, decklist parsing, role tagging and Spellbook verdicts."""

from mtg_agent import roles as R
from mtg_agent.builder import Candidate, _basics
from mtg_agent.collection import Collection, OwnedCard
from mtg_agent.rules import parse_decklist, validate
from mtg_agent.scryfall import Card
from mtg_agent.spellbook import violations


def card(name, type_line="Creature — Elf", text="", ci=("G",), cost="{G}", cmc=1.0, eur=0.5, gc=False, legal=True):
    return Card(
        name=name, type_line=type_line, oracle_text=text, mana_cost=cost, cmc=cmc,
        color_identity=list(ci), legal_commander=legal, game_changer=gc,
        can_be_commander="Legendary Creature" in type_line, eur=eur, usd=None, eur_set=None, scryfall_uri="",
    )


COMMANDER = card("Test Commander", "Legendary Creature — Elf", ci=("B", "G"), cost="{B}{G}", eur=1.0)
FOREST = card("Forest", "Basic Land — Forest", ci=(), cost="", cmc=0, eur=0.1)
EMPTY = Collection({})


def deck_of(*cards):
    filler = 99 - len(cards)
    return [(filler, FOREST)] + [(1, c) for c in cards]


def test_legal_deck_passes():
    rep = validate(COMMANDER, deck_of(card("Elf A"), card("Elf B")), 3, 100, EMPTY, check_combos=False)
    assert rep.legal, rep.errors
    assert rep.card_count == 100


def test_construction_errors():
    deck = [(97, FOREST), (2, card("Elf A")), (1, card("Bolt", "Instant", ci=("R",))), (1, card("Banned", legal=False))]
    rep = validate(COMMANDER, deck, 4, None, EMPTY, check_combos=False)
    text = " ".join(rep.errors)
    assert "102 carte" in text and "singleton" in text and "Bolt ha identità R" in text and "Banned non è legale" in text


def test_bracket3_game_changer_limit_and_budget():
    gcs = [card(f"GC {i}", eur=30, gc=True) for i in range(4)]
    rep = validate(COMMANDER, deck_of(*gcs), 3, 100, EMPTY, check_combos=False)
    assert any("4 Game Changers" in e for e in rep.errors)
    assert any("Budget superato" in e for e in rep.errors)
    assert validate(COMMANDER, deck_of(*gcs), 4, None, EMPTY, check_combos=False).legal


def test_owned_cards_are_free():
    owned = Collection({"pricey": OwnedCard("Pricey", 1, {"G"})})
    rep = validate(COMMANDER, deck_of(card("Pricey", eur=500)), 3, 10, owned, check_combos=False)
    assert rep.legal and rep.cost_to_buy_eur == 1.0  # only the commander


def test_parse_decklist_formats():
    text = "\ufeffCommander:\n1 Meren *CMDR*\n// comment\n1x Sol Ring (C17) 223 *F*\nArcane Signet [Ramp]\n10 Swamp\n"
    assert parse_decklist(text) == [(1, "Meren"), (1, "Sol Ring"), (1, "Arcane Signet"), (10, "Swamp")]


def test_role_tagging():
    assert "ramp" in R.roles(card("Llanowar Elves", text="{T}: Add {G}."))
    assert "removal" in R.roles(card("Murder", "Instant", "Destroy target creature.", ci=("B",)))
    assert "wipe" in R.roles(card("Damnation", "Sorcery", "Destroy all creatures. They can't be regenerated.", ci=("B",)))
    assert "draw" in R.roles(card("Harmonize", "Sorcery", "Draw three cards."))


def test_basics_split_by_pips_with_one_each():
    heavy_black = [Candidate(card(f"B{i}", cost="{B}{B}", ci=("B",)), False, 0, False, 0, 0, set(), "edhrec") for i in range(5)]
    split = _basics(heavy_black, ["B", "G"], 30)
    assert sum(split.values()) == 30 and split["Forest"] >= 1 and split["Swamp"] > split["Forest"]


def test_spellbook_violations_split_and_dedupe():
    est = {"reasons": [
        {"rule": "two_card_combo", "not_allowed_in": [1, 2, 3], "judgement_call_in": [], "cards": [], "variants": ["a"]},
        {"rule": "win_from_one_permanent", "not_allowed_in": [], "judgement_call_in": [1, 2, 3], "cards": [], "variants": ["a", "b"]},
    ]}
    combos = [{"id": "a", "cards": ["X", "Y"]}, {"id": "b", "cards": ["Z", "W"]}]
    hard, soft = violations(est, combos, 3)
    assert [h["cards"] for h in hard] == [["X", "Y"]]
    assert [s["cards"] for s in soft] == [["Z", "W"]]
    assert violations(est, combos, 4) == ([], [])


def test_load_collection_other_formats(tmp_path):
    from mtg_agent.collection import load_collection
    moxfield = tmp_path / "moxfield.csv"
    moxfield.write_text('"Count","Tradelist Count","Name","Edition"\n"2","0","Sol Ring","cmm"\n"1","0","Sol Ring","c21"\n', encoding="utf-8")
    dragon = tmp_path / "dragon.csv"
    dragon.write_text("Quantity,Card Name,Set Code\n3,Llanowar Elves,m19\n", encoding="utf-8")
    assert load_collection(moxfield).get("sol ring").quantity == 3
    assert load_collection(dragon).owns("Llanowar Elves")

def test_annotated_decklist_and_collection_reload(tmp_path, monkeypatch):
    import os
    from mtg_agent import tools
    csv_path = tmp_path / "c.csv"
    csv_path.write_text("Name,Quantity\nSol Ring,1\n", encoding="utf-8")
    monkeypatch.setenv("MTG_COLLECTION_CSV", str(csv_path))
    assert tools.collection().owns("Sol Ring")
    csv_path.write_text("Name,Quantity\nArcane Signet,1\n", encoding="utf-8")
    os.utime(csv_path, (1, 1))
    assert not tools.collection().owns("Sol Ring")

    cmd = {"qty": 1, "name": "Meren of Clan Nel Toth", "type": "Creature", "basic": False, "owned": True}
    rows = [
        {"qty": 1, "name": "Arcane Signet", "type": "Artifact", "basic": False, "owned": True},
        {"qty": 1, "name": "Mind Stone", "type": "Artifact", "basic": False, "owned": False, "eur": 0.5, "price_estimated": False},
        {"qty": 30, "name": "Swamp", "type": "Land", "basic": True},
    ]
    from mtg_agent import export
    text = export.annotated_text(cmd, rows)
    assert "1 Arcane Signet — ✅ in collezione" in text
    assert "1 Mind Stone — 🛒 da comprare 0.50€" in text
    assert "Artefatti (2):" in text and "30 Swamp — terra base" in text


def test_excel_and_to_buy_export(tmp_path):
    import openpyxl
    from mtg_agent import export
    cmd = card("Leader", type_line="Legendary Creature — Elf", eur=2.0)
    deck = [(1, card("Owned")), (1, card("Base Card")), (1, card("Pricey", eur=4.5)),
            (5, card("Forest", type_line="Basic Land — Forest", ci=(), cost="", cmc=0))]
    coll = Collection({"owned": OwnedCard("Owned", 1, {"G"})})
    cmd_row, rows = export.annotate_deck(cmd, deck, coll, base={"Base Card"})
    assert {r["name"]: r["status"] for r in rows} == {"Owned": "collection", "Base Card": "deck", "Pricey": "buy", "Forest": "basic"}

    summary = {"Comandante": "Leader", "Spesa per le carte da comprare": 6.5}
    files = export.write_deck_files(tmp_path, "test", cmd_row, rows, summary)
    assert (tmp_path / "test-da-comprare.txt").read_text(encoding="utf-8") == "1 Leader\n1 Pricey\n"
    assert "1 Leader *CMDR*" in (tmp_path / "test.txt").read_text(encoding="utf-8")
    wb = openpyxl.load_workbook(files["excel"])
    assert wb.sheetnames == ["Riepilogo", "Decklist", "Da comprare"]
    buy = list(wb["Da comprare"].iter_rows(min_row=2, values_only=True))
    assert [r[0] for r in buy] == ["Pricey", "Leader", "Totale"] and buy[-1][2] == "=SUM(C2:C3)"
    statuses = {r[2]: r[3] for r in wb["Decklist"].iter_rows(min_row=2, values_only=True)}
    assert statuses["Base Card"] == "Già nel mazzo" and statuses["Pricey"] == "Da comprare"

def test_detect_commander_from_exports():
    from mtg_agent.rules import detect_commander
    assert detect_commander("1x Sol Ring (C21) 263\n1x Meren of Clan Nel Toth (C15) 49 *CMDR*\n") == "Meren of Clan Nel Toth"
    assert detect_commander("1x Atraxa, Praetors' Voice (C16) 28 [Commander{top}]\n1x Sol Ring (C21) 263 [Ramp]") == "Atraxa, Praetors' Voice"
    assert detect_commander("Commander (1)\n1 Kinnan, Bonder Prodigy\n\nDeck (99)\n1 Sol Ring") == "Kinnan, Bonder Prodigy"
    assert detect_commander("1 Sol Ring\n1 Arcane Signet") is None

def test_archidekt_deck_parsing_skips_side_boards_and_basics():
    from mtg_agent.archidekt import _deck_cards

    def e(name, *cats):
        return {"card": {"oracleCard": {"name": name}}, "categories": list(cats)}

    deck = {"categories": [{"name": "Cut", "includedInDeck": False}],
            "cards": [e("Meren of Clan Nel Toth", "Commander"), e("Sol Ring", "Ramp"), e("Forest", "Land"),
                      e("Grave Pact", "Maybeboard"), e("Demonic Tutor", "Sideboard"), e("Cultivate", "Cut")]}
    assert _deck_cards(deck) == ({"Meren of Clan Nel Toth"}, {"Sol Ring"})


def test_tagger_roles_override_heuristics(monkeypatch):
    from mtg_agent import tagger

    harmless = card("Tagged Thing", "Sorcery", text="Do something odd.", cost="{2}{B}", cmc=3)
    monkeypatch.setattr(tagger, "roles_for", lambda name: {"removal", "wipe"} if name == "Tagged Thing" else None)
    assert R.roles(harmless) == {"wipe"}
    monkeypatch.setattr(tagger, "roles_for", lambda name: None)
    assert "ramp" in R.roles(card("Cultivate", "Sorcery", text="Search your library for up to two basic land cards, put one onto the battlefield tapped", cost="{2}{G}", cmc=3))


def test_archidekt_links_and_deck_entries():
    import pytest

    from mtg_agent.archidekt import _deck_entries, parse_url

    assert parse_url("https://archidekt.com/decks/26575680/i_can_do_this_all_day") == ("deck", 26575680)
    assert parse_url("https://archidekt.com/collection/v2/871436?priceSource=ck") == ("collection", 871436)
    with pytest.raises(ValueError):
        parse_url("https://moxfield.com/decks/abc")

    def e(name, qty, *cats):
        return {"card": {"oracleCard": {"name": name}}, "quantity": qty, "categories": list(cats)}

    deck = {"cards": [e("Meren of Clan Nel Toth", 1, "Commander"), e("Swamp", 12, "Land"), e("Sol Ring", 1, "Ramp"),
                      e("Grave Pact", 1, "Maybeboard")]}
    assert _deck_entries(deck) == ([(1, "Meren of Clan Nel Toth")], [(1, "Sol Ring"), (12, "Swamp")])
