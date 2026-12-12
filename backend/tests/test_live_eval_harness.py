"""Offline tests for the live Faculty AI evaluation harnesses (no network)."""

from __future__ import annotations

import argparse
import json

import httpx

from app.core.live_eval import RecordingTransport, Redactor, classify_completion, make_fake_transport
from app.features.request_parser.evaluation import live_faculty_eval as parser_live
from app.features.recommendation.evaluation import live_faculty_eval as rec_live


def test_redactor_removes_key_and_bearer(tmp_path):
    red = Redactor(["super-secret-key-123"])
    text = red.text("Authorization: Bearer abcdefghijkl and super-secret-key-123")
    assert "super-secret-key-123" not in text
    assert "abcdefghijkl" not in text
    p = tmp_path / "x.json"
    p.write_text("super-secret-key-123", encoding="utf-8")
    try:
        red.assert_clean(p)
    except RuntimeError:
        pass
    else:  # pragma: no cover
        raise AssertionError("leak not detected")


def test_recording_transport_adds_no_cache_and_classifies():
    seen = {}

    def responder(body):
        seen.update(body)
        return {"ok": True}

    transport = RecordingTransport(make_fake_transport(responder))
    with httpx.Client(transport=transport) as client:
        client.post("https://x.invalid/v1/chat/completions", json={"model": "m", "messages": []})
    assert seen["cache"] == {"no-cache": True}
    info = classify_completion(transport.calls[-1])
    assert info["errorType"] is None and info["parsedJson"] == {"ok": True}


def test_schema_only_draft_drops_invalid_values_without_rule_help():
    draft, notes = parser_live.schema_only_draft(
        {"mode": "direct", "query": "phở", "cuisines": ["khong-ton-tai"], "lat": 10.7, "budgetAmount": 50000}
    )
    assert draft["cuisines"] == []
    assert draft["perPersonBudget"] == 50000
    assert "lat" in draft  # kept so the hallucination metric sees it
    assert any(n.startswith("invalid_cuisines") for n in notes)


def test_parser_fake_run_reproduces_offline_baseline(tmp_path):
    args = argparse.Namespace(
        out=tmp_path, ids="", limit=0, fake=True, env_file=None, model=None, rerun=True, eval_timeout=5, sleep=0, api_host="fake"
    )
    parser_live.run_live(args)
    bundle = parser_live.build_summary(args)
    cols = bundle["summary"]["columns"]
    assert bundle["summary"]["offlineBaselineCheck"]["reproduced"]
    assert cols["ai_raw_schema"]["exactContextRate"] == cols["rule_fake"]["exactContextRate"]
    assert "Faculty AI" in parser_live.render_report(bundle)


def test_recommendation_fake_run_keeps_guardrails(tmp_path):
    args = argparse.Namespace(
        out=tmp_path, ids="DIR-TEST-01,REC-TEST-01", limit=0, configs="", fake=True, env_file=None, model=None,
        rerun=True, eval_timeout=5, sleep=0, api_host="fake",
    )
    rec_live.run_live(args)
    bundle = rec_live.build_summary(args)
    live = bundle["summary"]["configs"]["live_agent_only"]
    assert live["n"] == 2
    assert live["live"]["overall"]["hallucinatedIdsAfterGuardrail"] == 0
    assert bundle["summary"]["configs"]["offline_deterministic"]["overall"]["ndcgAt5"] > 0
    json.dumps(bundle, ensure_ascii=False, default=str)
    assert "allowedCandidateIds" in rec_live.render_report(bundle)
