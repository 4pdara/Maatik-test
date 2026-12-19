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
