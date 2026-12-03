"""Mäter hur väl sökningen hittar rätt paragraf för verkliga styrelsefrågor.

Kör:  uv run python scripts/eval_search.py
      uv run python scripts/eval_search.py --modeller kblab,e5,bge-m3 --detaljer

Frågorna och de förväntade paragraferna finns i eval/fragor.json. En fråga räknas som
träffad om någon av de förväntade paragraferna finns bland de k första träffarna.
Saknas embeddings för en modell byggs de först (sparas i databasen).

Frågorna är av två typer: "fråga" (vardagligt språk, som en styrelseledamot skulle
skriva) och "sökord" (lagens egna termer). Resultaten redovisas per typ.

Mått:  träff@1, träff@5, träff@10 (andel frågor) och MRR@10 (medelvärde av 1/plats).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from brf_mcp import semantic, server

FRAGOR = Path(__file__).resolve().parents[1] / "eval" / "fragor.json"


def nycklar(ids: list[int]) -> list[tuple[str, str, str]]:
    """Paragrafer i rangordning; flera lydelser av samma paragraf räknas en gång."""
    ut: list[tuple[str, str, str]] = []
    for i in ids:
        r = server.conn().execute(
            "SELECT sfs, kapitel, paragraf FROM paragrafer WHERE id = ?", (i,)
        ).fetchone()
        k = (r["sfs"], r["kapitel"], r["paragraf"])
        if k not in ut:
            ut.append(k)
    return ut


def plats(fraga: dict, metod: str) -> tuple[int | None, list]:
    ids, _ = server.sok(fraga["fraga"], fraga.get("lag"), 25, metod)
    traffar = nycklar(ids)
    forv = {tuple(f) for f in fraga["forvantat"]}
    for n, k in enumerate(traffar[:10], 1):
        if k in forv:
            return n, traffar
    return None, traffar


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--modeller", default=semantic.vald_modell())
    ap.add_argument("--detaljer", action="store_true", help="Visa varje fråga")
    args = ap.parse_args()
    fragor = json.loads(FRAGOR.read_text(encoding="utf-8"))

    for f in fragor:  # fånga felskrivna förväntningar innan vi mäter
        for sfs, kap, par in f["forvantat"]:
            if not server.conn().execute(
                "SELECT 1 FROM paragrafer WHERE sfs=? AND kapitel=? AND paragraf=?", (sfs, kap, par)
            ).fetchone():
                raise SystemExit(f"Förväntad paragraf finns inte: {sfs} {kap} {par} ({f['fraga']})")

    korningar = [("fulltext", None)]
    for m in (m.strip() for m in args.modeller.split(",") if m.strip()):
        if not semantic.har_index(server.conn(), m):
            print(f"Bygger embeddings för {m} …")
            semantic.bygg_index(server.conn(), m)
        korningar += [("semantisk", m), ("hybrid", m)]

    resultat = {}
    for metod, m in korningar:
        if m:
            os.environ["BRF_MCP_EMBED_MODEL"] = m
        namn = metod if not m else f"{metod} ({m})"
        resultat[namn] = [(f, *plats(f, metod)) for f in fragor]

    for typ in sorted({f.get("typ", "fråga") for f in fragor}):
        urval = {namn: [r for r in rader if r[0].get("typ", "fråga") == typ]
                 for namn, rader in resultat.items()}
        n = len(next(iter(urval.values())))
        print(f"\n{typ.upper()}: {n} st")
        print(f"{'metod':<22}{'träff@1':>9}{'träff@5':>9}{'träff@10':>10}{'MRR@10':>9}")
        for namn, rader in urval.items():
            platser = [p for _, p, _ in rader]
            t = lambda k: sum(1 for p in platser if p and p <= k) / n  # noqa: E731
            mrr = sum(1 / p for p in platser if p) / n
            print(f"{namn:<22}{t(1):>9.0%}{t(5):>9.0%}{t(10):>10.0%}{mrr:>9.2f}")
            if args.detaljer:
                for f, p, traffar in rader:
                    topp = "; ".join(f"{s} {k + ' kap. ' if k else ''}{par} §" for s, k, par in traffar[:3])
                    print(f"    {'–' if p is None else p:>2}  {f['fraga'][:60]:<60}  [{topp}]")


if __name__ == "__main__":
    main()
