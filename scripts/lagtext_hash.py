"""Skriver ut lagtexternas SHA-256 för databasen (se db.lagtext_hash).

    uv run python scripts/lagtext_hash.py          # data/brf.db eller BRF_MCP_DB

Docker-workflowen jämför den med etiketten på den publicerade imagen och bygger bara
en ny image när lagtexterna har ändrats.
"""

import sys

from brf_mcp import db

path = db.db_path()
if not path.exists():
    sys.exit(f"Databasen saknas ({path}). Kör `uv run brf-mcp-ingest` först.")
print(db.lagtext_hash(db.connect(path)))
