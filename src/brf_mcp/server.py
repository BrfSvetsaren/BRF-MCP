"""MCP-server med regler och lagtext för bostadsrättsföreningar.

Kör:  uv run brf-mcp      (stdio)
"""

from __future__ import annotations

import re
import sqlite3

from mcp.server.mcpserver import MCPServer

from . import db
from .parse_sfs import normalize_number
from .sources import SOURCES, resolve_source

INSTRUCTIONS = """\
Den här servern ger ordagrann svensk lagtext och myndighetsföreskrifter som rör
bostadsrättsföreningar, uppdelad per kapitel och paragraf: bostadsrättslagen, lagen om
ekonomiska föreningar, plan- och bygglagen/-förordningen (bl.a. skyldigheten att göra OVK),
lag och förordning om energideklaration samt Boverkets föreskrifter om OVK (BFS 2011:16)
med besiktningsintervall.

Riktlinjer:
- Sök med `sok_regler` och hämta sedan hela paragrafen med `hamta_paragraf` innan du drar slutsatser.
- Ange alltid källa i svaret, t.ex. "7 kap. 10 § bostadsrättslagen (1991:614)" eller
  "3 § Boverkets föreskrifter om funktionskontroll av ventilationssystem (BFS 2011:16)", och länka till källan.
- I Boverkets föreskrifter är text under "Allmänt råd:" rekommendationer, inte bindande krav.
- Var uppmärksam på giltighet: en paragraf kan finnas i en gällande och en kommande lydelse.
- Stadgarna i den enskilda föreningen kan innehålla egna regler. Påminn om det när det är relevant.
- Informationen är inte juridisk rådgivning. Hänvisa till jurist vid tvist eller osäkerhet.
"""

mcp = MCPServer("brf-regler", instructions=INSTRUCTIONS)

_conn: sqlite3.Connection | None = None


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        path = db.db_path()
        if not path.exists():
            raise RuntimeError(
                f"Databasen saknas ({path}). Kör `uv run brf-mcp-ingest` först."
            )
        _conn = db.connect(path)
    return _conn


def _kallor() -> dict[str, sqlite3.Row]:
    return {r["sfs"]: r for r in conn().execute("SELECT * FROM kallor")}


def _ref(row: sqlite3.Row, kallor: dict[str, sqlite3.Row]) -> str:
    kap = f"{row['kapitel']} kap. " if row["kapitel"] else ""
    k = kallor[row["sfs"]]
    namn = k["kortnamn"] if k["typ"] == "BFS" else k["kortnamn"][0].lower() + k["kortnamn"][1:]
    return f"{kap}{row['paragraf']} § {namn} ({row['sfs']})"


def _status(row: sqlite3.Row) -> str:
    s = db.giltighet(row["ikraft"], row["upphor"])
    if row["ikraft"]:
        return f"{s}, träder i kraft {row['ikraft']}"
    if row["upphor"]:
        return f"{s}, upphör att gälla {row['upphor']}"
    return s


def _format(row: sqlite3.Row, kallor: dict[str, sqlite3.Row], full: bool = True) -> str:
    k = kallor[row["sfs"]]
    head = f"### {_ref(row, kallor)}"
    meta = [f"Lydelse: {_status(row)}"]
    if row["rubrik"]:
        meta.append(f"Rubrik: {row['rubrik']}")
    if row["kapitel_rubrik"]:
        meta.append(f"Kapitel: {row['kapitel_rubrik']}")
    meta.append(f"Källa: {k['url']} (ändrad t.o.m. {k['andrad_tom']}, hämtad {k['hamtad'][:10]})")
    if k["anmarkning"] and "VARNING" in k["anmarkning"]:
        meta.append(k["anmarkning"])
    text = row["text"]
    if not full and len(text) > 600:
        text = text[:600].rsplit(" ", 1)[0] + " …"
    return "\n".join([head, *meta, "", text])


def _resolve_or_error(lag: str) -> tuple[str | None, str | None]:
    src = resolve_source(lag)
    if src is None:
        namn = ", ".join(f"{s.kortnamn} ({s.id})" for s in SOURCES)
        return None, f"Okänd lag '{lag}'. Tillgängliga: {namn}."
    return src.id, None


