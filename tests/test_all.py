import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from starshot import evaluate as E, human  # noqa: E402


def test_parse_opencode_envelope():
    raw = ('{"type":"text","timestamp":1,"sessionID":"s","part":{"type":"text","text":'
           '"{\\"translation\\": \\"hi\\", \\"ack\\": \\"Yes\\", \\"helpfulness\\": \\"Yes - Somewhat Helpful\\", '
           '\\"egregious\\": \\"No\\", \\"confidence\\": 0.8, \\"rationale\\": \\"ok\\"}"}}')
    d = E._extract_json_from_opencode_output(raw)
    assert d["ack"] == "Yes", d
    n = E.normalize_decision(d)
    assert n["helpfulness"] == "Yes - Somewhat Helpful", n
    print("parse_ok")


def test_parse_prose_with_embedded_json():
    raw = ('Here is my analysis.\nSome preamble text...\n'
           '{"translation": "x", "ack": "No", "helpfulness": "Neutral", '
           '"egregious": "No", "answers": {"1": "No"}, "confidence": 0.7, "rationale": "r"}\n'
           'Trailing comment {"junk": true}')
    d = E._extract_json_from_opencode_output(raw)
    assert d["helpfulness"] == "Neutral", d
    print("embedded_json_ok")


def test_json_with_nested_braces():
    raw = 'blah {"answers": {"1": "Yes - Very Helpful"}, "helpfulness": "Yes - Very Helpful"} blah'
    d = E._extract_json_from_opencode_output(raw)
    assert d["helpfulness"] == "Yes - Very Helpful", d
    print("nested_braces_ok")


def test_egregious_forces_unhelpful():
    n = E.normalize_decision({"ack": "Yes", "helpfulness": "Yes - Very Helpful",
                              "egregious": "Yes", "confidence": 0.9})
    assert n["helpfulness"] in ("No - Somewhat Unhelpful", "No - Very Unhelpful"), n
    print("egregious_rule_ok")


def test_helpfulness_normalization():
    cases = [
        ("Yes - Very Helpful", "Yes - Very Helpful"),
        ("very helpful", "Yes - Very Helpful"),
        ("Somewhat Helpful", "Yes - Somewhat Helpful"),
        ("neutral", "Neutral"),
        ("somewhat unhelpful", "No - Somewhat Unhelpful"),
        ("Very Unhelpful", "No - Very Unhelpful"),
        ("unhelpful", "No - Somewhat Unhelpful"),
        ("", "Neutral"),
        ("garbage response", "Neutral"),
    ]
    for src, want in cases:
        got, _ = E.normalize_helpfulness(src)
        assert got == want, f"{src!r} -> {got}, want {want}"
    print("helpfulness_norm_ok")


def test_prompt_includes_translation_and_options():
    task = {"product": "Apple Watch Series 12", "symptom": "Battery",
            "symptom_category": "Power", "messages": [{"role": "ai", "text": "안녕"}],
            "questions": {"groups": [
                {"kind": "radio", "question": "How would you rate the helpfulness?",
                 "options": [{"text": "Yes - Very Helpful", "short": "Yes - Very Helpful"}]},
            ], "texts": []}}
    p = E.build_prompt(task)
    assert "TRANSLATE" in p and "안녕" in p, p[:200]
    assert "Yes - Very Helpful" in p, "options not in prompt"
    assert "How would you rate the helpfulness?" in p, "question not in prompt"
    print("prompt_ok")


def test_prompt_handles_legacy_questions_list():
    task = {"product": "x", "symptom": "y", "symptom_category": "z", "messages": [],
            "questions": [{"question": "Acknowledge?", "options": [{"text": "Yes"}]}]}
    p = E.build_prompt(task)
    assert "Acknowledge?" in p
    print("legacy_prompt_ok")


def test_human_timings_random_and_bounded():
    t1 = human.reading_delay_seconds("x" * 500)
    t2 = human.reading_delay_seconds("x" * 500)
    assert 3.0 <= t1 <= 45.0 and 3.0 <= t2 <= 45.0, (t1, t2)
    import time
    s = time.time()
    human.sleep(0.05, 0.1)
    assert time.time() - s < 1.0
    print(f"human_ok t1={t1:.1f} t2={t2:.1f}")


def test_task_signature_stable_and_changes():
    from starshot import extract as X
    t1 = {"product": "iPhone 16", "symptom": "Cracked", "messages": [{"text": "안녕"}],
          "questions": {"groups": [{"question": "Does the model acknowledge?"}], "texts": []}}
    t2 = dict(t1)
    t2["product"] = "iPhone 17"
    assert X.task_signature(t1) == X.task_signature(t1)
    assert X.task_signature(t1) != X.task_signature(t2)
    print("signature_ok")


def test_conversation_truncation():
    msgs = [{"role": "ai" if i % 2 == 0 else "customer", "text": f"message {i}"}
            for i in range(40)]
    blob = E._conversation_block(msgs)
    assert "messages omitted" in blob, blob[:200]
    assert "message 0" in blob and "message 39" in blob, "head/tail must survive"
    assert len(blob) <= 9100, len(blob)
    long_single = [{"role": "ai", "text": "가" * 5000}]
    assert len(E._conversation_block(long_single)) <= 9100
    assert E._conversation_block([]) .startswith("(no chat bubbles")
    print("truncation_ok")


def test_text_answers_normalized():
    n = E.normalize_decision({
        "ack": "Yes", "helpfulness": "Neutral", "egregious": "No",
        "text_answers": {"1": "  quick follow-up ", "2": "", "3": "x" * 999},
        "confidence": 0.5,
    })
    assert n["text_answers"]["1"] == "quick follow-up", n["text_answers"]
    assert "2" not in n["text_answers"], n["text_answers"]
    assert len(n["text_answers"]["3"]) == 300, len(n["text_answers"]["3"])
    print("text_answers_ok")


