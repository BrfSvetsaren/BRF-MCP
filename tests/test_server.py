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


def test_lagtext_hash_bryr_sig_inte_om_hamtdatum(tmp_path):
    c = db.connect(tmp_path / "brf.db")
    c.execute(
        "INSERT INTO kallor (sfs, typ, titel, kortnamn, url, hamtad) "
        "VALUES ('1991:614', 'SFS', 'Bostadsrättslag', 'brl', 'u', '2026-12-01')"
    )
    c.execute(
        "INSERT INTO paragrafer (sfs, kapitel, kapitel_rubrik, paragraf, rubrik, text, ordning) "
        "VALUES ('1991:614', '1', '', '1', '', 'Text.', 1)"
    )
    fore = db.lagtext_hash(c)
    c.execute("UPDATE kallor SET hamtad = '2026-12-08'")
    assert db.lagtext_hash(c) == fore
    c.execute("UPDATE paragrafer SET text = 'Ändrad text.'")
    assert db.lagtext_hash(c) != fore
