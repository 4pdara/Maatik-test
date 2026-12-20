from maatik_engine import fix_gates as fg


def test_big_change_and_numbers():
    assert fg.big_change("חזרכריות", "החרם והבורסקי")
    assert not fg.big_change("דעיל", "לעיל")
    assert not fg.big_change("שלוםעליכם", "שלום עליכם")  # only a space
    assert fg.number_like('סי"ג') and fg.number_like('י"א') and fg.number_like("ס'")
    assert fg.number_like('תר"ט') and not fg.number_like('עכת"ד')
    assert fg.touches_number('י"א', 'י"ב') and not fg.touches_number('י"א', "י״א")


def test_dictionary_and_kinds():
    vocab = fg.vocabulary(["לעיל אמר", "שהיתה"])
    assert fg.dictionary_brake("לעיל", "לדור", vocab)
    assert not fg.dictionary_brake("דעיל", "לעיל", vocab)
    judged = [{"kind": "word", "verdict": "harmful"}] * 3 + [{"kind": "word", "verdict": "right"}] * 3 + \
             [{"kind": "letter", "verdict": "right"}] * 9 + [{"kind": "letter", "verdict": "harmful"}]
    assert fg.kinds_off(judged) == ["word"]


def test_threshold_and_gates():
    pts = [(0.5, "right")] * 6 + [(0.99, "harmful")] * 4 + [(0.99, "right")] * 2
    assert fg.threshold_from(pts) == 0.99
    assert fg.threshold_from([(0.9, "harmful")] * 6) is None  # stops everything: no gate
    g = fg.Gates(sure_at=0.99, word_conf={"l1": [0.5, 0.995]})
    keep, held = g.split([{"line_id": "l1", "from": "אמד", "to": "אמר", "kind": "letter"},
                          {"line_id": "l1", "from": "דעיל", "to": "לעיל", "kind": "letter"}], {"l1": "דעיל אמד"})
    assert [h["gate"] for h in held] == ["engine_sure"] and keep[0]["from"] == "דעיל"
    assert fg.words_touched("א ב ג", "ב ג") == [1, 2]
    g2 = fg.Gates(score_over=1.0, score=lambda lid, t: 5.0 if "לעיל" in t else 1.0)
    assert g2.why({"line_id": "l1", "from": "דעיל", "to": "לעיל", "kind": "letter"}, "דעיל אמר") == "engine_score"
