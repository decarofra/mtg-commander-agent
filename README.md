# mtg-commander-agent

Prototipo personale di deckbuilder per Magic: The Gathering in formato Commander. Riceve il comandante, il budget
in EUR (prezzi Cardmarket) e il bracket (3 o 4), e costruisce un mazzo di 100 carte che parte dalla tua collezione
e rispetta le regole del formato.

L'architettura si riassume così: **l'LLM ragiona, il codice verifica**.

- Il codice Python (CLI e server MCP) fa la parte deterministica: dati EDHREC, prezzi e legalità da Scryfall,
  combo e stima del bracket da Commander Spellbook, costruzione greedy della bozza e validazione.
- L'agente (`.github/agents/mtg-deckbuilder.agent.md`) rivede la bozza, propone scambi, rivalida e spiega le scelte.

## Sicurezza e privacy

- Tutto gira in locale. Non c'è nessun repository remoto e non servono account, token o login.
- Le uniche chiamate di rete sono HTTP anonime e in sola lettura verso API pubbliche:
  - `api.scryfall.com` / `data.scryfall.io`: file bulk delle carte, scaricato al massimo una volta ogni 24 ore;
  - `json.edhrec.com`;
  - `backend.commanderspellbook.com`: riceve i nomi delle carte del mazzo, non dati personali.
- Le risposte vengono salvate in cache in `.cache/` (SQLite) e le richieste sono rallentate, nel rispetto dei limiti
  dei siti. L'API JSON di EDHREC non è ufficiale: va usata con moderazione.
- La collezione (`data/collection.csv`) resta sul tuo PC.

## Installazione

Richiede [uv](https://docs.astral.sh/uv/).

```powershell
cd C:\Users\FrancescoDeCaro\mtg-commander-agent
uv sync
```

La collezione si trova in `data/collection.csv`. Va bene l'export CSV di Archidekt, Moxfield, ManaBox, Deckbox o
Dragon Shield, oppure qualsiasi CSV con le colonne `Name` (o `Card Name`) e `Quantity` (o `Count`). Per usare la tua
collezione basta sostituire quel file, mantenendo lo stesso nome: viene riletto a ogni richiesta.
Puoi indicare un altro file con la variabile `MTG_COLLECTION_CSV` o con l'opzione `--collection`.

## Uso da riga di comando

```powershell
$env:PYTHONIOENCODING = 'utf-8'
uv run mtg-agent build "Meren of Clan Nel Toth" --budget 100 --bracket 3
uv run mtg-agent validate "Meren of Clan Nel Toth" output\meren-of-clan-nel-toth-b3-100eur.txt --budget 100 --bracket 3
```

`build` scrive in `output/` tre file:
- `.txt`: decklist importabile su Archidekt o Moxfield;
- `.json`: dati completi;
- `.md`: report con struttura, combo, carte da comprare e upgrade; nella decklist ogni carta è segnata
  "in collezione" oppure con il prezzo Cardmarket.

Nella chat l'agente mostra sempre la decklist annotata (✅ in collezione / 🛒 da comprare con il prezzo), presa da
`validate_decklist`, e sotto la stessa lista senza annotazioni, pronta da importare.

## Su un altro PC

1. Copia la cartella del progetto **senza** `.venv`, `.cache` e `.pytest_cache`: si rigenerano da sole.
2. Installa Python 3.12 o superiore, [uv](https://docs.astral.sh/uv/) (`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`, oppure `python -m pip install uv`) e VS Code.
3. Dalla cartella del progetto esegui `powershell -ExecutionPolicy Bypass -File .\setup.ps1`. Lo script installa le
   dipendenze e aggiorna `.mcp.json` con il percorso giusto. Al primo build viene scaricato il file bulk di Scryfall
   (~56 MB).
4. Apri la cartella in VS Code e accedi a GitHub Copilot con il tuo account personale.

## Uso in VS Code (chat di GitHub Copilot)

La configurazione è tutta dentro il progetto e non tocca le impostazioni globali:
- `.mcp.json` (radice del progetto) registra il server MCP `mtg-commander`, solo per questa cartella;
- `.github/agents/mtg-deckbuilder.agent.md` è l'agente personalizzato "MTG Deckbuilder".

1. `uv sync`, se non l'hai già fatto.
2. Apri la cartella in VS Code: `code C:\Users\FrancescoDeCaro\mtg-commander-agent`.
3. Apri *Chat: Open Customizations* > **MCP Servers** e controlla che `mtg-commander` sia attivo.
   Alla prima esecuzione VS Code chiede di confermare che ti fidi del server.
4. In Chat seleziona l'agente **MTG Deckbuilder** dal menu degli agenti e scrivi per esempio
   `Meren of Clan Nel Toth, 100€, bracket 3`.

Nota: se la tua organizzazione ha disabilitato i server MCP tramite policy di Copilot, il server non si avvia. In quel
caso resta disponibile la riga di comando.

## Server MCP

```powershell
uv run mtg-agent-mcp     # stdio
```

Tool esposti: `build_commander_deck`, `validate_decklist`, `edhrec_recommendations`, `card_details`,
`search_my_collection`, `find_combos`.

Il prompt dell'agente si può riusare come system prompt in qualsiasi altro client MCP o framework, per esempio
Copilot CLI, Agent Framework o gli SDK OpenAI/Anthropic.

## Come costruisce il mazzo

1. Raccoglie i candidati:
   - le carte EDHREC del comandante, dalla pagina del bracket se ha abbastanza mazzi, unita a quella generale;
   - le carte possedute dentro l'identità di colore.
2. Calcola un punteggio per ogni carta:
   - per le carte EDHREC: inclusione + 0,5 × synergy;
   - le carte possedute ricevono un bonus;
   - quelle da comprare una penalità proporzionale a prezzo/budget.
3. Riempie prima le quote di ruolo (ramp, draw, removal, wipe), poi il resto in ordine di valore. Lungo tutta la
   selezione:
   - accantona parte del budget per gli slot ancora aperti;
   - imposta tetti morbidi per ruolo e un tetto alle terre non base;
   - applica i limiti del bracket.
4. Bracket 3: chiede a Commander Spellbook (`estimate-bracket`) quali combo non sono ammesse e sostituisce il pezzo
   meno importante.
5. Completa con le terre base, distribuite in proporzione ai simboli di mana.
6. Valida tutto: 100 carte, singleton, identità, banlist, Game Changers, mass land denial, turni extra, combo e
   budget.

## Limiti noti

- I ruoli (ramp, draw, removal…) sono stimati con regex sul testo Oracle: le carte modali o particolari possono
  essere classificate male.
- I prezzi sono quelli della stampa più economica su Scryfall/Cardmarket (trend) e possono differire dal prezzo
  reale d'acquisto.
- Una carta in collezione viene considerata disponibile anche se è già in un altro mazzo.
- Non supporta ancora comandanti partner o background.
- Il bracket dipende anche dall'intento di gioco: la stima di Spellbook considera solo combo e liste ufficiali.

## Test

```powershell
uv run pytest -q
```