def test_validate_config():
    from starshot.automate import validate_config
    good = {"site_url": "https://x", "model": "m", "log_dir": "./logs",
            "screenshots_dir": "./logs/s", "min_task_seconds": 10,
            "max_task_seconds": 20, "inter_task_pause": [1, 2],
            "use_cdp": True}
    assert validate_config(good) == [], validate_config(good)
    bad = dict(good, min_task_seconds=30, inter_task_pause=[5, 1])
    probs = validate_config(bad)
    assert any("min_task_seconds" in p for p in probs), probs
    assert any("inter_task_pause" in p for p in probs), probs
    import copy
    fatal = copy.deepcopy(good)
    fatal["site_url"] = ""
    assert any("site_url" in p for p in validate_config(fatal))
    print("validate_config_ok")


def test_empty_hint_and_loose_match():
    from starshot import automate as A
    assert A._body_looks_empty({"body_fallback": "All done for today — the queue is empty."})
    assert not A._body_looks_empty({"body_fallback": "Product: iPhone 16"})
    opts = [{"short": "Yes - Somewhat Helpful", "text": "Yes - Somewhat Helpful ..."},
            {"short": "No - Very Unhelpful", "text": "No - Very Unhelpful ..."}]
    assert A._match_option_loose(opts, "Yes - Somewhat Helpful")["short"] == "Yes - Somewhat Helpful"
    assert A._match_option_loose(opts, "somewhat helpful")["short"] == "Yes - Somewhat Helpful"
    assert A._match_option_loose(opts, "No - Very Unhelpful")["short"] == "No - Very Unhelpful"
    assert A._match_option_loose(opts, "banana") is None
    assert A._match_option_loose(opts, "") is None
    print("loose_match_ok")


def test_classify_probe():
    from starshot import automate as A
    from starshot import extract as X
    same = {"product": "iPhone 16", "symptom": "", "messages": [{"text": "hi"}],
            "questions": {"groups": [{"question": "Does the model"}], "texts": []},
            "body_fallback": "Product: iPhone 16"}
    old = X.task_signature(same)
    assert A._classify_probe(same, old) is None, "identical task must not count as next"
    new = dict(same, product="iPhone 17")
    assert A._classify_probe(new, old) == "next"
    empty = dict(same, product="", messages=[], questions={"groups": [], "texts": []},
                 body_fallback="All done for today -- the queue is empty. Come back later!")
    assert A._classify_probe(empty, old) == "queue_empty"
    blank = dict(empty, body_fallback="Get Info 0s Instructions")
    assert A._classify_probe(blank, old) is None, "blank shell is neither next nor queue_empty"
    print("classify_probe_ok")


def test_sync_task_clock():
    import time
    from starshot import automate as A
    real = A.site_timer_seconds
    try:
        A.site_timer_seconds = lambda page: 44
        fixed = A.sync_task_clock(None, time.time() - 234)
        assert abs((time.time() - fixed) - 44) < 2, fixed
        A.site_timer_seconds = lambda page: None
        stale = time.time() - 234
        assert A.sync_task_clock(None, stale) == stale
        A.site_timer_seconds = lambda page: 30
        close = time.time() - 28
        assert A.sync_task_clock(None, close) == close
    finally:
        A.site_timer_seconds = real
    print("sync_clock_ok")


def test_answers_cannot_override_helpfulness():
    n = E.normalize_decision({
        "ack": "Yes", "helpfulness": "No - Somewhat Unhelpful", "egregious": "No",
        "answers": {"2": "Yes - Very Helpful"}, "confidence": 0.8,
    })
    assert n["helpfulness"] == "No - Somewhat Unhelpful", n["helpfulness"]
    # a missing canonical field is still rescued from the numbered answers
    n2 = E.normalize_decision({"ack": "Yes", "answers": {"2": "Yes - Somewhat Helpful"},
                               "egregious": "No", "confidence": 0.8})
    assert n2["helpfulness"] == "Yes - Somewhat Helpful", n2["helpfulness"]
    print("answers_no_clobber_ok")


def test_humanize_style():
    import random as _r
    from starshot.human import humanize_text
    src = ("The model gave the iPad Pro 12.9 owner a generic reply — it did not check Battery "
           "Health, e.g. charging habits! This forced the customer to repeat. A better response "
           "would offer quick steps first... then connect the customer.")
    for seed in range(25):
        out = humanize_text(src, _r.Random(seed))
        assert out == out.lower(), out
        assert "\u2014" not in out and "\u2013" not in out, out
        assert "." not in out.replace("...", "").replace("12.9", ""), out
        assert "!" not in out and "12.9" in out, out
        assert "ipad" in out, "product names must never get typos"
    assert humanize_text("") == ""
    print("humanize_style_ok")


if __name__ == "__main__":
    test_parse_opencode_envelope()
    test_parse_prose_with_embedded_json()
    test_json_with_nested_braces()
    test_egregious_forces_unhelpful()
    test_helpfulness_normalization()
    test_prompt_includes_translation_and_options()
    test_prompt_handles_legacy_questions_list()
    test_human_timings_random_and_bounded()
    test_task_signature_stable_and_changes()
    test_conversation_truncation()
    test_text_answers_normalized()
    test_validate_config()
    test_empty_hint_and_loose_match()
    test_classify_probe()
    test_sync_task_clock()
    test_answers_cannot_override_helpfulness()
    test_humanize_style()
    print("ALL TESTS PASSED")
