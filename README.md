# brf-mcp

MCP-server som ger AI-assistenter tillgång till **ordagrann, källhänvisad lagtext och
myndighetsföreskrifter** för bostadsrättsföreningar.

> Informationen är inte juridisk rådgivning. Föreningens egna stadgar kan innehålla
> ytterligare regler.

## Källor

Lagar och förordningar hämtas från Riksdagens öppna data (`data.riksdagen.se`).
Boverkets föreskrifter hämtas från Boverkets rättsinformationsflöde
(`rinfo.boverket.se/index.atom`).

| Källa | Alias | Relevant för brf |
|---|---|---|
| Bostadsrättslag (1991:614) | `brl` | Medlemskap, andrahand, underhåll, förverkande |
| Lag (2018:672) om ekonomiska föreningar | `lef` | Stämma, styrelse, revision |
| Plan- och bygglag (2010:900) | `pbl` | Bygglov, underhållskrav, tillsyn |
| Plan- och byggförordning (2011:338) | `pbf`, `ovk` | OVK (5 kap.), hissar och andra motordrivna anordningar |
| Lag (2006:985) om energideklaration för byggnader | `energideklarationslagen` | Skyldighet att energideklarera |
| Förordning (2006:1592) om energideklaration för byggnader | `energideklarationsförordningen` | Detaljregler, register |
| Boverkets föreskrifter och allmänna råd (BFS 2011:16) om funktionskontroll av ventilationssystem | `ovk`, `BFS 2011:16` | OVK-intervall (3 §), undantag, certifiering |

### Boverkets föreskrifter (BFS)

Boverket publicerar inte konsoliderade texter som text, bara PDF:er av varje
ändringsförfattning. Hämtningen därför:

1. läser Boverkets Atom-flöde och RDF-metadata för alla dokument som hör till föreskriften,
2. väljer det senaste **omtrycket** (hela texten i gällande lydelse) som har trätt i kraft,
3. kontrollerar PDF:ens md5-summa mot flödet och tolkar den ([`parse_bfs.py`](src/brf_mcp/parse_bfs.py)),
4. varnar, i hämtningen och i varje svar, om ändringar har kommit efter omtrycket.
   De är då inte inarbetade i texten.

Text under "Allmänt råd:" är rekommendationer, inte bindande krav.

Författningstext är inte upphovsrättsskyddad (1 kap. 9 § upphovsrättslagen). Varje
paragraf lagras med källa, senaste ändrings-SFS och hämtdatum. Paragrafer som har en
kommande lydelse (t.ex. "Träder i kraft I:2027-01-01") lagras i båda versionerna och
märks som *gällande*, *kommande* eller *upphävd*. Det gäller även rubriker och hela
kapitel ("/Rubriken upphör att gälla …/", "/Kapitlet träder i kraft …/").

## Verktyg

| Verktyg | Beskrivning |
|---|---|
| `sok_regler(fraga, lag?, max_traffar?)` | Fulltextsökning (SQLite FTS5, prefixmatchning) |
| `hamta_paragraf(lag, paragraf, kapitel?)` | Hela paragrafen, alla lydelser |
| `innehallsforteckning(lag, kapitel?)` | Kapitel, eller paragrafer och rubriker i ett kapitel |
| `overgangsbestammelser(lag, sfs_andring?)` | Övergångsregler för en lagändring |
| `lista_kallor()` | Vilka lagar som finns och hur aktuella de är |

`lag` kan anges som SFS-nummer (`1991:614`), kortnamn eller alias (se tabellen ovan).

## Kom igång

```bash
uv sync
uv run brf-mcp-ingest      # hämtar lagarna och bygger data/brf.db
uv run pytest
uv run python scripts/smoke_test.py   # anropar alla verktyg via en riktig MCP-klient
```

Kör `brf-mcp-ingest` igen när lagarna ändras. Databasen byggs i en temporär fil och
ersätter den gamla först när alla källor har hämtats. Databasens sökväg kan ändras med
miljövariabeln `BRF_MCP_DB`.

### Koppla till Claude Code

```bash
claude mcp add brf-regler -- uv --directory /Users/antoneriksmo/kodrepos/Brf-mcp run brf-mcp
```

### Koppla till Claude Desktop

I `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "brf-regler": {
      "command": "/Users/antoneriksmo/.local/bin/uv",
      "args": ["--directory", "/Users/antoneriksmo/kodrepos/Brf-mcp", "run", "brf-mcp"]
    }
  }
}
```

### Felsöka med MCP Inspector

```bash
npx @modelcontextprotocol/inspector uv --directory /Users/antoneriksmo/kodrepos/Brf-mcp run brf-mcp
```

## Lägga till en lag

Lägg till en `SfsSource` (lag/förordning) eller `BfsSource` (Boverkets föreskrift) i
[`src/brf_mcp/sources.py`](src/brf_mcp/sources.py) och kör `brf-mcp-ingest`.
SFS-tolken ([`parse_sfs.py`](src/brf_mcp/parse_sfs.py)) fungerar för Riksdagens textformat.
BFS-tolken ([`parse_bfs.py`](src/brf_mcp/parse_bfs.py)) är byggd för föreskrifter utan
kapitelindelning, som OVK-föreskrifterna. Större föreskrifter med kapitel (t.ex. Boverkets
byggregler) behöver stöd för kapitel innan de läggs till.

## Struktur

```
src/brf_mcp/
  sources.py    register över källor
  parse_sfs.py  SFS-text → kapitel/paragrafer/lydelser
  parse_bfs.py  BFS-PDF (omtryck) → paragrafer
  db.py         SQLite + FTS5, giltighetslogik
  ingest.py     hämtar källor och bygger databasen
  server.py     MCP-servern och dess verktyg
tests/          enhetstester för tolkning, val av omtryck och hjälpfunktioner
scripts/        röktest mot servern över stdio
```

## Nästa steg

- Fler av Boverkets föreskrifter, t.ex. om energideklaration (BFS 2007:4), och
  kapitelstöd i BFS-tolken för byggreglerna.
- Vägledning från Boverket, Skatteverket, Bolagsverket och MSB som avsnitt med URL och
  hämtdatum.
- Fler författningar: hyreslagen (12 kap. jordabalken), förordning (2018:759) om
  ekonomiska föreningar.
- En testsvit med 20 verkliga styrelsefrågor och förväntade paragrafer.
- Semantisk sökning (embeddings) som komplement till fulltext. Fulltextsökningen
  hittar inte omskrivningar som "giltig i tio år" när lagen säger "får användas i tio år".
