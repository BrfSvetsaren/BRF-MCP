"""Startar servern via stdio och anropar verktygen som en riktig MCP-klient."""

import anyio
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

CALLS = [
    ("lista_kallor", {}),
    ("sok_regler", {"fraga": "andra hand samtycke", "lag": "brl", "max_traffar": 3}),
    ("hamta_paragraf", {"lag": "brl", "kapitel": "2", "paragraf": "3"}),
    ("sok_regler", {"fraga": "extra föreningsstämma", "max_traffar": 2}),
    ("innehallsforteckning", {"lag": "bostadsrättslagen"}),
    ("overgangsbestammelser", {"lag": "brl", "sfs_andring": "2026:1931"}),
    ("hamta_paragraf", {"lag": "okänd", "paragraf": "1"}),
    ("sok_regler", {"fraga": "funktionskontroll ventilationssystem besiktning", "max_traffar": 3}),
    ("hamta_paragraf", {"lag": "pbf", "kapitel": "5", "paragraf": "6"}),
    ("sok_regler", {"fraga": "energideklaration giltig tio år", "max_traffar": 2}),
    ("sok_regler", {"fraga": "hur länge gäller en energideklaration?", "max_traffar": 2}),
    ("sok_regler", {"fraga": "granne spelar hög musik på natten", "lag": "brl", "max_traffar": 2, "metod": "semantisk"}),
    ("sok_regler", {"fraga": "extra föreningsstämma", "metod": "fel"}),
    ("innehallsforteckning", {"lag": "energideklarationslagen"}),
    ("hamta_paragraf", {"lag": "energideklarationslagen", "paragraf": "4a"}),
    ("sok_regler", {"fraga": "inglasning balkong bygglov", "lag": "pbl", "max_traffar": 2}),
    ("sok_regler", {"fraga": "besiktningsintervall flerbostadshus FTX", "max_traffar": 2}),
    ("hamta_paragraf", {"lag": "ovk", "paragraf": "3"}),
    ("innehallsforteckning", {"lag": "BFS 2011:16"}),
]


async def main() -> None:
    params = StdioServerParameters(command="uv", args=["run", "brf-mcp"])
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        tools = await s.list_tools()
        print("Verktyg:", [t.name for t in tools.tools])
        for name, args in CALLS:
            res = await s.call_tool(name, args)
            text = "\n".join(c.text for c in res.content if hasattr(c, "text"))
            print(f"\n===== {name} {args} (fel={res.is_error})\n{text[:1500]}")


anyio.run(main)
