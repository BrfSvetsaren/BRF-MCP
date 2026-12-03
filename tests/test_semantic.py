from brf_mcp.semantic import dela_text, rrf


def ord_raknare(s: str) -> int:
    """Räknar ord i stället för token, så att testet inte behöver ladda en modell."""
    return len(s.split())


def test_kort_text_blir_en_bit_med_rubrik():
    assert dela_text("Kort text.", "Lag, 1 §", ord_raknare, 100) == ["Lag, 1 §\nKort text."]


def test_lang_text_delas_vid_meningar_och_varje_bit_far_rubrik():
    text = " ".join(f"Mening nummer {i} är här." for i in range(30))  # 150 ord
    bitar = dela_text(text, "Lag, 2 §", ord_raknare, 50)
    assert len(bitar) > 1
    assert all(b.startswith("Lag, 2 §\n") for b in bitar)
    assert all(ord_raknare(b) <= 50 for b in bitar)
    # Ingen text försvinner och meningar hålls ihop.
    assert " ".join(b.split("\n", 1)[1] for b in bitar) == text


def test_enskild_for_lang_mening_delas_ord_for_ord():
    text = " ".join(["ord"] * 200)
    bitar = dela_text(text, "R", ord_raknare, 60)
    assert all(ord_raknare(b) <= 60 for b in bitar)
    assert sum(ord_raknare(b) - 1 for b in bitar) == 200


def test_rrf_belonar_traffar_i_bada_listorna():
    assert rrf([1, 2, 3], [3, 4, 1])[:2] == [1, 3]
    assert rrf([], [7, 8]) == [7, 8]
