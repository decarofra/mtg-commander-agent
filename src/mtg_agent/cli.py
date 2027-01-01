"""Command line: build or validate a Commander deck."""

from __future__ import annotations

import argparse
import json
import sys

from .builder import build_deck
from .collection import load_collection
from .tools import import_from_archidekt, validate_decklist


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="mtg-agent")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="Costruisce una bozza di mazzo")
    b.add_argument("commander")
    b.add_argument("--budget", type=float, required=True, help="Budget in EUR per le carte da comprare")
    b.add_argument("--bracket", type=int, default=3, choices=[3, 4])
    b.add_argument("--collection", help="CSV della collezione (default: data/collection.csv)")
    b.add_argument("--json", action="store_true", help="Stampa il risultato completo in JSON")

    v = sub.add_parser("validate", help="Valida una decklist (file .txt, una carta per riga)")
    v.add_argument("commander")
    v.add_argument("decklist_file")
    v.add_argument("--budget", type=float)
    v.add_argument("--bracket", type=int, default=3, choices=[3, 4])

    i = sub.add_parser("import", help="Importa da un link Archidekt: una collezione (diventa data/collection.csv) "
                                      "o un mazzo (stampa la decklist)")
    i.add_argument("url")

    args = p.parse_args(argv)
    if args.cmd == "import":
        result = import_from_archidekt(args.url)
        if result["kind"] == "deck":
            print(result["decklist"])
            return 0
    elif args.cmd == "build":
        result = build_deck(args.commander, args.budget, args.bracket, load_collection(args.collection))
        if not args.json:
            from .report import render_markdown

            print(render_markdown(result))
            print(f"\nFile: {result['files']}")
            return 0
    else:
        with open(args.decklist_file, encoding="utf-8") as f:
            result = validate_decklist(args.commander, f.read(), args.bracket, args.budget)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
