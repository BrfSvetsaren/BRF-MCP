"""Semantisk sökning: embeddings av paragrafer i sqlite-vec.

Varje paragraf (lydelse) får en eller flera vektorer. Långa paragrafer delas i bitar
som ryms i modellens maxlängd, och varje bit inleds med lagens namn, kapitel och rubrik
så att även en bit mitt i en paragraf vet vad den handlar om.

Vektorerna för varje modell ligger i en egen tabell (`vec_<modell>`), så att flera
modeller kan jämföras i samma databas (se scripts/eval_search.py).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Modell:
    namn: str  # Hugging Face-namn
    fraga_prefix: str = ""  # vissa modeller (e5) vill ha "query: " / "passage: "
    text_prefix: str = ""
    max_tokens: int | None = None  # begränsa modeller med väldigt lång kontext
    kvantiserad: bool = False  # int8-kvantiserad ONNX-modell (se export_onnx.py)


MODELLER: dict[str, Modell] = {
    "kblab": Modell("KBLab/sentence-bert-swedish-cased"),
    "kblab-q8": Modell("KBLab/sentence-bert-swedish-cased", kvantiserad=True),
    "e5": Modell("intfloat/multilingual-e5-large", "query: ", "passage: "),
    "bge-m3": Modell("BAAI/bge-m3", max_tokens=1024),
}
DEFAULT_MODELL = "kblab"

META_SCHEMA = """
CREATE TABLE IF NOT EXISTS embeddingar (
    modell TEXT PRIMARY KEY,      -- nyckel i MODELLER, t.ex. 'kblab'
    namn TEXT NOT NULL,           -- Hugging Face-namn
    dim INTEGER NOT NULL,
    antal_bitar INTEGER NOT NULL,
    skapad TEXT NOT NULL
);
"""


def vald_modell() -> str:
    """Modellen som servern söker med (miljövariabeln BRF_MCP_EMBED_MODEL)."""
    key = os.environ.get("BRF_MCP_EMBED_MODEL", DEFAULT_MODELL)
    if key not in MODELLER:
        raise ValueError(f"Okänd modell '{key}'. Välj en av: {', '.join(MODELLER)}")
    return key


def tabell(key: str) -> str:
    return "vec_" + re.sub(r"\W", "_", key)


def modellkatalog(key: str) -> Path:
    """Katalogen med den exporterade ONNX-modellen (BRF_MCP_MODELLER, annars bredvid databasen)."""
    from . import db

    bas = os.environ.get("BRF_MCP_MODELLER")
    return (Path(bas) if bas else db.db_path().parent / "modeller") / key


# --- Modell ------------------------------------------------------------------------


class Kodare:
    """En ONNX-exporterad sentence-transformer: tokenisering, modell och pooling."""

    def __init__(self, katalog: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.meta = json.loads((katalog / "brf_modell.json").read_text())
        self.max_seq_length: int = self.meta["max_seq_length"]
        self.dim: int = self.meta["dim"]
        # En tokenizer utan trunkering för att räkna token, en för att koda.
        self.raknare = Tokenizer.from_file(str(katalog / "tokenizer.json"))
        self.raknare.no_truncation()
        self.raknare.no_padding()
        self.tok = Tokenizer.from_file(str(katalog / "tokenizer.json"))
        self.tok.enable_truncation(self.max_seq_length)
        pad = self.meta["pad_token"]
        self.tok.enable_padding(pad_id=self.tok.token_to_id(pad), pad_token=pad)
        opt = ort.SessionOptions()
        opt.log_severity_level = 3
        # Prepacking lägger en extra, omformad kopia av vikterna i minnet (ca 200 MB för
        # kblab). Utan den tar en fråga ca 15 ms i stället för 7 ms.
        opt.add_session_config_entry("session.disable_prepacking", "1")
        # Arenan behåller minnet från den största batchen; utan den släpps det igen.
        opt.enable_cpu_mem_arena = False
        self.sess = ort.InferenceSession(
            str(katalog / "model.onnx"), opt, providers=["CPUExecutionProvider"]
        )
        self.inputs = {i.name for i in self.sess.get_inputs()}
        utdata = [o.name for o in self.sess.get_outputs()]
        self.utdata = "last_hidden_state" if "last_hidden_state" in utdata else utdata[0]

    def antal_tokens(self, s: str) -> int:
        return len(self.raknare.encode(s, add_special_tokens=False).ids)

    def koda(self, texter: list[str], batch_size: int = 16) -> np.ndarray:
        """Normaliserade vektorer, en rad per text."""
        ut = []
        for i in range(0, len(texter), batch_size):
            enc = self.tok.encode_batch(texter[i : i + batch_size])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            feeds = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.inputs:
                feeds["token_type_ids"] = np.zeros_like(ids)
            (h,) = self.sess.run([self.utdata], feeds)
            if self.meta["pooling"] == "cls":
                v = h[:, 0]
            else:
                m = mask[..., None].astype(h.dtype)
                v = (h * m).sum(1) / np.clip(m.sum(1), 1e-9, None)
            ut.append(v / np.clip(np.linalg.norm(v, axis=1, keepdims=True), 1e-12, None))
        return np.vstack(ut).astype(np.float32)


_modeller: dict[str, Kodare] = {}
_lock = threading.Lock()


def modell(key: str) -> Kodare:
    """Laddar modellen första gången. Saknas ONNX-exporten görs den, om torch finns."""
    with _lock:
        if key not in _modeller:
            katalog = modellkatalog(key)
            if not (katalog / "brf_modell.json").exists():
                from .export_onnx import exportera

                exportera(key, utskrift=lambda s: print(s, file=sys.stderr, flush=True))
            print(f"Laddar embeddingmodellen {MODELLER[key].namn} ({key}) …",
                  file=sys.stderr, flush=True)
            _modeller[key] = Kodare(katalog)
        return _modeller[key]


def koda(key: str, texter: list[str], fraga: bool = False) -> list[bytes]:
    cfg = MODELLER[key]
    prefix = cfg.fraga_prefix if fraga else cfg.text_prefix
    vecs = modell(key).koda([prefix + t for t in texter])
    return [v.tobytes() for v in vecs]


# --- Uppdelning --------------------------------------------------------------------

MENING = re.compile(r"(?<=[.;:])\s+|\n+")


def dela_text(text: str, rubrik: str, antal_tokens, max_tokens: int) -> list[str]:
    """Delar text i bitar som (med rubriken först) ryms i max_tokens.

    `antal_tokens` räknar token i en sträng. Delar vid meningsslut och radbrytningar,
    och ord för ord om en enskild mening är för lång.
    """
    budget = max(32, max_tokens - antal_tokens(rubrik) - 8)
    if antal_tokens(text) <= budget:
        return [f"{rubrik}\n{text}"]
    delar: list[str] = []
    for mening in (m for m in MENING.split(text) if m.strip()):
        if antal_tokens(mening) <= budget:
            delar.append(mening)
            continue
        ord_, bit = mening.split(), ""
        for w in ord_:
            kandidat = f"{bit} {w}".strip()
            if bit and antal_tokens(kandidat) > budget:
                delar.append(bit)
                bit = w
            else:
                bit = kandidat
        if bit:
            delar.append(bit)
    bitar, aktuell = [], ""
    for d in delar:
        kandidat = f"{aktuell} {d}".strip()
        if aktuell and antal_tokens(kandidat) > budget:
            bitar.append(aktuell)
            aktuell = d
        else:
            aktuell = kandidat
    if aktuell:
        bitar.append(aktuell)
    return [f"{rubrik}\n{b}" for b in bitar]


def kontext(row: sqlite3.Row) -> str:
    """Lagens namn, kapitel och rubrik, t.ex.
    'Bostadsrättslagen, 7 kap. Bostadsrättshavarens rättigheter och skyldigheter. Andrahandsupplåtelse, 10 §'."""
    delar = [row["kortnamn"]]
    if row["kapitel"]:
        delar.append(f"{row['kapitel']} kap. {row['kapitel_rubrik']}".strip())
    if row["rubrik"]:
        delar.append(row["rubrik"])
    return ", ".join(delar) + f", {row['paragraf']} §"


# --- Index -------------------------------------------------------------------------


def bygg_index(conn: sqlite3.Connection, key: str, utskrift=print) -> int:
    """Bygger (om) vektortabellen för modellen `key` från tabellen paragrafer."""
    m = modell(key)
    antal_tokens = m.antal_tokens
    prefix_tokens = antal_tokens(MODELLER[key].text_prefix) if MODELLER[key].text_prefix else 0
    max_tokens = m.max_seq_length - prefix_tokens - 2  # [CLS]/[SEP]

    rows = conn.execute(
        """SELECT p.*, k.kortnamn FROM paragrafer p JOIN kallor k ON k.sfs = p.sfs
           ORDER BY p.id"""
    ).fetchall()
    bitar: list[tuple[int, str, str]] = []
    for r in rows:
        for b in dela_text(" ".join(r["text"].split()), kontext(r), antal_tokens, max_tokens):
            bitar.append((r["id"], r["sfs"], b))

    dim = m.dim
    t = tabell(key)
    conn.executescript(META_SCHEMA)
    conn.execute(f"DROP TABLE IF EXISTS {t}")
    conn.execute(
        f"""CREATE VIRTUAL TABLE {t} USING vec0(
                embedding float[{dim}] distance_metric=cosine,
                sfs text,
                paragraf_id integer
            )"""
    )
    utskrift(f"  {MODELLER[key].namn}: {len(rows)} paragrafer → {len(bitar)} bitar …")
    batch = 256
    for i in range(0, len(bitar), batch):
        del_ = bitar[i : i + batch]
        vecs = koda(key, [b for _, _, b in del_])
        conn.executemany(
            f"INSERT INTO {t}(embedding, sfs, paragraf_id) VALUES (?, ?, ?)",
            [(v, sfs, pid) for (pid, sfs, _), v in zip(del_, vecs)],
        )
    conn.execute(
        "INSERT OR REPLACE INTO embeddingar VALUES (?, ?, ?, ?, ?)",
        (key, MODELLER[key].namn, dim, len(bitar),
         datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
    conn.commit()
    return len(bitar)


def har_index(conn: sqlite3.Connection, key: str) -> bool:
    try:
        return conn.execute("SELECT 1 FROM embeddingar WHERE modell = ?", (key,)).fetchone() is not None
    except sqlite3.OperationalError:  # tabellen embeddingar finns inte
        return False


def sok(
    conn: sqlite3.Connection, key: str, fraga: str, sfs: str | None = None, k: int = 50
) -> list[tuple[int, float]]:
    """Närmaste paragrafer till frågan: [(paragraf_id, cosinusavstånd)], bäst först.

    En paragraf med flera bitar räknas en gång, med sin bästa bit.
    """
    (q,) = koda(key, [fraga], fraga=True)
    filt, params = ("AND sfs = ?", [sfs]) if sfs else ("", [])
    rows = conn.execute(
        f"""SELECT paragraf_id, distance FROM {tabell(key)}
            WHERE embedding MATCH ? AND k = ? {filt}
            ORDER BY distance""",
        [q, k * 3, *params],
    ).fetchall()
    bast: dict[int, float] = {}
    for pid, dist in rows:
        if pid not in bast:
            bast[pid] = dist
    return list(bast.items())[:k]


def rrf(*rankningar: list[int], k: int = 60) -> list[int]:
    """Reciprocal rank fusion: slår ihop rangordnade listor av id:n."""
    poang: dict[int, float] = {}
    for lista in rankningar:
        for plats, pid in enumerate(lista):
            poang[pid] = poang.get(pid, 0.0) + 1.0 / (k + plats + 1)
    return sorted(poang, key=lambda p: -poang[p])


def main() -> None:
    """Bygger embeddings för en befintlig databas utan att hämta källorna igen.

    Kör:  uv run brf-mcp-embed [--modeller kblab,e5,bge-m3]
    """
    import argparse

    from . import db

    ap = argparse.ArgumentParser(description=main.__doc__.splitlines()[0])
    ap.add_argument("--modeller", default=vald_modell(),
                    help=f"Kommaseparerade modeller ({', '.join(MODELLER)}).")
    args = ap.parse_args()
    path = db.db_path()
    if not path.exists():
        sys.exit(f"Databasen saknas ({path}). Kör `uv run brf-mcp-ingest` först.")
    conn = db.connect(path)
    for key in (m.strip() for m in args.modeller.split(",") if m.strip()):
        if key not in MODELLER:
            ap.error(f"okänd modell '{key}'")
        n = bygg_index(conn, key)
        print(f"✓ Embeddings ({key}): {n} bitar")
    conn.close()
