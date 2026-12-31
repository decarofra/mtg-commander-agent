"""Local Scryfall card database built from the daily bulk file (as Scryfall requires for mass lookups).

Downloads `default_cards` (~56 MB gz, at most once per MTG_AGENT_BULK_MAX_AGE_HOURS, default 24) from
data.scryfall.io and stores one row per card name with Oracle data and the cheapest paper EUR/USD price.
"""

from __future__ import annotations

import gzip
import json
import os
import sqlite3
import sys
import threading
import time

import httpx

from .http import CACHE_DIR, USER_AGENT

BULK_INDEX = "https://api.scryfall.com/bulk-data/default-cards"
DB_PATH = CACHE_DIR / "cards.sqlite"
MAX_AGE = float(os.environ.get("MTG_AGENT_BULK_MAX_AGE_HOURS", "24")) * 3600
SKIP_LAYOUTS = {"token", "double_faced_token", "emblem", "art_series", "vanguard", "scheme", "planar"}
NO_PRICE_SET_TYPES = {"memorabilia", "token", "minigame"}
KEEP = ("name", "type_line", "oracle_text", "mana_cost", "cmc", "color_identity", "game_changer",
        "scryfall_uri", "produced_mana", "layout")

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None


def _price(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _slim(d: dict) -> dict:
    out = {k: d.get(k) for k in KEEP}
    out["legalities"] = {"commander": (d.get("legalities") or {}).get("commander")}
    if d.get("card_faces"):
        out["card_faces"] = [{k: f.get(k) for k in ("name", "oracle_text", "mana_cost", "type_line")} for f in d["card_faces"]]
    return out


def _build(gz_path, meta_updated: str) -> None:
    cards: dict[str, dict] = {}
    with gzip.open(gz_path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip().rstrip(",")
            if not line or line in "[]":
                continue
            d = json.loads(line)
            if d.get("layout") in SKIP_LAYOUTS or d.get("digital") or "paper" not in (d.get("games") or []):
                continue
            name = d["name"]
            entry = cards.get(name)
            if entry is None:
                entry = cards[name] = {"card": _slim(d), "eur": None, "eur_set": None, "usd": None, "has_en": d.get("lang") == "en"}
            elif not entry["has_en"] and d.get("lang") == "en":
                entry["card"], entry["has_en"] = _slim(d), True
            if d.get("set_type") in NO_PRICE_SET_TYPES or d.get("oversized"):
                continue
            prices = d.get("prices") or {}
            eur = _price(prices.get("eur"))
            if eur is not None and (entry["eur"] is None or eur < entry["eur"]):
                entry["eur"], entry["eur_set"] = eur, d.get("set")
            usd = _price(prices.get("usd"))
            if usd is not None and (entry["usd"] is None or usd < entry["usd"]):
                entry["usd"] = usd

    tmp = DB_PATH.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.execute("CREATE TABLE cards (name TEXT PRIMARY KEY, front TEXT, game_changer INT, data TEXT)")
    db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    rows = []
    for name, e in cards.items():
        c = e["card"]
        c["cheapest"] = {"eur": e["eur"], "eur_set": e["eur_set"], "usd": e["usd"]}
        rows.append((name.lower(), name.split(" // ")[0].lower(), int(bool(c.get("game_changer"))), json.dumps(c)))
    db.executemany("INSERT OR REPLACE INTO cards VALUES (?, ?, ?, ?)", rows)
    db.execute("CREATE INDEX idx_front ON cards(front)")
    db.executemany("INSERT INTO meta VALUES (?, ?)", [("updated_at", meta_updated), ("built_at", str(time.time()))])
    db.commit()
    db.close()
    os.replace(tmp, DB_PATH)


def _needs_refresh() -> bool:
    if not DB_PATH.exists():
        return True
    try:
        db = sqlite3.connect(DB_PATH)
        built = float(db.execute("SELECT value FROM meta WHERE key='built_at'").fetchone()[0])
        db.close()
    except Exception:
        return True
    return time.time() - built > MAX_AGE


def refresh(force: bool = False) -> None:
    if not force and not _needs_refresh():
        return
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    try:
        meta = httpx.get(BULK_INDEX, headers=headers, timeout=30).raise_for_status().json()
        gz_path = CACHE_DIR / "default-cards.jsonl.gz"
        print("Scarico il database carte di Scryfall (~56 MB)...", file=sys.stderr)
        with httpx.stream("GET", meta["jsonl_download_uri"], headers=headers, timeout=300, follow_redirects=True) as r:
            r.raise_for_status()
            with open(gz_path, "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
        print("Indicizzo le carte...", file=sys.stderr)
        _build(gz_path, meta.get("updated_at", ""))
        gz_path.unlink(missing_ok=True)
    except Exception as exc:
        if not DB_PATH.exists():
            raise
        print(f"Aggiornamento bulk fallito ({exc}); uso il database esistente.", file=sys.stderr)


def connection() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            refresh()
            _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        return _conn


def find(names: list[str]) -> dict[str, dict]:
    """Return {requested_name_lower: card_json} for names found by full or front-face name."""
    db = connection()
    out = {}
    for n in names:
        key = n.strip().lower()
        row = db.execute("SELECT data FROM cards WHERE name=?", (key,)).fetchone() or db.execute(
            "SELECT data FROM cards WHERE front=?", (key.split(" // ")[0],)
        ).fetchone()
        if row:
            out[key] = json.loads(row[0])
    return out


def game_changer_names() -> set[str]:
    return {json.loads(r[0])["name"] for r in connection().execute("SELECT data FROM cards WHERE game_changer=1")}
