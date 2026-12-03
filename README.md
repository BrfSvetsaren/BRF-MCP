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
| Bostadsrättsförordning (1991:630) | `bostadsrättsförordningen` | Ekonomisk plan, kostnadskalkyl, intygsgivare |
| Jordabalk (1970:994), **endast 12 kap.** | `hyreslagen`, `jb` | Uthyrning av lokaler, garage och hyresrätter |
| Lag (2003:778) om skydd mot olyckor | `lso` | Brandskydd, sotning och brandskyddskontroll |
| Förordning (2003:789) om skydd mot olyckor | `fso` | Detaljregler om sotning och brandskydd |
| Miljöbalk (1998:808), **endast 9 kap.** | `mb`, `miljöbalken` | Hälsoskydd: ohyra, olägenheter i bostäder |
| Förordning (1998:899) om miljöfarlig verksamhet och hälsoskydd | `fmh` | Hälsoskydd, anmälningsplikt |
| Årsredovisningslag (1995:1554) | `årl` | Årsredovisning, nyckeltal i förvaltningsberättelsen (6 kap. 3 a §) |
| Bokföringslag (1999:1078) | `bfl` | Bokföring, arkivering av räkenskapsinformation |
| Inkomstskattelag (1999:1229), **endast 2 kap.** | `il` | Privatbostadsföretag, "äkta" förening (2 kap. 17 §) |
| Kamerabevakningslag (2018:1200) | `kamerabevakningslagen` | Kameror i trapphus och garage, skyltning |
| Lag (2018:218) med kompletterande bestämmelser till EU:s dataskyddsförordning | `dataskyddslagen`, `gdpr` | Medlems- och lägenhetsregister |
| Anläggningslag (1973:1149) | `anläggningslagen` | Gemensamhetsanläggningar |
| Lag (1973:1150) om förvaltning av samfälligheter | `samfällighetslagen` | Samfällighetsföreningar |
| Lag (2006:378) om lägenhetsregister | `lägenhetsregister` | Lägenhetsnummer, uppgiftsskyldighet |
| Diskrimineringslag (2008:567) | `dl` | Prövning av medlemskap |
| Arbetsmiljölag (1977:1160), **endast 3 kap.** | `aml` | Byggherreansvar och byggarbetsmiljösamordnare vid renovering |

Ur stora balkar lagras bara de kapitel som rör föreningar (`kapitel` i
[`sources.py`](src/brf_mcp/sources.py)). `lista_kallor` visar vilka kapitel som ingår.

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
| `sok_regler(fraga, lag?, max_traffar?, metod?)` | Hybridsökning: fulltext + semantisk (se nedan) |
| `hamta_paragraf(lag, paragraf, kapitel?)` | Hela paragrafen, alla lydelser |
| `innehallsforteckning(lag, kapitel?)` | Kapitel, eller paragrafer och rubriker i ett kapitel |
| `overgangsbestammelser(lag, sfs_andring?)` | Övergångsregler för en lagändring |
| `lista_kallor()` | Vilka lagar som finns och hur aktuella de är |

`lag` kan anges som SFS-nummer (`1991:614`), kortnamn eller alias (se tabellen ovan).

## Sökning

`sok_regler` kombinerar två sökningar:

- **Fulltext** (SQLite FTS5, BM25, prefixmatchning) hittar lagens egna termer:
  "andrahandsupplåtelse", "OVK", "jäv".
