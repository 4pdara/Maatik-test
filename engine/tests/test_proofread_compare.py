from maatik_engine import proofread_compare as pc


def fix(frm, to, mech=False, kind="word"):
    return {"line_id": "l_1", "from": frm, "to": to, "kind": kind, "why": "", "mechanical": mech}


def test_right_harmful_neutral():
    ref = "אמר רבי יוסי"
    out, judged = pc.apply_fixes("אמר רכי יוסי", ref, [fix("רכי", "רבי")])
    assert out == ref and judged[0]["verdict"] == "right"
    out, judged = pc.apply_fixes(ref, ref, [fix("יוסי", "יוסף")])
    assert out == "אמר רבי יוסף" and judged[0]["verdict"] == "harmful"
    _, judged = pc.apply_fixes("אמר רכי יוסי", ref, [fix("רכי", "רדי")])
    assert judged[0]["verdict"] == "neutral"


def test_fix_not_in_text_is_not_applied():
    out, judged = pc.apply_fixes("אמר רבי", "אמר רבי", [fix("שלום", "שלם")])
    assert out == "אמר רבי" and judged[0]["verdict"] == "not_applied"


def test_fixes_are_taken_in_order():
    ref = "זצ\"ל אמר"
    out, judged = pc.apply_fixes("זצל אמד", ref, [fix("זצל", "זצ\"ל", True, "quotes"), fix("אמד", "אמר")])
    assert out == ref and [j["verdict"] for j in judged] == ["right", "right"]


def test_gemini_tokens_and_texts():
    reply = {"outputs": [{"type": "text", "text": "{\"fixes\": []}"}],
             "usage": {"total_input_tokens": 1200, "total_output_tokens": 300, "total_thought_tokens": 500,
                       "total_tokens": 2000}}
    # names with "total" are skipped except as parts of input/output names; count what is there
    tin, tout = pc._gemini_tokens({"usage": {"input_tokens": 1200, "output_tokens": 300, "thought_tokens": 500,
                                             "total_tokens": 2000}})
    assert (tin, tout) == (1200, 800)
    assert pc._gemini_tokens(reply) == (1200, 800)
    assert pc._gemini_texts(reply, []) == ["{\"fixes\": []}"]


def test_cap_reserves_worst_case(tmp_path):
    calls = []

    def fake(img, band):
        calls.append(1)
        return [], {}, "Gemini TimeoutError"  # no answer: stays counted at its worst

    pages = [(1, {"lines": [{"id": f"l_{i:012x}", "order": i, "baseline": [[0, 0], [5, 0]], "text": "א"}
                            for i in range(30)]}, tmp_path / "x.jpg")]
    hyp = {f"l_{i:012x}": "א" for i in range(30)}
    spent = {"usd": 0.0}
    worst = pc.worst_cost("gemini")
    out = pc._proofread("gemini", fake, "base", pages, hyp, hyp, tmp_path, 2, spent, worst * 3)
    assert out["stopped_at_cap"] and len(calls) == 2
    assert abs(spent["usd"] - 2 * worst) < 1e-9


def test_gemini_tokens_interactions_totals():
    usage = {"total_tokens": 6964, "total_input_tokens": 1931,
             "input_tokens_by_modality": [{"modality": "text", "tokens": 850}, {"modality": "image", "tokens": 1081}],
             "total_output_tokens": 1950, "output_tokens_by_modality": [{"modality": "text", "tokens": 1950}],
             "total_thought_tokens": 3083, "initial_input_tokens": 1931}
    assert pc._gemini_tokens({"usage": usage}) == (1931, 5033)


def test_silver_module_imports():
    from maatik_engine import silver_train
    assert callable(silver_train.choose_pages) and callable(silver_train.train_arms)
