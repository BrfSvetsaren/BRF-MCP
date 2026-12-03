"""Tolkar SFS-text från Riksdagens öppna data till kapitel och paragrafer.

Textformatet ser ut så här:

    Bostadsrättslag (1991:614)

    SFS nr:     1991:614
    Ändrad:     t.o.m. SFS 2026:1931
    ...

    1 kap. Inledande bestämmelser

    Grundregler om bostadsrättsföreningar och bostadsrätt

    1 § En bostadsrättsförening är ...

    3 § /Upphör att gälla U:2027-01-01/
    ...
    3 § /Träder i kraft I:2027-01-01/
    ...

    Övergångsbestämmelser
    ...
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .db import giltighet

CHAPTER_RE = re.compile(r"^(\d+ ?[a-z]?) kap\. ([A-ZÅÄÖ].*?)\s*$")
PARAGRAPH_RE = re.compile(r"^(\d+ ?[a-z]?) §\s*(.*)$")
# "/Träder i kraft I:2027-01-01/", "/Upphör att gälla U:2027-01-01 genom förordning (2026:1265)./",
# "/Ny beteckning 7 kap. 9 c § U:2027-01-01/"
PAR_VALIDITY_RE = re.compile(r"^/([^/]*?) ([IU]):\s*([^/]+)/\s*(.*)$", re.S)
# "/Rubriken upphör att gälla U:2027-01-01/", "/Kapitlet träder i kraft I:den dag som .../"
HEADER_MARKER_RE = re.compile(r"^/(Rubriken|Kapitlet) [^/]*? ([IU]):\s*([^/]+)/\s*$")
AMENDED_BY_RE = re.compile(r"(?:Lag|Förordning) \((\d{4}:\d+)\)\.?\s*$")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
HEADER_FIELD_RE = re.compile(r"^([A-ZÅÄÖa-zåäö/ ]+):\s*(.*)$")
TRANSITIONAL = "Övergångsbestämmelser"
# Förkortningar som en mellanrubrik får sluta med ("Varor, tjänster och bostäder m.m.").
HEADING_ABBREV = (" m.m.", " m.fl.", " o.d.", " o.s.v.", " etc.")
# Kvarlämnade nummer för paragrafer som inte längre finns:
# "16 § Har upphävts genom lag (1999:1112).", "24 a § Ny beteckning 26 a § genom förordning (2008:690)."
STUB_RE = re.compile(r"^(Har upphävts|Upphävd|Ny beteckning\b[^\n]*\bgenom)\b[^\n]*$", re.I)
DEHYPHEN_RE = re.compile(r"([a-zåäö])-[ \t]*\n[ \t]*(?!(?:och|eller|samt)\b)([a-zåäö])")


@dataclass
class Paragraf:
    kapitel: str  # "1", "9 a" eller "" om lagen saknar kapitel
    kapitel_rubrik: str
    paragraf: str  # "3", "3 a"
    rubrik: str  # närmast föregående mellanrubrik
    text: str
    ikraft: str | None = None  # datum eller fritext, t.ex. "den dag som regeringen bestämmer"
    upphor: str | None = None
    andrad_genom: str | None = None  # senaste ändrings-SFS, t.ex. "2018:715"
    ordning: int = 0


@dataclass
class SfsDocument:
    titel: str
    metadata: dict[str, str] = field(default_factory=dict)
    paragrafer: list[Paragraf] = field(default_factory=list)
    overgangsbestammelser: str = ""


def normalize_number(n: str) -> str:
    """'3a' -> '3 a', ' 12 ' -> '12'."""
    m = re.fullmatch(r"\s*(\d+)\s*([a-zA-Z]?)\s*", n)
    if not m:
        return n.strip()
    num, letter = m.groups()
    return f"{num} {letter.lower()}" if letter else num


def _sort_key(n: str) -> tuple[int, str]:
    num, _, letter = normalize_number(n).partition(" ")
    return int(num), letter


def _blocks(lines: list[str]) -> list[list[str]]:
    """Dela upp rader i block avgränsade av tomma rader."""
    blocks: list[list[str]] = []
    cur: list[str] = []
    for line in lines:
        if line.strip():
            cur.append(line.rstrip())
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    return blocks


def _when(raw: str) -> str:
    """'2027-01-01 genom förordning (2026:1265).' -> '2027-01-01'."""
    raw = raw.strip()
    m = DATE_RE.match(raw)
    return m.group(0) if m else raw.rstrip(".")


def _joined(block: list[str]) -> str:
    return " ".join(line.strip() for line in block)


def _is_heading(block: list[str]) -> bool:
    """Mellanrubriker är korta, börjar med versal och saknar avslutande skiljetecken.

    De kan vara radbrutna över två rader.
    """
    if not block or len(block) > 2:
        return False
    line = _joined(block)
    return (
        len(line) < 150
        and line[0].isupper()
        and (not line.endswith((".", ",", ";", ":")) or line.endswith(HEADING_ABBREV))
        and not PARAGRAPH_RE.match(line)
        and not CHAPTER_RE.match(line)
    )


def _starts_paragraph(rest: str) -> bool:
    """Paragraftext börjar med versal, siffra eller en giltighetsmarkering."""
    rest = rest.lstrip()
    return not rest or not rest[0].isalpha() or rest[0].isupper() or bool(STUB_RE.match(rest))


def parse(text: str) -> SfsDocument:
    lines = text.replace("\r\n", "\n").split("\n")
    titel = lines[0].strip()
    doc = SfsDocument(titel=titel)

    # Metadata fram till första tomma rad efter titeln och fältblocket.
    i = 1
    while i < len(lines) and not lines[i].strip():
        i += 1
    while i < len(lines) and lines[i].strip():
        m = HEADER_FIELD_RE.match(lines[i].strip())
        if m:
            doc.metadata[m.group(1).strip()] = m.group(2).strip()
        i += 1

    body = lines[i:]
    # Skilj av övergångsbestämmelser.
    for j, line in enumerate(body):
        if line.strip() == TRANSITIONAL:
            doc.overgangsbestammelser = "\n".join(body[j + 1 :]).strip()
            body = body[:j]
            break

    kapitel, kapitel_rubrik, rubrik = "", "", ""
    current: Paragraf | None = None
    ordning = 0

    def finish() -> None:
        nonlocal current
        if current is None:
            return
        # Sammanfoga avstavningar ("an-\nledning") och hårda radbrytningar inom ett stycke.
        # "bostads- eller närmiljön" ska däremot behålla bindestrecket.
        text = DEHYPHEN_RE.sub(r"\1\2", current.text.strip())
        stycken = [" ".join(s.split()) for s in text.split("\n\n")]
        current.text = "\n\n".join(s for s in stycken if s)
        m = AMENDED_BY_RE.search(current.text)
        if m:
            current.andrad_genom = m.group(1)
        if not STUB_RE.match(current.text):
            doc.paragrafer.append(current)
        current = None

    kapitel_ikraft: str | None = None
    # En rad som ser ut som en mellanrubrik bekräftas först när nästa block
    # är en ny paragraf; annars var den en del av paragraftexten.
    pending_heading: str | None = None

    for block in _blocks(body):
        # Giltighetsmarkering för en rubrik eller ett kapitel står på raden ovanför.
        marker_active, marker = True, None
        mm = HEADER_MARKER_RE.match(block[0].strip())
        if mm:
            what, iu, when = mm.group(1), mm.group(2), _when(mm.group(3))
            marker = (what, iu, when)
            marker_active = giltighet(
                when if iu == "I" else None, when if iu == "U" else None
            ) == "gällande"
            block = block[1:]
            if not block:
                continue

        first = block[0].strip()
        joined = _joined(block)
        pm = PARAGRAPH_RE.match(first)
        if pm and not _starts_paragraph(pm.group(2)):
            # "3 a § om väsentlighet," – en hänvisning i en uppräkning, inte en ny paragraf.
            pm = None
        is_par = pm is not None
        if pending_heading is not None:
            if is_par or _is_heading(block) or mm:
                rubrik = pending_heading
            elif current is not None:
                current.text += "\n\n" + pending_heading
            pending_heading = None

        cm = CHAPTER_RE.match(joined) if len(block) <= 2 else None
        # Kapitelnumret ska inte gå bakåt (skyddar mot rader som
        # "16 kap. Lag (2022:1648)." i löptext).
        if cm and not AMENDED_BY_RE.search(joined):
            new_kap = normalize_number(cm.group(1))
            if not kapitel or _sort_key(new_kap) >= _sort_key(kapitel):
                titel_kap = cm.group(2).strip()
                if new_kap != kapitel:
                    finish()
                    kapitel, kapitel_rubrik, rubrik = new_kap, titel_kap, ""
                    kapitel_ikraft = (
                        marker[2] if marker and marker[0] == "Kapitlet" and marker[1] == "I" else None
                    )
                elif marker_active:
                    # Samma kapitel med en annan lydelse av rubriken: behåll den gällande.
                    kapitel_rubrik = titel_kap
                continue

        if pm:
            finish()
            ordning += 1
            rest = pm.group(2)
            ikraft, upphor, note = kapitel_ikraft, None, ""
            vm = PAR_VALIDITY_RE.match(rest)
            if vm:
                label, iu, when, rest = vm.groups()
                if iu == "I":
                    ikraft = _when(when)
                else:
                    upphor = _when(when)
                if label.startswith("Ny beteckning"):
                    note = f"[Paragrafen får {label[0].lower() + label[1:]} från {upphor}.]"
            body_lines = ([rest] if rest.strip() else []) + block[1:]
            current = Paragraf(
                kapitel=kapitel,
                kapitel_rubrik=kapitel_rubrik,
                paragraf=normalize_number(pm.group(1)),
                rubrik=rubrik,
                text="\n".join(body_lines) + (f"\n\n{note}" if note else ""),
                ikraft=ikraft,
                upphor=upphor,
                ordning=ordning,
            )
            continue

        if _is_heading(block):
            if marker_active:
                pending_heading = joined
            continue

        if current is not None:
            current.text += "\n\n" + "\n".join(block)

    finish()
    return doc