- **Semantisk sökning** (embeddings i [sqlite-vec](https://github.com/asg017/sqlite-vec))
  hittar omskrivningar och vardagliga frågor: "hur länge gäller en energideklaration?"
  hittar 6 b § ("får användas i tio år").

Resultaten slås ihop med *reciprocal rank fusion*. I hybridläget räknas bara paragrafer som
innehåller alla sökord som fulltextträffar. Om det räcker att något ord matchar blir det
mest brus för frågor på vanlig svenska. `metod="fulltext"` eller `metod="semantisk"` kör
bara den ena sökningen.

Varje paragraf får en vektor med lagens namn, kapitel och rubrik först. Paragrafer som är
längre än modellens maxlängd delas vid meningsslut. Standardmodellen är
[`KBLab/sentence-bert-swedish-cased`](https://huggingface.co/KBLab/sentence-bert-swedish-cased).
Andra modeller väljs med `BRF_MCP_EMBED_MODEL` (`kblab`, `kblab-q8`, `e5`, `bge-m3`, se
[`semantic.py`](src/brf_mcp/semantic.py)). Servern måste använda samma modell som
indexet byggdes med.

Modellerna körs med [ONNX Runtime](https://onnxruntime.ai/), inte torch. De exporteras
en gång till ONNX med `brf-mcp-export` ([`export_onnx.py`](src/brf_mcp/export_onnx.py)),
som är det enda som behöver torch och sentence-transformers (beroendegruppen `export`).
Exporten hamnar i `data/modeller/<modell>/` (eller `BRF_MCP_MODELLER`) och ger samma
vektorer som sentence-transformers. `kblab-q8` är samma modell kvantiserad till int8:
119 MB i stället för 474 MB, med något sämre träffar (se nedan).

### Utvärdering

[`eval/fragor.json`](eval/fragor.json) innehåller styrelsefrågor med de paragrafer som
besvarar dem: dels vardagliga frågor, dels sökord med lagens egna termer.

```bash
uv run python scripts/eval_search.py                                  # standardmodellen
uv run python scripts/eval_search.py --modeller kblab,e5,bge-m3 --detaljer
```

Resultat 2026-12-03 med 25 källor (andel frågor där en förväntad paragraf finns bland de
1 och 5 första träffarna; MRR@10 är medelvärdet av 1/plats):

| Metod | Vardagliga frågor (35)<br>@1 / @5 / MRR | Sökord (20)<br>@1 / @5 / MRR |
|---|---|---|
| fulltext | 9 % / 14 % / 0,12 | 75 % / 95 % / 0,83 |
| hybrid, `kblab` | 40 % / 66 % / 0,53 | 70 % / 100 % / 0,81 |
| hybrid, `kblab-q8` (int8) | 34 % / 69 % / 0,50 | 65 % / 100 % / 0,80 |
| hybrid, `e5` (multilingual-e5-large) | 51 % / 69 % / 0,58 | 80 % / 100 % / 0,87 |
| hybrid, `bge-m3` | 46 % / 80 % / 0,59 | 80 % / 95 % / 0,87 |

Hybridsökningen ger samma resultat som ren semantisk sökning på vardagliga frågor och
är bättre på sökord. Med 35 vardagliga frågor motsvarar en fråga ca 3 procentenheter.
`bge-m3` (ca 2,3 GB) är bäst i mätningen, men `kblab` (ca 500 MB) är kvar som standard.

Med fler källor blir allmänna frågor svårare: samfällighetslagen har egna regler om
föreningsstämma och styrelse och konkurrerar med lagen om ekonomiska föreningar.
Begränsa då sökningen med `lag`. Att i stället ge randlagarna lägre vikt i
sammanslagningen provades (vikt 0,6–0,85) men gav sämre totalresultat.

## Kom igång

```bash
uv sync                    # inklusive gruppen export (torch) för att exportera modellen
uv run brf-mcp-ingest      # hämtar lagarna, bygger data/brf.db och embeddings
uv run pytest
uv run python scripts/smoke_test.py   # anropar alla verktyg via en riktig MCP-klient
```

Första gången laddas embeddingmodellen ner från Hugging Face (ca 500 MB) och exporteras
till ONNX. Embeddings för en befintlig databas kan byggas om utan att hämta lagarna igen
med `uv run brf-mcp-embed`. Finns ONNX-modellen redan klarar sig servern och indexeringen
utan torch (`uv sync --no-default-groups`).

Kör `brf-mcp-ingest` igen när lagarna ändras. Databasen byggs i en temporär fil och
ersätter den gamla först när alla källor har hämtats. Databasens sökväg kan ändras med
miljövariabeln `BRF_MCP_DB`.

### Docker

En färdig image med lagtexterna, embeddings och embeddingmodellen (ONNX, utan torch)
inbyggda publiceras på `ghcr.io/brfsvetsaren/brf-mcp` för `linux/amd64` och
`linux/arm64` ([`docker.yml`](.github/workflows/docker.yml)):

- **Varje måndag** hämtas källorna. En ny image byggs bara om lagtexterna har ändrats
  sedan den publicerade imagen. Imagen bär en etikett med en hash över lagtexterna
  (`se.brf-mcp.lagtext-sha256`, se [`scripts/lagtext_hash.py`](scripts/lagtext_hash.py)),
  och den jämförs med en nyhämtad databas.
- **Manuellt** (Actions → Docker-image → *Run workflow*) byggs och publiceras alltid en
  ny image. Gör det efter kodändringar: en push till `main` bygger ingenting.
- **Pull requests** bygger och röktestar imagen, men publicerar den inte.

Taggar: `latest`, datumet för bygget (`2026-12-07`) och commit (`sha-…`). En image
publiceras bara om röktestet går igenom mot den.

Bygg lokalt med `docker build -t brf-mcp .` (`--build-arg EMBED_MODEL=kblab-q8` för en
mindre image, eller `bge-m3` för en annan modell).

### Använda imagen i Claude

Servern pratar MCP över stdin/stdout, så Claude startar en container per session med
`docker run -i --rm`. Den behöver inget nätverk och kan köras med `--network none`.
Docker (t.ex. Docker Desktop) måste vara installerat och igång.

Hämta imagen först (ca 600 MB). Annars laddas den ner första gången Claude startar
servern, och det kan ta längre tid än Claude väntar:

```bash
docker pull ghcr.io/brfsvetsaren/brf-mcp:latest
```

**Claude Code:**

```bash
claude mcp add brf-regler -- docker run -i --rm --network none ghcr.io/brfsvetsaren/brf-mcp:latest
```

Lägg till `--scope user` för att ha servern i alla projekt, eller `--scope project` för
att dela den med andra via `.mcp.json` i repot. Kontrollera med `claude mcp list`, eller
med `/mcp` i en session.

**Claude Desktop:** Settings → Developer → *Edit Config* öppnar
`claude_desktop_config.json` (macOS: `~/Library/Application Support/Claude/`, Windows:
`%APPDATA%\Claude\`). Lägg till:

```json
{
  "mcpServers": {
    "brf-regler": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "--network", "none", "ghcr.io/brfsvetsaren/brf-mcp:latest"]
    }
  }
}
```

Starta om Claude Desktop. Hittar den inte `docker`, ange hela sökvägen i `command`
(`which docker`, oftast `/usr/local/bin/docker` på macOS).

**Uppdatera:** imagen byggs om när lagarna ändras, men en redan hämtad image uppdateras
inte av sig själv. Kör `docker pull ghcr.io/brfsvetsaren/brf-mcp:latest` då och då, eller
lägg till `"--pull", "always"` (Claude Code: `--pull always`) före imagenamnet. Då kollar
Docker efter en ny version vid varje start, vilket kräver nätverk när servern startar.
`lista_kallor` visar när lagtexterna hämtades.

### Koppla till Claude Code (från källkoden)

```bash
claude mcp add brf-regler -- uv --directory /Users/antoneriksmo/kodrepos/Brf-mcp run brf-mcp
```

### Koppla till Claude Desktop (från källkoden)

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
  db.py         SQLite + FTS5 + sqlite-vec, giltighetslogik
  semantic.py   embeddings (ONNX Runtime), vektorsökning och sammanslagning (RRF)
  export_onnx.py  exporterar embeddingmodellerna till ONNX
  ingest.py     hämtar källor och bygger databasen
  server.py     MCP-servern och dess verktyg
tests/          enhetstester för tolkning, val av omtryck och hjälpfunktioner
scripts/        röktest mot servern över stdio, utvärdering av sökningen, lagtext-hash
eval/           frågor med förväntade paragrafer
```

## Nästa steg

- Fler av Boverkets föreskrifter, t.ex. om energideklaration (BFS 2007:4), och
  kapitelstöd i BFS-tolken för byggreglerna.
- Vägledning från Boverket, Skatteverket, Bolagsverket och MSB som avsnitt med URL och
  hämtdatum.
- Fler författningar: hyreslagen (12 kap. jordabalken), förordning (2018:759) om
  ekonomiska föreningar.
- Fler frågor i utvärderingen, gärna från riktiga styrelseärenden. Frågorna är skrivna
  med kännedom om paragraferna, så resultaten är troligen något för optimistiska.
