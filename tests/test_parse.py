from datetime import date

from brf_mcp.db import fts_query, giltighet
from brf_mcp.parse_sfs import normalize_number, parse
from brf_mcp.sources import resolve_source

SAMPLE = """Bostadsrättslag (1991:614)

SFS nr:     1991:614
Ändrad:     t.o.m. SFS 2026:1931
Källa: Regeringskansliet / Lagrummet


1 kap. Inledande bestämmelser

Grundregler

1 § En bostadsrättsförening är en ekonomisk
förening. Föreningen har ingen befogad an-
ledning att vägra.

Andra stycket med bostads-
eller närmiljön. Lag (2018:715).

2 § /Upphör att gälla U:2027-01-01/
Gammal lydelse.

2 § /Träder i kraft I:2027-01-01/
Ny lydelse. Lag (2026:1931).

2 kap. Föreningens medlemmar m.m.

1 § Se 16 kap.

16 kap. Lag (2022:1648).

Övergångsbestämmelser

2026:1931

1. Denna lag träder i kraft den 1 januari 2027.
"""


def test_parse_structure():
    doc = parse(SAMPLE)
    assert doc.titel == "Bostadsrättslag (1991:614)"
    assert doc.metadata["Ändrad"] == "t.o.m. SFS 2026:1931"
    keys = [(p.kapitel, p.paragraf) for p in doc.paragrafer]
    assert keys == [("1", "1"), ("1", "2"), ("1", "2"), ("2", "1")]
    assert doc.overgangsbestammelser.startswith("2026:1931")


def test_paragraph_text_and_metadata():
    p1 = parse(SAMPLE).paragrafer[0]
    assert p1.rubrik == "Grundregler"
    assert p1.kapitel_rubrik == "Inledande bestämmelser"
    assert "ekonomisk förening" in p1.text
    assert "befogad anledning" in p1.text
    assert "bostads- eller närmiljön" in p1.text
    assert p1.text.count("\n\n") == 1
    assert p1.andrad_genom == "2018:715"


def test_versions():
    old, new = parse(SAMPLE).paragrafer[1:3]
    assert old.upphor == "2027-01-01" and old.ikraft is None
    assert new.ikraft == "2027-01-01" and new.text.startswith("Ny lydelse")


def test_backwards_chapter_reference_is_not_a_chapter():
    last = parse(SAMPLE).paragrafer[-1]
    assert last.kapitel == "2"
    assert "16 kap. Lag (2022:1648)." in last.text


def test_giltighet():
    d = date(2026, 12, 3)
    assert giltighet(None, None, d) == "gällande"
    assert giltighet(None, "2027-01-01", d) == "gällande"
    assert giltighet("2027-01-01", None, d) == "kommande"
    assert giltighet(None, "2026-01-01", d) == "upphävd"
    assert giltighet("den dag som regeringen bestämmer", None, d) == "kommande"
    assert giltighet("2027-01-01", None, date(2027, 1, 1)) == "gällande"


def test_helpers():
    assert normalize_number("3a") == "3 a"
    assert normalize_number(" 12 ") == "12"
    assert fts_query('andra "hand"; DROP') == '"andra"* AND "hand"* AND "drop"*'
    assert fts_query("?") is None
    assert resolve_source("BRL").sfs == "1991:614"
    assert resolve_source("2018:672").kortnamn.startswith("Lagen")
    assert resolve_source("okänd") is None


FORORDNING = """Plan- och byggförordning (2011:338)

SFS nr:     2011:338
Ändrad:     t.o.m. SFS 2026:1722


6 kap. Anmälan

1 § Text i kapitel sex. Förordning (2025:979).

/Rubriken upphör att gälla U:2000-01-01/
7 kap. Gammal rubrik som är
radbruten

/Rubriken träder i kraft I:2000-01-01/
7 kap. Ny rubrik som är
radbruten

/Rubriken upphör att gälla U:2999-01-01/
Kontrollplan

1 § /Upphör att gälla U:2999-01-01 genom förordning (2026:1265)./
Om en ombyggnad ska genomföras.

/Rubriken träder i kraft I:2999-01-01/
Framtida rubrik

2 § /Ny beteckning 7 kap. 9 c § U:2999-01-01/
Flyttas sedan.

/Kapitlet träder i kraft I:den dag som regeringen bestämmer/
8 kap. Framtida kapitel

1 § Ny regel.
"""


def test_header_markers_and_wrapped_chapter_titles():
    ps = parse(FORORDNING).paragrafer
    assert [(p.kapitel, p.paragraf) for p in ps] == [("6", "1"), ("7", "1"), ("7", "2"), ("8", "1")]
    assert ps[0].andrad_genom == "2025:979"
    # Rubriken som trädde i kraft 2000 gäller; den som upphörde då gör det inte.
    assert ps[1].kapitel_rubrik == "Ny rubrik som är radbruten"
    # Mellanrubriken som ännu inte trätt i kraft används inte.
    assert ps[1].rubrik == ps[2].rubrik == "Kontrollplan"


def test_paragraph_markers():
    ps = parse(FORORDNING).paragrafer
    assert ps[1].upphor == "2999-01-01"  # datumet utan "genom förordning ..."
    assert ps[2].upphor == "2999-01-01"
    assert "ny beteckning 7 kap. 9 c §" in ps[2].text
    assert ps[3].ikraft == "den dag som regeringen bestämmer"  # ärvt från kapitlet
    assert ps[3].kapitel_rubrik == "Framtida kapitel"


def test_law_without_chapters():
    text = "Lag (2006:985) om energideklaration\n\nSFS nr:     2006:985\n\n\nRubrik\n\n1 § A.\n\n2 § B.\n"
    ps = parse(text).paragrafer
    assert [(p.kapitel, p.paragraf, p.rubrik) for p in ps] == [("", "1", "Rubrik"), ("", "2", "Rubrik")]


def test_heading_ending_with_abbreviation():
    text = (
        "Diskrimineringslag (2008:567)\n\nSFS nr:     2008:567\n\n\n"
        "Medlemskap i vissa organisationer\n\n11 § A.\n\n"
        "Varor, tjänster och bostäder m.m.\n\n12 § B.\n"
    )
    ps = parse(text).paragrafer
    assert [(p.paragraf, p.rubrik, p.text) for p in ps] == [
        ("11", "Medlemskap i vissa organisationer", "A."),
        ("12", "Varor, tjänster och bostäder m.m.", "B."),
    ]


def test_repealed_stubs_are_skipped():
    text = (
        "Lag (1995:1554)\n\nSFS nr:     1995:1554\n\n\n"
        "15 § A.\n\n16 § Har upphävts genom lag (1999:1112).\n\n"
        "22 § har upphävts genom lag (1992:505).\n\n"
        "24 a § Ny beteckning 26 a § genom förordning (2008:690).\n\n"
        "24 a § B.\n"
    )
    ps = parse(text).paragrafer
    assert [(p.paragraf, p.text) for p in ps] == [("15", "A."), ("24 a", "B.")]


def test_paragraph_references_in_lists_are_not_paragraphs():
    text = (
        "Lag (1995:1554)\n\nSFS nr:     1995:1554\n\n\n"
        "7 § För koncernredovisningen tillämpas följande bestämmelser i\n2 kap.:\n\n"
        "3 a § om väsentlighet,\n\n4 § om form m.m., och\n\n5 § om valuta.\n\n"
        "8 § Nästa.\n"
    )
    ps = parse(text).paragrafer
    assert [p.paragraf for p in ps] == ["7", "8"]
    assert "3 a § om väsentlighet," in ps[0].text and "5 § om valuta." in ps[0].text
