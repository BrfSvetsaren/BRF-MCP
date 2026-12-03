"""Tolkar Boverkets föreskrifter (BFS) från PDF till paragrafer.

Underlaget är ett omtryck, alltså hela föreskriften i gällande lydelse. PDF-texten har
sidhuvuden ("BFS 2025:6 / OVK 5 / sidnummer"), fotnoter längst ned på sidorna
("1 Senaste lydelse BFS 2017:10."), paragrafnummer med upphöjda fotnotsiffror
("1 §1    Denna författning ..."), "Allmänt råd"-avsnitt och övergångsbestämmelser
i slutet följda av underskrifter.
"""

from __future__ import annotations

import io
import re

from .parse_sfs import Paragraf, SfsDocument, normalize_number

PAGE_BREAK = "\f"

PAR_RE = re.compile(r"^(\d+(?: ?[a-z])?) §(\d*)\s+(\S.*)$")
PAGE_HEADER_RE = re.compile(r"^(BFS \d{4}:\d+|[A-ZÅÄÖ]{2,8} \d+|\d{1,3})$")
FOOTNOTE_RE = re.compile(r"^\d{1,2} [A-ZÅÄÖ]")
TRANSITIONAL_RE = re.compile(r"^(?:1\. )?Denna författning\d* träder i kraft")
SIGNATURE_RE = re.compile(r"^På [A-ZÅÄÖ]\w+ vägnar")
AMENDED_BY_RE = re.compile(r"\(BFS (\d{4}):\s*(\d+)\)")
INTERVAL_RE = re.compile(r"^\d+ (år|månader)$")
ALLMANT_RAD = "Allmänt råd"


def pdf_to_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return PAGE_BREAK.join(page.extract_text() or "" for page in reader.pages)


def _clean_page(page: str) -> list[str]:
    lines = [line.rstrip() for line in page.split("\n")]
    # Sidhuvud: tomrader, "BFS 2025:6", "OVK 5", sidnummer.
    while lines and (not lines[0].strip() or PAGE_HEADER_RE.match(lines[0].strip())):
        lines.pop(0)
    # Fotnoter längst ned på sidan.
    while lines and (not lines[-1].strip() or FOOTNOTE_RE.match(lines[-1].strip())):
        lines.pop()
    return lines


def _sort_key(n: str) -> tuple[int, str]:
    num, _, letter = normalize_number(n).partition(" ")
    return int(num), letter


def _is_heading(line: str) -> bool:
    line = line.strip()
    return (
        0 < len(line) < 90
        and line[0].isupper()
        and line != ALLMANT_RAD
        and (line.endswith("m.m.") or not line.endswith((".", ",", ";", ":", ")")))
    )


def _reflow(lines: list[str]) -> str:
    """Sätt ihop PDF-rader till stycken; listpunkter, tabellrader och allmänna råd på egna rader."""
    out: list[str] = []
    force_new = True
    for raw in lines:
        line = " ".join(raw.split())
        if not line:
            continue
        if line == ALLMANT_RAD:
            out.append(f"{ALLMANT_RAD}:")
            force_new = True
            continue
        if INTERVAL_RE.match(line) and out:
            out[-1] += f" → {line}"
            force_new = True
            continue
        new = (
            force_new
            or re.match(r"^(–|-|\d+\.|Tabell \d)", line)
            or (out[-1].endswith((".", ":")) and line[0].isupper())
        )
        # Tabellrubriken ("Tabell 1 Besiktningsintervall för byggnader") står ensam.
        force_new = bool(re.match(r"^Tabell \d", line))
        if new:
            out.append(line)
        elif out[-1].endswith("-"):
            prev = out[-1]
            # "själv-\ndrag" -> "självdrag", men "FTX-\nventilation" och "kontors- och" behålls.
            if prev[-2:-1].islower() and line[0].islower() and not re.match(r"(och|eller|samt)\b", line):
                out[-1] = prev[:-1] + line
            else:
                out[-1] = prev + line
        else:
            out[-1] += " " + line
    return "\n".join(out)


def parse(text: str, titel: str = "") -> SfsDocument:
    lines: list[str] = []
    for page in text.split(PAGE_BREAK):
        lines.extend(_clean_page(page))

    doc = SfsDocument(titel=titel)

    # Övergångsbestämmelser och underskrifter sist.
    for i, line in enumerate(lines):
        if TRANSITIONAL_RE.match(line.strip()):
            tail = lines[i:]
            for j, t in enumerate(tail):
                if SIGNATURE_RE.match(t.strip()):
                    tail = tail[:j]
                    break
            trans = "\n".join(t.strip() for t in tail if t.strip())
            # Upphöjda fotnotsiffror: "författning9 träder" -> "författning träder".
            doc.overgangsbestammelser = re.sub(r"(?<=[a-zåäö])\d+(?= )", "", trans)
            lines = lines[:i]
            break

    # Försättsbladet (rubrik, bemyndigande, "dels att ...") hoppas över fram till 1 §.
    paragrafer: list[tuple[str, str, list[str]]] = []  # (paragraf, rubrik, rader)
    preamble: list[str] = []
    last_num: str | None = None

    for line in lines:
        pm = PAR_RE.match(line.strip())
        if pm:
            num = normalize_number(pm.group(1))
            first_ok = last_num is None and _sort_key(num) == (1, "")
            next_ok = last_num is not None and _sort_key(num) > _sort_key(last_num)
            if not (first_ok or next_ok):
                pm = None  # en hänvisning som råkar stå först på raden

        if not pm:
            (paragrafer[-1][2] if paragrafer else preamble).append(line)
            continue

        # Rubriken står på raden närmast före paragrafen, sist i föregående paragraf.
        prev = paragrafer[-1][2] if paragrafer else preamble
        while prev and not prev[-1].strip():
            prev.pop()
        if prev and _is_heading(prev[-1]):
            rubrik = " ".join(prev.pop().split())
        elif not paragrafer:
            rubrik = ""
        else:
            rubrik = paragrafer[-1][1]  # samma avsnitt som föregående paragraf
        last_num = num
        paragrafer.append((num, rubrik, [pm.group(3)]))

    for ordning, (num, rub, rader) in enumerate(paragrafer, start=1):
        text = _reflow(rader)
        # Senaste ändringen, inte den sist nämnda (allmänna råd kan vara äldre).
        amended = sorted({(int(y), int(n)) for y, n in AMENDED_BY_RE.findall(text)})
        doc.paragrafer.append(
            Paragraf(
                kapitel="",
                kapitel_rubrik="",
                paragraf=num,
                rubrik=rub,
                text=text,
                andrad_genom=f"BFS {amended[-1][0]}:{amended[-1][1]}" if amended else None,
                ordning=ordning,
            )
        )
    return doc
