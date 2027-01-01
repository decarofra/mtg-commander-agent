# 🧙 MTG Commander Agent

**Il tuo deckbuilder Commander personale: dai un comandante e un budget, ricevi un mazzo da 100 carte legale,
nel bracket giusto, costruito partendo dalle carte che possiedi già, con la spiegazione di ogni scelta.**

> *"Meren of Clan Nel Toth, 100€, bracket 3"* → 100 carte legali, 99,57 € di acquisti, 15 carte prese dalla tua
> collezione, un Excel con la lista della spesa per Cardmarket e il piano di gioco spiegato carta per carta.

Gira in locale dentro VS Code come agente di GitHub Copilot (o da riga di comando), senza account né chiavi API.

---

## Perché esiste

Chi gioca a Commander conosce bene questo rituale: apri EDHREC, scorri centinaia di carte, controlli quali hai nei
raccoglitori, cerchi i prezzi su Cardmarket una carta alla volta, conti le terre, ti accorgi di aver messo una
carta fuori identità di colore e alla fine scopri che al tavolo il mazzo è "troppo forte per un bracket 3".

Questo agente fa il lavoro noioso al posto tuo e lascia a te le decisioni divertenti.

| Il problema classico | Cosa fa l'agente |
|---|---|
| "Ho 3000 carte ma non so cosa posso riutilizzare" | Incolla in chat il link della tua collezione Archidekt, oppure usa l'export CSV (Archidekt, Moxfield, ManaBox, Deckbox, Dragon Shield…): l'agente dà priorità alle carte che hai, che costano 0 €. |
| "Ho 100 € e non uno di più" | Prezzi Cardmarket reali (stampa più economica) e un budget che non viene **mai** sforato. Il controllo lo fa il codice, non l'IA. |
| "Il mio mazzo è bracket 3 o 4?" | Applica i limiti dei bracket ufficiali (Game Changers, mass land denial, turni extra, combo a 2 carte) e chiede a Commander Spellbook le combo presenti. |
| "Ho messo 98 carte / un doppione / una carta bannata" | Validatore deterministico: 100 carte, singleton, identità di colore, banlist. Nessuna lista esce senza averlo passato. |
| "Ho comprato un precon, come lo miglioro?" | Incolla il link del mazzo su Archidekt (o l'export): l'agente lo analizza e propone scambi *Esce → Entra* con motivazione e costo, usando prima le carte della tua collezione. |
| "Cosa devo comprare, esattamente?" | Excel con tutta la decklist (posseduta ✅ / da comprare 🛒 + prezzo + link Cardmarket) e un `.txt` pronto per la Wants list. |
| "EDHREC dice una cosa, ma cosa gioca la gente adesso?" | Incrocia EDHREC con i mazzi reali aggiornati di recente su Archidekt e segnala le tendenze che EDHREC non mostra ancora. |
| "Perché questa carta e non un'altra?" | Ogni scelta chiave è spiegata con i dati: inclusione, synergy, frequenza su Archidekt, ruolo nel mazzo. |

## Perché non basta chiedere a ChatGPT?

Un chatbot generico a cui incolli la collezione è bravo a *parlare* di Magic, ma:

- **inventa i prezzi** (o usa quelli di due anni fa, in dollari);
- **sbaglia i conti**: 97 o 103 carte, doppioni, carte fuori colore o bannate sono errori frequenti;
- **non conosce i Game Changers** aggiornati né le combo che spostano il bracket;
- **si basa sulla memoria**, non sui dati attuali di EDHREC e dei mazzi reali;
- con collezioni grandi **perde pezzi** del CSV.

Qui il principio è **"l'LLM ragiona, il codice verifica"**: i numeri (prezzi, legalità, conteggi, bracket, combo)
vengono da API e codice deterministico, mentre il modello fa quello che gli riesce meglio, cioè valutare il piano di
gioco, scegliere tra alternative e spiegarle come farebbe un amico esperto.

## Cosa ottieni

Nella chat:
1. **Riepilogo**: spesa / budget, carte dalla collezione, bracket stimato.
2. **Piano di gioco**: come vince il mazzo e cosa fa nelle varie fasi della partita.
3. **Struttura**: terre, ramp, draw, removal, wipe e curva di mana.
4. **Scelte chiave** motivate, con i dati di EDHREC e Archidekt a confronto.
5. **Bracket**: Game Changers e combo presenti, e perché il mazzo rispetta il livello scelto.
6. **Upgrade futuri** in ordine di priorità.
7. **Decklist annotata** e decklist da importare su Archidekt o Moxfield.

Esempio di decklist annotata:

```text
Comandante:
1 Meren of Clan Nel Toth — 🛒 da comprare 3.04€

Creature (44):
1 Llanowar Elves — ✅ in collezione
1 Haywire Mite — 🛒 da comprare 0.94€
1 Viscera Seer — 🛒 da comprare 0.70€
...
```

Nella cartella `output/`:
- `meren-of-clan-nel-toth-b3-100eur.xlsx`, con tre fogli: **Riepilogo**, **Decklist** (stato, prezzo, ruoli, link
  Cardmarket) e **Da comprare** (dalla carta più cara, con il totale);
- `...txt`, la lista completa da importare;
- `...-da-comprare.txt`, solo gli acquisti, da incollare nella Wants list di Cardmarket.

## Come funziona

```text
 Tu (chat VS Code)          Agente "MTG Deckbuilder" (GitHub Copilot)
  comandante, budget  ───▶  ragiona, rivede, spiega
  bracket, CSV                     │  chiama strumenti MCP
                                   ▼
                    Server MCP Python (locale, deterministico)
   builder · validatore · export Excel · analisi precon · collezione
        │           │            │             │              │
     EDHREC     Archidekt     Scryfall   Scryfall Tagger   Commander
   (inclusione (mazzi reali  (prezzi EUR, (ruoli delle    Spellbook
    e synergy)  recenti)      legalità)    carte)         (combo, bracket)
```

## Avvio rapido

```powershell
git clone https://github.com/<tuo-utente>/mtg-commander-agent.git
cd mtg-commander-agent
powershell -ExecutionPolicy Bypass -File .\setup.ps1     # installa le dipendenze (serve uv) e configura .mcp.json
```

1. Metti l'export CSV della tua collezione in `data/collection.csv`, oppure incolla in chat il link della tua
   collezione Archidekt pubblica.
2. Apri la cartella in VS Code, apri la chat di GitHub Copilot e scegli l'agente **MTG Deckbuilder**.
3. Scrivi `Meren of Clan Nel Toth, 100€, bracket 3`, oppure allega un precon e scrivi `Miglioralo con 40€, bracket 3`.

Preferisci il terminale? `uv run mtg-agent build "Meren of Clan Nel Toth" --budget 100 --bracket 3`

## Roadmap

- [x] Importare decklist e collezione da un link Archidekt
- [ ] Import da link Moxfield
- [ ] Comandanti partner e background
- [ ] Tenere conto delle carte già usate in altri mazzi
- [ ] Web app pubblica

---

# Documentazione tecnica

## Fonti

| Fonte | Cosa fornisce | Cache |
|---|---|---|
| EDHREC | inclusione e synergy/lift delle carte per comandante e bracket (migliaia di mazzi aggregati) | 24 ore |
| Archidekt | ~15 mazzi reali aggiornati di recente per comandante e bracket: seconda opinione e tendenze nuove | 3 giorni |
| Scryfall | testi Oracle, legalità, Game Changers, prezzi Cardmarket EUR | 24 ore |
| Scryfall Tagger | ruoli delle carte (ramp, draw, removal, wipe, tutor) dai tag curati dalla community | 30 giorni |
| Commander Spellbook | combo e stima del bracket | 24 ore |

Il primo utilizzo è più lento: i tag di Scryfall Tagger richiedono circa 1-2 minuti (una volta ogni 30 giorni) e i
mazzi Archidekt circa 20 secondi per ogni nuovo comandante. Poi tutto arriva dalla cache. Se una fonte non risponde,
il builder continua senza di essa: per i ruoli usa le euristiche sul testo Oracle, e senza Archidekt usa solo EDHREC.
Per disattivare il Tagger imposta `MTG_AGENT_NO_TAGGER=1`.

## Sicurezza e privacy

- Tutto gira in locale. Non servono account, token o login: niente chiavi API da configurare.
- Le uniche chiamate di rete sono HTTP anonime e in sola lettura verso API pubbliche:
  - `api.scryfall.com` / `data.scryfall.io`: file bulk delle carte, scaricato al massimo una volta ogni 24 ore;
  - `json.edhrec.com`;
  - `archidekt.com/api`: ricerca e lettura di mazzi pubblici e, se incolli il link, della tua collezione pubblica;
  - `backend.commanderspellbook.com`: riceve i nomi delle carte del mazzo, non dati personali.
- Le risposte vengono salvate in cache in `.cache/` (SQLite) e le richieste sono rallentate, nel rispetto dei limiti
  dei siti. L'API JSON di EDHREC non è ufficiale: va usata con moderazione.
- La collezione (`data/collection.csv`) resta sul tuo PC ed è esclusa da git (`.gitignore`).

## Installazione

Richiede [uv](https://docs.astral.sh/uv/).

```powershell
cd <cartella-del-progetto>
uv sync
```

La collezione si trova in `data/collection.csv`. Va bene l'export CSV di Archidekt, Moxfield, ManaBox, Deckbox o
Dragon Shield, oppure qualsiasi CSV con le colonne `Name` (o `Card Name`) e `Quantity` (o `Count`). Per usare la tua
collezione basta sostituire quel file, mantenendo lo stesso nome: viene riletto a ogni richiesta.
Puoi indicare un altro file con la variabile `MTG_COLLECTION_CSV` o con l'opzione `--collection`.

In alternativa puoi importare una **collezione Archidekt pubblica** dal suo link, in chat (basta incollarlo) o da
terminale:

```powershell
uv run mtg-agent import "https://archidekt.com/collection/v2/<id>"
```

Il comando scarica la collezione, circa 1 secondo ogni 25 carte, e la salva in `data/collection.csv`. Il file
precedente resta come `data/collection.bak.csv`. Lo stesso comando, con il link di un mazzo pubblico
(`https://archidekt.com/decks/<id>`), stampa la decklist pronta per `validate` o per la chat.

## Uso da riga di comando

```powershell
$env:PYTHONIOENCODING = 'utf-8'
uv run mtg-agent build "Meren of Clan Nel Toth" --budget 100 --bracket 3
uv run mtg-agent validate "Meren of Clan Nel Toth" output\meren-of-clan-nel-toth-b3-100eur.txt --budget 100 --bracket 3
```

`build` scrive in `output/` questi file:
- `.xlsx`: Excel con tre fogli. **Riepilogo** (spesa, budget, validità, bracket), **Decklist** (ogni carta con
  stato *In collezione / Già nel mazzo / Da comprare / Terra base*, prezzo Cardmarket, ruoli, Game Changer e link
  di ricerca su Cardmarket) e **Da comprare** (solo le carte da acquistare, dalla più cara, con il totale);
- `.txt`: decklist completa importabile su Archidekt o Moxfield;
- `-da-comprare.txt`: solo le carte da comprare (`1 Nome`), importabile nella Wants list di Cardmarket;
- `.json`: dati completi;
- `.md`: report con struttura, combo, carte da comprare e upgrade.

Questi sono i file della **bozza**. In chat l'agente, dopo aver fatto i suoi scambi, salva la **lista finale** con
lo strumento `save_deck_files`, che crea lo stesso Excel e gli stessi due `.txt` (es. `output/meren-...-b3-100eur.xlsx`
oppure `output/<comandante>-upgrade.xlsx` per gli upgrade, dove il foglio "Da comprare" contiene solo gli acquisti).

Nella chat l'agente mostra sempre la decklist annotata (✅ in collezione / 🛒 da comprare con il prezzo), presa da
`validate_decklist`, e sotto la stessa lista senza annotazioni, pronta da importare, più i percorsi dei file salvati.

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
2. Apri la cartella in VS Code: `code <cartella-del-progetto>`.
3. Apri *Chat: Open Customizations* > **MCP Servers** e controlla che `mtg-commander` sia attivo.
   Alla prima esecuzione VS Code chiede di confermare che ti fidi del server.
4. In Chat seleziona l'agente **MTG Deckbuilder** dal menu degli agenti e scrivi per esempio
   `Meren of Clan Nel Toth, 100€, bracket 3`.
5. Per migliorare un mazzo esistente, ad esempio un precon, incolla il link Archidekt del mazzo, oppure allega o incolla l'export della decklist (Archidekt,
   Moxfield o testo `1 Nome Carta`) e scrivi per esempio `Migliora questo precon, budget 40€, bracket 3`. L'agente
   propone una tabella di scambi "Esce → Entra" con motivazione e costo, usando prima le carte della tua
   collezione. Le carte già nel mazzo non contano nel budget.

Nota: se la tua organizzazione ha disabilitato i server MCP tramite policy di Copilot, il server non si avvia. In quel
caso resta disponibile la riga di comando.

## Server MCP

```powershell
uv run mtg-agent-mcp     # stdio
```

Tool esposti: `build_commander_deck`, `validate_decklist`, `save_deck_files`, `analyze_deck`, `edhrec_recommendations`,
`archidekt_decks`, `import_from_archidekt`, `card_details`, `search_my_collection`, `find_combos`.

Il prompt dell'agente si può riusare come system prompt in qualsiasi altro client MCP o framework, per esempio
Copilot CLI, Agent Framework o gli SDK OpenAI/Anthropic.

## Come costruisce il mazzo

1. Raccoglie i candidati:
   - le carte EDHREC del comandante, dalla pagina del bracket se ha abbastanza mazzi, unita a quella generale;
   - le carte presenti in almeno il 25% dei mazzi Archidekt recenti ma assenti da EDHREC;
   - le carte possedute dentro l'identità di colore.
2. Calcola un punteggio per ogni carta:
   - per le carte EDHREC: inclusione + 0,5 × synergy + 0,3 × quota nei mazzi Archidekt;
   - per le carte solo Archidekt: la quota nei mazzi Archidekt;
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

- I ruoli (ramp, draw, removal…) vengono dai tag di Scryfall Tagger. Per le carte non taggate, e per turni extra e
  mass land denial, si usano regex sul testo Oracle, che possono sbagliare sulle carte modali o particolari.
- Il campione Archidekt è piccolo (~15 mazzi): va letto come un indizio di tendenza, non come una statistica.
- I prezzi sono quelli della stampa più economica su Scryfall/Cardmarket (trend) e possono differire dal prezzo
  reale d'acquisto.
- Una carta in collezione viene considerata disponibile anche se è già in un altro mazzo.
- Non supporta ancora comandanti partner o background.
- Il bracket dipende anche dall'intento di gioco: la stima di Spellbook considera solo combo e liste ufficiali.

## Test

```powershell
uv run pytest -q
```
