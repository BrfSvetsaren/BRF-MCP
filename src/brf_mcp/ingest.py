"""Hämtar källorna i sources.py och bygger om databasen.

Kör:  uv run brf-mcp-ingest                      (embeddings med standardmodellen)
      uv run brf-mcp-ingest --modeller kblab,bge-m3
      uv run brf-mcp-ingest --utan-embeddings

Databasen byggs i en temporär fil och ersätter den gamla först när alla källor
har hämtats. Misslyckas en källa behålls den gamla databasen orörd.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timezone
from functools import cache
from pathlib import Path

import httpx

from . import db, parse_bfs, parse_sfs, semantic
from .parse_sfs import SfsDocument
from .sources import SOURCES, BfsSource, SfsSource, Source

USER_AGENT = "brf-mcp/0.1"
BOVERKET_FEED = "https://rinfo.boverket.se/index.atom"

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "le": "http://purl.org/atompub/link-extensions/1.0",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "dct": "http://purl.org/dc/terms/",
    "rpubl": "http://rinfo.lagrummet.se/ns/2008/11/rinfo/publ#",
}


def fetch(url: str) -> httpx.Response:
    resp = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=60, follow_redirects=True)
    resp.raise_for_status()
    return resp


@dataclass
class Fetched:
    doc: SfsDocument
    andrad_tom: str | None
    anmarkning: str | None = None


# --- SFS (Riksdagens öppna data) ---------------------------------------------------


def fetch_sfs(src: SfsSource, raw_dir: Path) -> Fetched:
    text = fetch(src.text_url).text
    (raw_dir / f"{src.dok_id}.txt").write_text(text, encoding="utf-8")
    doc = parse_sfs.parse(text)
    andrad = doc.metadata.get("Ändrad", "").removeprefix("t.o.m.").strip() or None
    anm = None
    if src.kapitel:
        doc.paragrafer = [p for p in doc.paragrafer if p.kapitel in src.kapitel]
        kap = ", ".join(f"{k} kap." for k in src.kapitel)
        anm = f"Endast {kap} ingår; övriga kapitel i {doc.titel or src.titel} är inte inlagda."
    return Fetched(doc=doc, andrad_tom=andrad, anmarkning=anm)


# --- BFS (Boverkets rättsinformationsflöde) ------------------------------------------


@dataclass
class BfsVersion:
    id: str  # "BFS 2025:6"
    uri: str  # "http://rinfo.lagrummet.se/publ/bfs/2025:6"
    pdf_url: str
    pdf_md5: str | None
    ikraft: str  # ÅÅÅÅ-MM-DD
    omtryck_av: str | None  # grundförfattningens URI om dokumentet är ett omtryck


@cache
def boverket_feed() -> ET.Element:
    return ET.fromstring(fetch(BOVERKET_FEED).content)


def bfs_versions(src: BfsSource) -> list[BfsVersion]:
    """Grundförfattningen och alla ändringar i den, sorterade efter ikraftträdande."""
    versions = []
    for entry in boverket_feed().findall("atom:entry", NS):
        content = entry.find("atom:content", NS)
        if content is None or f"/{src.folder}/pdf/" not in content.get("src", ""):
            continue
        rdf_link = entry.find("atom:link[@type='application/rdf+xml']", NS)
        rdf = ET.fromstring(fetch(rdf_link.get("href")).content)
        forfattning = rdf[0]
        omtryck = forfattning.find("rpubl:omtryckAv", NS)
        versions.append(
            BfsVersion(
                id=forfattning.findtext("dct:identifier", namespaces=NS),
                uri=entry.findtext("atom:id", namespaces=NS),
                pdf_url=content.get("src"),
                pdf_md5=content.get(f"{{{NS['le']}}}md5"),
                ikraft=forfattning.findtext("rpubl:ikrafttradandedatum", namespaces=NS),
                omtryck_av=omtryck.get(f"{{{NS['rdf']}}}resource") if omtryck is not None else None,
            )
        )
    return sorted(versions, key=lambda v: (v.ikraft, v.id))


def choose_base(
    versions: list[BfsVersion], src: BfsSource, idag: date | None = None
) -> tuple[BfsVersion, list[BfsVersion]]:
    """Välj den senaste fullständiga texten (grundförfattning eller omtryck) som trätt i kraft.

    Returnerar den och de ändringar som kommit efter den och alltså inte är inarbetade.
    """
    idag_s = (idag or date.today()).isoformat()
    fulltext = [v for v in versions if v.uri == src.rinfo_uri or v.omtryck_av == src.rinfo_uri]
    gallande = [v for v in fulltext if v.ikraft <= idag_s]
    if not gallande:
        raise RuntimeError(f"Inget gällande omtryck av {src.id} hittades")
    bas = gallande[-1]
    senare = [v for v in versions if (v.ikraft, v.id) > (bas.ikraft, bas.id)]
    return bas, senare


def fetch_bfs(src: BfsSource, raw_dir: Path) -> Fetched:
    versions = bfs_versions(src)
    if not versions:
        raise RuntimeError(f"{src.id} finns inte i {BOVERKET_FEED}")
    bas, senare = choose_base(versions, src)

    data = fetch(bas.pdf_url).content
    if bas.pdf_md5 and hashlib.md5(data).hexdigest() != bas.pdf_md5:
        raise RuntimeError(f"Kontrollsumman för {bas.pdf_url} stämmer inte med flödet")
    (raw_dir / Path(bas.pdf_url).name).write_bytes(data)

    doc = parse_bfs.parse(parse_bfs.pdf_to_text(data), titel=src.titel)
    anm = [f"Texten bygger på {'omtrycket ' if bas.omtryck_av else ''}{bas.id} "
           f"(i kraft {bas.ikraft}), {bas.pdf_url}."]
    if senare:
        lista = ", ".join(f"{v.id} (i kraft {v.ikraft})" for v in senare)
        anm.append(f"VARNING: senare ändringar är inte inarbetade i texten: {lista}.")
    return Fetched(doc=doc, andrad_tom=versions[-1].id, anmarkning=" ".join(anm))


# --- Databas -----------------------------------------------------------------------


def store(conn, src: Source, f: Fetched) -> None:
    doc = f.doc
    if not doc.paragrafer:
        raise RuntimeError(f"Inga paragrafer hittades i {src.id}")
    conn.execute(
        """INSERT INTO kallor (sfs, typ, titel, kortnamn, url, andrad_tom, hamtad,
                              overgangsbestammelser, anmarkning)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            src.id,
            "BFS" if isinstance(src, BfsSource) else "SFS",
            doc.titel or src.titel,
            src.kortnamn,
            src.lasbar_url,
            f.andrad_tom,
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            doc.overgangsbestammelser,
            f.anmarkning,
        ),
    )
    conn.executemany(
        """INSERT INTO paragrafer
           (sfs, kapitel, kapitel_rubrik, paragraf, rubrik, text, ikraft, upphor, andrad_genom, ordning)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (src.id, p.kapitel, p.kapitel_rubrik, p.paragraf, p.rubrik, p.text,
             p.ikraft, p.upphor, p.andrad_genom, p.ordning)
            for p in doc.paragrafer
        ],
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Hämtar källorna och bygger databasen.")
    ap.add_argument(
        "--modeller",
        default=semantic.vald_modell(),
        help=f"Kommaseparerade embeddingmodeller ({', '.join(semantic.MODELLER)}). "
        f"Standard: BRF_MCP_EMBED_MODEL eller {semantic.DEFAULT_MODELL}.",
    )
    ap.add_argument("--utan-embeddings", action="store_true", help="Bygg bara fulltextindex.")
    args = ap.parse_args()
    modeller = [] if args.utan_embeddings else [m.strip() for m in args.modeller.split(",") if m.strip()]
    for m in modeller:
        if m not in semantic.MODELLER:
            ap.error(f"okänd modell '{m}', välj bland {', '.join(semantic.MODELLER)}")

    path = db.db_path()
    raw_dir = path.parent / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    conn = db.connect(tmp)
    ok = True
    for src in SOURCES:
        try:
            f = fetch_bfs(src, raw_dir) if isinstance(src, BfsSource) else fetch_sfs(src, raw_dir)
            store(conn, src, f)
            print(f"✓ {src.titel}: {len(f.doc.paragrafer)} paragrafer")
            if f.anmarkning:
                print(f"  {f.anmarkning}")
        except Exception as e:  # samla alla fel innan vi avbryter
            ok = False
            print(f"✗ {src.titel}: {e}", file=sys.stderr)
    db.rebuild_fts(conn)
    conn.commit()
    if ok:
        for m in modeller:
            try:
                n = semantic.bygg_index(conn, m)
                print(f"✓ Embeddings ({m}): {n} bitar")
            except Exception as e:
                ok = False
                print(f"✗ Embeddings ({m}): {e}", file=sys.stderr)
    conn.close()
    if not ok:
        tmp.unlink(missing_ok=True)
        print(f"Avbröt – den befintliga databasen ({path}) är oförändrad.", file=sys.stderr)
        sys.exit(1)
    os.replace(tmp, path)
    print(f"Databas: {path}")


if __name__ == "__main__":
    main()
