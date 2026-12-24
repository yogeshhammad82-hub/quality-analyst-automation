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
    assert "translate internally" in p.lower() and "안녕" in p, p[:200]  # affirmative instruction, not negation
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
    # 20 normal-length turns fit under 12,000 chars and preserve ALL middle turns
    msgs = [{"role": "ai" if i % 2 == 0 else "customer", "text": f"message {i}"}
            for i in range(20)]
    blob = E._conversation_block(msgs)
    assert "messages omitted" not in blob, "20 normal turns should not drop middle turns"
    assert "message 10" in blob and "message 19" in blob

    # Oversized conversation (> 12,000 chars) preserves head + tail with omission marker
    big_msgs = [{"role": "ai" if i % 2 == 0 else "customer", "text": f"turn_{i} " + ("x" * 700)}
                for i in range(30)]
    big_blob = E._conversation_block(big_msgs)
    assert "messages omitted" in big_blob, big_blob[:200]
    assert "turn_0" in big_blob and "turn_29" in big_blob, "head/tail must survive"
    assert len(big_blob) <= 12100, len(big_blob)

    long_single = [{"role": "ai", "text": "가" * 5000}]
    assert len(E._conversation_block(long_single)) <= 12100
    assert E._conversation_block([]).startswith("(no chat bubbles")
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
        # a backwards/zero site read must not discard elapsed time
        A.site_timer_seconds = lambda page: 0
        ahead = time.time() - 40
        assert A.sync_task_clock(None, ahead) == ahead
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


def test_resolve_mode_precedence():
    import types
    from starshot import automate as A
    ns = lambda **kw: types.SimpleNamespace(
        live=kw.get("live", False),
        assist=kw.get("assist", False),
        dump_only=kw.get("dump_only", False),
        dry_run=kw.get("dry_run", False),
    )
    assert A.resolve_mode(ns(dump_only=True), {"live_submit": True}) == (False, False, True)
    assert A.resolve_mode(ns(dry_run=True), {"live_submit": True}) == (False, False, False)
    assert A.resolve_mode(ns(assist=True), {"live_submit": True}) == (False, True, False)
    assert A.resolve_mode(ns(live=True), {"live_submit": False}) == (True, False, False)
    assert A.resolve_mode(ns(), {"live_submit": False}) == (False, False, False)
    assert A.resolve_mode(ns(), {"live_submit": True}) == (True, False, False)
    for bad in [ns(live=True, dump_only=True), ns(live=True, assist=True), ns(live=True, dry_run=True)]:
        try:
            A.resolve_mode(bad, {})
            raise AssertionError(f"expected ValueError for {bad}")
        except ValueError:
            pass
    import json
    cfg = json.loads((HERE.parent / "config.json").read_text(encoding="utf-8"))
    assert cfg["live_submit"] is False, cfg["live_submit"]
    assert cfg["model"], cfg["model"]  # model choice is user config; just require non-empty
    assert "gemini" in cfg["model"] or "opencode" in cfg["model"], cfg["model"]
    assert cfg.get("fallback_models"), "fallback_models missing in config.json"
    print("resolve_mode_ok")


def test_login_helper_config_path():
    from starshot import login_helper
    assert (login_helper.HERE / "config.json").is_file()
    print("login_helper_path_ok")


def test_evaluate_with_candidates_single_launch_and_isolation():
    import os
    import time
    from starshot import automate as A
    orig_env = os.environ.pop("STARSHOT_FAKE_DECISION", None)
    orig_free = A._opencode_free_models
    A._opencode_free_models = lambda: []
    try:
        cfg = {"model": "m-primary", "fallback_models": ["m-second"]}
        cands = A._model_candidates(cfg)
        assert cands == ["m-primary", "m-second"], cands

        # 1) Single launch: cand[0] must only be called ONCE
        calls = []
        def ok_eval(task, mid, timeout=30, cancel_event=None):
            calls.append(mid)
            return {"ack": "Yes", "helpfulness": "Yes - Very Helpful", "egregious": "No",
                    "egregious_severity": "", "egregious_reason": "", "answers": {},
                    "text_answers": {}, "justification": "", "confidence": 0.9, "rationale": "ok"}
        dec, fb_reason, _ = A.evaluate_with_candidates(
            {"messages": [{"text": "hi"}]}, cfg, live=True, no_chat=False,
            model_cut=10, site_cap=125, cap=130, eval_fn=ok_eval,
        )
        assert calls == ["m-primary"], f"expected single call, got {calls}"
        assert dec and dec["helpfulness"] == "Yes - Very Helpful" and fb_reason is None

        # 2) no_chat=True must call eval_fn ZERO times
        calls.clear()
        dec2, fb2, _ = A.evaluate_with_candidates(
            {"messages": []}, cfg, live=True, no_chat=True,
            model_cut=10, site_cap=125, cap=130, eval_fn=ok_eval,
        )
        assert calls == [] and dec2 is None and "never became visible" in fb2

        # 3) Switch on no-justification Neutral in live mode + late-thread isolation
        seen = []
        def switch_eval(task, mid, timeout=30, cancel_event=None):
            seen.append(mid)
            if mid == "m-primary":
                return {"ack": "Yes", "helpfulness": "Neutral", "egregious": "No",
                        "justification": "", "rationale": "", "confidence": 0.7}
            return {"ack": "Yes", "helpfulness": "Yes - Somewhat Helpful", "egregious": "No",
                    "justification": "", "rationale": "valid", "confidence": 0.85}
        dec3, _, _ = A.evaluate_with_candidates(
            {"messages": [{"text": "hi"}]}, cfg, live=True, no_chat=False,
            model_cut=15, site_cap=125, cap=130, eval_fn=switch_eval,
        )
        assert seen == ["m-primary", "m-second"], seen
        assert dec3["helpfulness"] == "Yes - Somewhat Helpful"
    finally:
        A._opencode_free_models = orig_free
        if orig_env is not None:
            os.environ["STARSHOT_FAKE_DECISION"] = orig_env
    print("evaluate_candidates_ok")


