import threading

from brf_mcp import db, server


def test_anslutningen_fungerar_i_flera_tradar(tmp_path, monkeypatch):
    """MCP kör verktygen i olika arbetstrådar; varje tråd ska kunna läsa databasen."""
    path = tmp_path / "brf.db"
    db.connect(path).close()
    monkeypatch.setenv("BRF_MCP_DB", str(path))
    monkeypatch.setattr(server, "_lokal", threading.local())

    server.conn().execute("SELECT count(*) FROM kallor").fetchone()
    fel: list[Exception] = []

    def las():
        try:
            server.conn().execute("SELECT count(*) FROM kallor").fetchone()
        except Exception as e:
            fel.append(e)

    t = threading.Thread(target=las)
    t.start()
    t.join()
    assert fel == []
