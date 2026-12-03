"""Register över källor som servern hämtar in.

Två slags källor:
- SfsSource: lagar och förordningar från Riksdagens öppna data (https://data.riksdagen.se),
  hämtade som ren text.
- BfsSource: Boverkets föreskrifter (BFS) från Boverkets rättsinformationsflöde
  (https://rinfo.boverket.se/index.atom), hämtade som PDF (senaste omtrycket).
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SfsSource:
    sfs: str  # t.ex. "1991:614"
    titel: str
    kortnamn: str
    alias: tuple[str, ...] = field(default_factory=tuple)
    # Bara dessa kapitel lagras (tomt = hela författningen). För stora balkar där
    # bara en del rör föreningar, t.ex. 12 kap. jordabalken (hyreslagen).
    kapitel: tuple[str, ...] = field(default_factory=tuple)

    @property
    def id(self) -> str:
        return self.sfs

    @property
    def dok_id(self) -> str:
        year, num = self.sfs.split(":")
        return f"sfs-{year}-{num}"

    @property
    def text_url(self) -> str:
        return f"https://data.riksdagen.se/dokument/{self.dok_id}.text"

    @property
    def lasbar_url(self) -> str:
        # Regeringskansliets rättsdatabas – den länk som visas för användaren.
        return f"https://rkrattsbaser.gov.se/sfst?bet={self.sfs}"


@dataclass(frozen=True)
class BfsSource:
    bfs: str  # grundförfattningens nummer, t.ex. "2011:16"
    titel: str
    kortnamn: str
    alias: tuple[str, ...] = field(default_factory=tuple)

    @property
    def id(self) -> str:
        return f"BFS {self.bfs}"

    @property
    def folder(self) -> str:
        """Mappnamnet i rinfo-flödets URL:er, t.ex. 'BFS2011-16'."""
        year, num = self.bfs.split(":")
        return f"BFS{year}-{num}"

    @property
    def rinfo_uri(self) -> str:
        return f"http://rinfo.lagrummet.se/publ/bfs/{self.bfs}"

    @property
    def lasbar_url(self) -> str:
        return f"https://forfattningssamling.boverket.se/detaljer/{self.folder}"


Source = SfsSource | BfsSource


SOURCES: list[Source] = [
    SfsSource(
        sfs="1991:614",
        titel="Bostadsrättslag (1991:614)",
        kortnamn="Bostadsrättslagen",
        alias=("brl", "bostadsrättslagen", "bostadsrattslagen", "bostadsrättslag"),
    ),
    SfsSource(
        sfs="2018:672",
        titel="Lag (2018:672) om ekonomiska föreningar",
        kortnamn="Lagen om ekonomiska föreningar",
        alias=("lef", "föreningslagen", "lagen om ekonomiska föreningar", "ekonomiska föreningar"),
    ),
    SfsSource(
        sfs="2010:900",
        titel="Plan- och bygglag (2010:900)",
        kortnamn="Plan- och bygglagen",
        alias=("pbl", "plan- och bygglag", "plan och bygglagen"),
    ),
    SfsSource(
        sfs="2011:338",
        titel="Plan- och byggförordning (2011:338)",
        kortnamn="Plan- och byggförordningen",
        alias=("pbf", "plan- och byggförordning", "plan och byggförordningen"),
    ),
    SfsSource(
        sfs="2006:985",
        titel="Lag (2006:985) om energideklaration för byggnader",
        kortnamn="Lagen om energideklaration för byggnader",
        alias=("energideklarationslagen", "lag om energideklaration", "energideklaration", "ledl"),
    ),
    SfsSource(
        sfs="2006:1592",
        titel="Förordning (2006:1592) om energideklaration för byggnader",
        kortnamn="Förordningen om energideklaration för byggnader",
        alias=("energideklarationsförordningen", "förordning om energideklaration", "fedl"),
    ),
    SfsSource(
        sfs="1991:630",
        titel="Bostadsrättsförordning (1991:630)",
        kortnamn="Bostadsrättsförordningen",
        alias=("brf-förordningen", "bostadsrättsförordning", "bostadsrattsforordningen"),
    ),
    SfsSource(
        sfs="1970:994",
        titel="Jordabalk (1970:994), 12 kap. Hyra",
        kortnamn="Jordabalken",
        alias=("hyreslagen", "jb", "jordabalken", "jordabalk", "12 kap. jordabalken"),
        kapitel=("12",),
    ),
    SfsSource(
        sfs="2003:778",
        titel="Lag (2003:778) om skydd mot olyckor",
        kortnamn="Lagen om skydd mot olyckor",
        alias=("lso", "lag om skydd mot olyckor", "brandskydd"),
    ),
    SfsSource(
        sfs="2003:789",
        titel="Förordning (2003:789) om skydd mot olyckor",
        kortnamn="Förordningen om skydd mot olyckor",
        alias=("fso", "förordning om skydd mot olyckor"),
    ),
    SfsSource(
        sfs="1998:808",
        titel="Miljöbalk (1998:808), 9 kap. Miljöfarlig verksamhet och hälsoskydd",
        kortnamn="Miljöbalken",
        alias=("mb", "miljöbalken", "miljöbalk", "miljobalken"),
        kapitel=("9",),
    ),
    SfsSource(
        sfs="1998:899",
        titel="Förordning (1998:899) om miljöfarlig verksamhet och hälsoskydd",
        kortnamn="Förordningen om miljöfarlig verksamhet och hälsoskydd",
        alias=("fmh", "hälsoskyddsförordningen", "förordning om miljöfarlig verksamhet och hälsoskydd"),
    ),
    SfsSource(
        sfs="1995:1554",
        titel="Årsredovisningslag (1995:1554)",
        kortnamn="Årsredovisningslagen",
        alias=("årl", "arl", "årsredovisningslagen", "årsredovisningslag"),
    ),
    SfsSource(
        sfs="1999:1078",
        titel="Bokföringslag (1999:1078)",
        kortnamn="Bokföringslagen",
        alias=("bfl", "bokföringslagen", "bokföringslag"),
    ),
    SfsSource(
        sfs="1999:1229",
        titel="Inkomstskattelag (1999:1229), 2 kap. Definitioner och förklaringar",
        kortnamn="Inkomstskattelagen",
        alias=("il", "inkomstskattelagen", "inkomstskattelag", "privatbostadsföretag"),
        kapitel=("2",),
    ),
    SfsSource(
        sfs="2018:1200",
        titel="Kamerabevakningslag (2018:1200)",
        kortnamn="Kamerabevakningslagen",
        alias=("kamerabevakningslagen", "kamerabevakningslag", "kamerabevakning"),
    ),
    SfsSource(
        sfs="2018:218",
        titel="Lag (2018:218) med kompletterande bestämmelser till EU:s dataskyddsförordning",
        kortnamn="Dataskyddslagen",
        alias=("dataskyddslagen", "gdpr", "dataskydd"),
    ),
    SfsSource(
        sfs="1973:1149",
        titel="Anläggningslag (1973:1149)",
        kortnamn="Anläggningslagen",
        alias=("al", "anläggningslagen", "anläggningslag", "gemensamhetsanläggning"),
    ),
    SfsSource(
        sfs="1973:1150",
        titel="Lag (1973:1150) om förvaltning av samfälligheter",
        kortnamn="Samfällighetslagen",
        alias=("sfl", "samfällighetslagen", "lag om förvaltning av samfälligheter", "samfällighet"),
    ),
    SfsSource(
        sfs="2006:378",
        titel="Lag (2006:378) om lägenhetsregister",
        kortnamn="Lagen om lägenhetsregister",
        alias=("lägenhetsregister", "lagen om lägenhetsregister", "lägenhetsnummer"),
    ),
    SfsSource(
        sfs="2008:567",
        titel="Diskrimineringslag (2008:567)",
        kortnamn="Diskrimineringslagen",
        alias=("dl", "diskrimineringslagen", "diskrimineringslag"),
    ),
    SfsSource(
        sfs="1977:1160",
        titel="Arbetsmiljölag (1977:1160), 3 kap. Allmänna skyldigheter",
        kortnamn="Arbetsmiljölagen",
        alias=("aml", "arbetsmiljölagen", "arbetsmiljölag", "byggherreansvar"),
        kapitel=("3",),
    ),
    BfsSource(
        bfs="2011:16",
        titel=(
            "Boverkets föreskrifter och allmänna råd (BFS 2011:16) om funktionskontroll av "
            "ventilationssystem och certifiering av sakkunniga funktionskontrollanter"
        ),
        kortnamn="Boverkets föreskrifter om funktionskontroll av ventilationssystem",
        alias=("ovk", "bfs 2011:16", "2011:16", "ovk-föreskrifterna", "boverkets ovk-föreskrifter"),
    ),
]


def resolve_source(ref: str) -> Source | None:
    """Hitta en källa från beteckning, kortnamn eller alias (skiftlägesokänsligt)."""
    key = " ".join(ref.strip().lower().split())
    for s in SOURCES:
        if key in (s.id.lower(), s.kortnamn.lower(), s.titel.lower(), *s.alias):
            return s
    return None