@mcp.tool()
def sok_regler(fraga: str, lag: str | None = None, max_traffar: int = 8) -> str:
    """Fulltextsök i lagtext om bostadsrättsföreningar.

    Args:
        fraga: Sökord på svenska, t.ex. "andrahandsuthyrning samtycke" eller "extra föreningsstämma".
            Använd lagens egna ord; sökningen matchar ordbörjan (prefix).
        lag: Begränsa till en lag. Beteckning eller kortnamn: "brl" (bostadsrättslagen), "lef" (ekonomiska föreningar), "pbl", "pbf" (bl.a. skyldighet att göra OVK), "ovk" (Boverkets OVK-föreskrifter, BFS 2011:16, med besiktningsintervall), "energideklarationslagen", "energideklarationsförordningen". Se lista_kallor.
        max_traffar: Högst antal träffar (1–25).
    """
    sfs = None
    if lag:
        sfs, err = _resolve_or_error(lag)
        if err:
            return err
    max_traffar = max(1, min(max_traffar, 25))
    kallor = _kallor()

    rows: list[sqlite3.Row] = []
    for op in ("AND", "OR"):  # först alla ord, annars något av orden
        q = db.fts_query(fraga, op)
        if q is None:
            return "Ange minst ett sökord."
        sql = """SELECT p.* FROM paragrafer_fts f JOIN paragrafer p ON p.id = f.rowid
                 WHERE paragrafer_fts MATCH ? {filt}
                 ORDER BY bm25(paragrafer_fts, 5.0, 2.0, 1.0) LIMIT ?"""
        params: list = [q]
        filt = ""
        if sfs:
            filt, params = "AND p.sfs = ?", [q, sfs]
        rows = conn().execute(sql.format(filt=filt), [*params, max_traffar]).fetchall()
        if rows:
            break

    if not rows:
        return f"Inga träffar för '{fraga}'. Prova andra ord eller färre ord."
    delar = [f"{len(rows)} träffar för '{fraga}' (utdrag – hämta hela texten med hamta_paragraf):"]
    delar += [_format(r, kallor, full=False) for r in rows]
    return "\n\n".join(delar)


@mcp.tool()
def hamta_paragraf(lag: str, paragraf: str, kapitel: str | None = None) -> str:
    """Hämta den fullständiga texten för en paragraf, med alla lydelser (gällande/kommande).

    Args:
        lag: Beteckning eller kortnamn: "brl" (bostadsrättslagen), "lef" (ekonomiska föreningar), "pbl", "pbf" (bl.a. skyldighet att göra OVK), "ovk" (Boverkets OVK-föreskrifter, BFS 2011:16, med besiktningsintervall), "energideklarationslagen", "energideklarationsförordningen". Se lista_kallor.
        paragraf: Paragrafnummer, t.ex. "10" eller "3 a".
        kapitel: Kapitelnummer, t.ex. "7". Krävs för lagar med kapitelindelning.
    """
    sfs, err = _resolve_or_error(lag)
    if err:
        return err
    kallor = _kallor()
    params = [sfs, normalize_number(paragraf)]
    sql = "SELECT * FROM paragrafer WHERE sfs = ? AND paragraf = ?"
    if kapitel:
        sql += " AND kapitel = ?"
        params.append(normalize_number(kapitel.removesuffix("kap.").strip()))
    rows = conn().execute(sql + " ORDER BY ordning", params).fetchall()
    if not rows:
        var = f"{kapitel} kap. " if kapitel else ""
        return f"Hittade ingen {var}{paragraf} § i {kallor[sfs]['kortnamn'].lower()}."
    if len({r["kapitel"] for r in rows}) > 1:
        kap = ", ".join(sorted({r["kapitel"] for r in rows}, key=lambda k: (len(k), k)))
        return f"{paragraf} § finns i flera kapitel ({kap}). Ange kapitel."
    return "\n\n".join(_format(r, kallor) for r in rows)