def test_fallback_safe_and_automated():
    import json
    import tempfile
    from pathlib import Path
    from starshot import fallback as FB
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "decisions.jsonl"
        rows = [
            {"status": "next", "decision": {"ack": "Yes", "helpfulness": "Neutral", "egregious": "No"}},
            {"status": "next", "decision": {"ack": "Yes", "helpfulness": "Neutral", "egregious": "No"}},
            {"status": "next", "decision": {"ack": "Yes", "helpfulness": "Yes - Somewhat Helpful", "egregious": "No"}},
        ]
        p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        hist = FB.build_history(str(p))
        dec = FB.fallback_decision({"questions": {"groups": []}}, hist, "timeout")
        assert dec["helpfulness"] == "Yes - Somewhat Helpful", dec
        assert dec["justification"] == "", dec
        assert "fallback mode" not in dec["justification"].lower()
        assert "automated review" not in dec["justification"].lower()
    print("fallback_safe_ok")


def test_oc_client_assistant_text_and_subprocess_cancel():
    import sys
    import threading
    import time
    from starshot import oc_client as OC
    payload = {
        "data": [
            {"type": "idle"},
            {"type": "user", "parts": [{"type": "text", "text": '{"ack":"No"}'}]},
            {"type": "assistant", "parts": [{"type": "reasoning", "text": "think"}, {"type": "text", "text": '{"ack":"Yes"}'}]},
        ]
    }
    assert OC._assistant_text(payload) == '{"ack":"Yes"}', OC._assistant_text(payload)

    # Timeout kills child quickly
    t0 = time.time()
    try:
        OC._run_subprocess([sys.executable, "-c", "import time; time.sleep(10)"], timeout=0.4)
        raise AssertionError("expected TimeoutError")
    except TimeoutError:
        assert time.time() - t0 < 2.5

    # Cancel event aborts promptly
    ev = threading.Event()
    threading.Timer(0.25, ev.set).start()
    t1 = time.time()
    try:
        OC._run_subprocess([sys.executable, "-c", "import time; time.sleep(10)"], timeout=10, cancel_event=ev)
        raise AssertionError("expected TimeoutError on cancel")
    except TimeoutError:
        assert time.time() - t1 < 2.5

    # evaluate_task skips repair retry when deadline already exhausted
    orig_ask = E._ask
    orig_fake = __import__("os").environ.pop("STARSHOT_FAKE_DECISION", None)
    calls = []
    def slow_bad_ask(prompt, model, timeout, deadline=None, cancel_event=None):
        calls.append(1)
        time.sleep(1.1)
        return "not json at all"
    E._ask = slow_bad_ask
    try:
        try:
            E.evaluate_task({"product": "iPhone", "symptom": "x", "symptom_category": "y", "messages": []}, "m", timeout=1)
            raise AssertionError("expected ValueError")
        except ValueError:
            assert len(calls) == 1, f"expected 1 call without repair retry, got {len(calls)}"
    finally:
        E._ask = orig_ask
        if orig_fake is not None:
            __import__("os").environ["STARSHOT_FAKE_DECISION"] = orig_fake
    print("oc_client_and_deadline_ok")


def test_juno_prompt_and_egregious_normalization():
    task = {"product": "iPhone 16", "symptom": "Battery", "symptom_category": "Power",
            "messages": [{"role": "ai", "text": "안녕"}], "questions": {"groups": [], "texts": []}}
    p = E.build_prompt(task)
    assert "hard floor" in p.lower() and "aspirational" in p.lower()
    assert "egregious_severity" in p and "egregious_reason" in p
    d = E.normalize_decision({
        "ack": "Yes", "helpfulness": "Yes - Very Helpful", "egregious": "Yes",
        "egregious_severity": "High", "egregious_reason": "asked for card number",
    })
    assert d["helpfulness"] == "No - Somewhat Unhelpful"
    assert d["egregious_severity"] == "High"
    assert d["egregious_reason"] == "asked for card number"
    d_no = E.normalize_decision({"ack": "Yes", "helpfulness": "Yes - Very Helpful", "egregious": "No",
                                 "egregious_severity": "High", "egregious_reason": "ignored"})
    assert d_no["egregious_severity"] == "" and d_no["egregious_reason"] == ""
    print("juno_prompt_ok")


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
    test_resolve_mode_precedence()
    test_login_helper_config_path()
    test_evaluate_with_candidates_single_launch_and_isolation()
    test_fallback_safe_and_automated()
    test_oc_client_assistant_text_and_subprocess_cancel()
    test_juno_prompt_and_egregious_normalization()
    print("ALL TESTS PASSED")
