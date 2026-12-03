from datetime import date

from brf_mcp.ingest import BfsVersion, choose_base
from brf_mcp.parse_bfs import PAGE_BREAK, parse
from brf_mcp.sources import resolve_source

PAGE1 = """ 
Boverkets författningssamling 
BFS 2025:6 
OVK 5 
 
1 
Boverkets föreskrifter om ändring; 
Omtryck 
Boverket föreskriver med stöd av 10 kap. 23 § plan- och byggförordningen 
dels att 1 och 3 §§ ska ha följande lydelse. 
Inledning 
1 §1    Denna författning innehåller föreskrifter om själv-
drag och FTX-
ventilation. (BFS 2025:6). 
Undantag från funktionskontroll 
2 §    Kravet gäller inte en- och tvåbostadshus. (BFS 2017:10). 
Allmänt råd 
Storkök bör betraktas som industribyggnader. (BFS 2012:6). 
 
1 Senaste lydelse BFS 2017:10. 
"""

PAGE2 = """BFS 2025:6 
OVK 5 
 
2 
Intervaller för återkommande besiktning 
 
3 §    Återkommande besiktning ska utföras med de intervall som anges i tabell 1. 
Tabell 1 Besiktningsintervall för byggnader 
 Flerbostadshus med FT- och FTX-ventilation. 
3 år 
 Flerbostadshus med F-, FX- och S-ventilation. 
6 år 
 (BFS 2025:6).  
Krav på kunskap om författningar m.m. 
 
4 §    Se 3 § och 
2 § andra stycket. (BFS 2025:6). 
                       
1. Denna författning9 träder i kraft den 2 maj 2011. 
Denna författning träder i kraft den 1 juli 2025. 
På Boverkets vägnar 
ANDERS EXEMPEL 
9 BFS 2011:16. 
"""


def test_parse_bfs():
    doc = parse(PAGE1 + PAGE_BREAK + PAGE2, titel="OVK")
    ps = doc.paragrafer
    assert [(p.paragraf, p.rubrik) for p in ps] == [
        ("1", "Inledning"),
        ("2", "Undantag från funktionskontroll"),
        ("3", "Intervaller för återkommande besiktning"),
        ("4", "Krav på kunskap om författningar m.m."),
    ]
    # Avstavning, sidhuvuden och fotnoter
    assert ps[0].text == "Denna författning innehåller föreskrifter om självdrag och FTX-ventilation. (BFS 2025:6)."
    # Allmänt råd behålls och senaste ändringen vinner över den sist nämnda
    assert "Allmänt råd:\nStorkök" in ps[1].text
    assert ps[1].andrad_genom == "BFS 2017:10"
    assert "Senaste lydelse" not in ps[1].text
    # Tabellens intervall
    assert "FTX-ventilation. → 3 år" in ps[2].text
    assert "S-ventilation. → 6 år" in ps[2].text
    # "2 § andra stycket" i löptext är ingen ny paragraf
    assert "2 § andra stycket" in ps[3].text
    assert doc.overgangsbestammelser.startswith("1. Denna författning träder i kraft den 2 maj 2011.")
    assert "vägnar" not in doc.overgangsbestammelser


def _v(id_, ikraft, omtryck=False):
    src = resolve_source("ovk")
    return BfsVersion(
        id=f"BFS {id_}",
        uri=f"http://rinfo.lagrummet.se/publ/bfs/{id_}",
        pdf_url=f"https://example.invalid/{id_}.pdf",
        pdf_md5=None,
        ikraft=ikraft,
        omtryck_av=src.rinfo_uri if omtryck else None,
    )


def test_choose_base():
    src = resolve_source("ovk")
    versions = [
        _v("2011:16", "2011-05-02"),
        _v("2017:10", "2018-02-01", omtryck=True),
        _v("2023:4", "2023-07-01"),
        _v("2025:6", "2025-07-01", omtryck=True),
        _v("2026:9", "2027-01-01"),
    ]
    bas, senare = choose_base(versions, src, date(2026, 12, 3))
    assert bas.id == "BFS 2025:6"
    assert [v.id for v in senare] == ["BFS 2026:9"]
    # Före 2025 års omtryck: 2017 års omtryck är basen och 2023:4 är inte inarbetad.
    bas, senare = choose_base(versions, src, date(2024, 1, 1))
    assert bas.id == "BFS 2017:10"
    assert [v.id for v in senare][:1] == ["BFS 2023:4"]