@mcp.tool()
def innehallsforteckning(lag: str, kapitel: str | None = None) -> str:
    """Visa en lags kapitel, eller paragraferna och rubrikerna i ett kapitel.

    Args:
        lag: Beteckning eller kortnamn: "brl" (bostadsrättslagen), "lef" (ekonomiska föreningar), "pbl", "pbf" (bl.a. skyldighet att göra OVK), "ovk" (Boverkets OVK-föreskrifter, BFS 2011:16, med besiktningsintervall), "energideklarationslagen", "energideklarationsförordningen". Se lista_kallor.
        kapitel: Om angivet: lista paragraferna i det kapitlet.
    """
    sfs, err = _resolve_or_error(lag)
    if err:
        return err
    k = _kallor()[sfs]
    har_kapitel = conn().execute(
        "SELECT 1 FROM paragrafer WHERE sfs = ? AND kapitel != '' LIMIT 1", (sfs,)
    ).fetchone()
    if not kapitel and har_kapitel:
        rows = conn().execute(
            """SELECT kapitel, kapitel_rubrik, COUNT(*) n, MIN(ordning) o FROM paragrafer
               WHERE sfs = ? GROUP BY kapitel ORDER BY o""",
            (sfs,),
        ).fetchall()
        rader = [f"- {r['kapitel']} kap. {r['kapitel_rubrik']} ({r['n']} §)" for r in rows]
        return f"{k['titel']} – {k['url']}\n\n" + "\n".join(rader)

    # Lagar utan kapitelindelning listas paragraf för paragraf direkt.
    kap = normalize_number(kapitel.removesuffix("kap.").strip()) if har_kapitel and kapitel else ""
    rows = conn().execute(
        "SELECT * FROM paragrafer WHERE sfs = ? AND kapitel = ? ORDER BY ordning", (sfs, kap)
    ).fetchall()
    if not rows:
        return f"Kapitel {kap} finns inte i {k['kortnamn'].lower()}."
    rubrik = f"{kap} kap. {rows[0]['kapitel_rubrik']} – {k['titel']}" if kap else f"{k['titel']} – {k['url']}"
    rader, senaste_rubrik = [rubrik], None
    for r in rows:
        if r["rubrik"] and r["rubrik"] != senaste_rubrik:
            rader.append(f"\n**{r['rubrik']}**")
            senaste_rubrik = r["rubrik"]
        status = db.giltighet(r["ikraft"], r["upphor"])
        tag = "" if status == "gällande" and not r["upphor"] else f" [{_status(r)}]"
        forsta = " ".join(r["text"].split()).split(". ")[0][:110]
        rader.append(f"- {r['paragraf']} §{tag}: {forsta}…")
    return "\n".join(rader)


@mcp.tool()
def lista_kallor() -> str:
    """Lista vilka källor (lagar och föreskrifter) servern innehåller, hur aktuella de är och var de kommer ifrån."""
    rows = conn().execute(
        """SELECT k.*, COUNT(p.id) n FROM kallor k LEFT JOIN paragrafer p ON p.sfs = k.sfs
           GROUP BY k.sfs ORDER BY k.sfs"""
    ).fetchall()
    rader = []
    for r in rows:
        rad = (f"- {r['titel']}: {r['n']} paragrafer, ändrad t.o.m. {r['andrad_tom']}, "
               f"hämtad {r['hamtad'][:10]}. {r['url']}")
        if r["anmarkning"]:
            rad += f"\n  {r['anmarkning']}"
        rader.append(rad)
    return (
        "Källor: lagar och förordningar från Riksdagens öppna data, "
        "Boverkets föreskrifter från Boverkets rättsinformation (rinfo.boverket.se).\n"
        + "\n".join(rader)
    )


@mcp.tool()
def overgangsbestammelser(lag: str, sfs_andring: str | None = None) -> str:
    """Hämta övergångsbestämmelser – vad som gäller under en övergångsperiod efter en lagändring.

    Args:
        lag: Beteckning eller kortnamn: "brl" (bostadsrättslagen), "lef" (ekonomiska föreningar), "pbl", "pbf" (bl.a. skyldighet att göra OVK), "ovk" (Boverkets OVK-föreskrifter, BFS 2011:16, med besiktningsintervall), "energideklarationslagen", "energideklarationsförordningen". Se lista_kallor.
        sfs_andring: Ändringslagens SFS-nummer, t.ex. "2026:1931". Utan detta visas de senaste.
    """
    sfs, err = _resolve_or_error(lag)
    if err:
        return err
    text = _kallor()[sfs]["overgangsbestammelser"] or ""
    # Blocken inleds av en rad med bara ett SFS-nummer.
    delar = re.split(r"\n(?=\d{4}:\d+\s*\n)", "\n" + text)
    delar = [d.strip() for d in delar if d.strip()]
    if sfs_andring:
        traff = [d for d in delar if d.startswith(sfs_andring.strip())]
        return traff[0] if traff else f"Inga övergångsbestämmelser för {sfs_andring} i {lag}."
    return "\n\n".join(delar[-5:])


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
