"""SQLite-lagring med FTS5-fulltextsökning och sqlite-vec för semantisk sökning."""

from __future__ import annotations

import os
import re
import sqlite3
from datetime import date
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "brf.db"

SCHEMA = """
-- Kolumnen "sfs" är källans beteckning: "1991:614" för SFS, "BFS 2011:16" för Boverket.
CREATE TABLE IF NOT EXISTS kallor (
    sfs TEXT PRIMARY KEY,
    typ TEXT NOT NULL,            -- 'SFS' eller 'BFS'
    titel TEXT NOT NULL,
    kortnamn TEXT NOT NULL,
    url TEXT NOT NULL,
    andrad_tom TEXT,              -- t.ex. "SFS 2026:1931" eller "BFS 2025:6"
    hamtad TEXT NOT NULL,
    overgangsbestammelser TEXT,
    anmarkning TEXT               -- t.ex. vilket omtryck texten bygger på, och varningar
);
CREATE TABLE IF NOT EXISTS paragrafer (
    id INTEGER PRIMARY KEY,
    sfs TEXT NOT NULL REFERENCES kallor(sfs),
    kapitel TEXT NOT NULL,
    kapitel_rubrik TEXT NOT NULL,
    paragraf TEXT NOT NULL,
    rubrik TEXT NOT NULL,
    text TEXT NOT NULL,
    ikraft TEXT,
    upphor TEXT,
    andrad_genom TEXT,
    ordning INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_par ON paragrafer(sfs, kapitel, paragraf);
CREATE VIRTUAL TABLE IF NOT EXISTS paragrafer_fts USING fts5(
    rubrik, kapitel_rubrik, text,
    content='paragrafer', content_rowid='id',
    tokenize='unicode61 remove_diacritics 0'
);
"""


def db_path() -> Path:
    return Path(os.environ.get("BRF_MCP_DB", DEFAULT_DB))


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    load_vec(conn)
    conn.executescript(SCHEMA)
    return conn


def load_vec(conn: sqlite3.Connection) -> None:
    """Laddar sqlite-vec (vektorsökning) i anslutningen."""
    import sqlite_vec

    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)


def rebuild_fts(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO paragrafer_fts(paragrafer_fts) VALUES('rebuild')")


def giltighet(ikraft: str | None, upphor: str | None, idag: date | None = None) -> str:
    """Status för en lydelse: 'gällande', 'kommande' eller 'upphävd'.

    Datum anges som ÅÅÅÅ-MM-DD; fritext som "den dag som regeringen bestämmer"
    betyder att tidpunkten ännu inte är bestämd.
    """
    idag_s = (idag or date.today()).isoformat()
    iso = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    if ikraft and (not iso.match(ikraft) or ikraft > idag_s):
        return "kommande"
    if upphor and iso.match(upphor) and upphor <= idag_s:
        return "upphävd"
    return "gällande"


def fts_query(fraga: str, operator: str = "AND") -> str | None:
    """Gör om en fri fråga till en säker FTS5-fråga med prefixsökning per ord."""
    ord_ = [w for w in re.findall(r"[\wåäöÅÄÖ]+", fraga.lower()) if len(w) > 1]
    if not ord_:
        return None
    return f" {operator} ".join(f'"{w}"*' for w in ord_)
