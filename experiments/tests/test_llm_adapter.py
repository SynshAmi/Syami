"""Tests for the experiment-only LLM adapter against a fake local server (no model)."""
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading

import pytest

from experiments.llm_adapter import OllamaPlannerAdapter


class FakeOllama:
    def __init__(self):
        self.reply = {}
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                body = json.dumps({"models": [{"name": "qwen3.5:4b", "digest": "abc123"}]}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(payload)
                content = outer.reply if isinstance(outer.reply, str) else json.dumps(outer.reply)
                body = json.dumps({"message": {"content": content}, "eval_count": 12}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.endpoint = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def fake():
    server = FakeOllama()
    yield server
    server.server.shutdown()


REF = datetime(2026, 11, 26, 12)


def test_request_is_local_deterministic_and_schema_constrained(fake):
    fake.reply = {"topic_words": ["kalman"], "quoted_phrases": [], "constraints": [], "ambiguities": []}
    adapter = OllamaPlannerAdapter(endpoint=fake.endpoint, cpu_only=True)
    adapter.plan("kalman notes", REF)
    payload = fake.requests[-1]
    assert payload["think"] is False and payload["stream"] is False
    assert payload["options"]["temperature"] == 0 and payload["options"]["num_gpu"] == 0
    assert payload["format"]["required"] == ["topic_words", "quoted_phrases", "constraints", "ambiguities"]
    assert adapter.pins["digest"] == "abc123" and adapter.pins["prompt_version"]


def test_gate_drops_ungrounded_constraints_and_derives_enforcement(fake):
    fake.reply = {
        "topic_words": ["kalman", "filters"], "quoted_phrases": ["not in query"],
        "constraints": [
            {"field": "type", "value": "pdf", "span": "only PDFs", "interpretation": "explicit", "restrictiveness": "restrictive"},
            {"field": "created", "value": "2026-11-16..2026-11-22", "span": "last week", "interpretation": "explicit", "restrictiveness": "plain"},
            {"field": "type", "value": "docx", "span": "a word file", "interpretation": "explicit", "restrictiveness": "plain"},
        ],
        "ambiguities": [],
    }
    plan = OllamaPlannerAdapter(endpoint=fake.endpoint).plan("only PDFs about Kalman filters from last week", REF)
    assert [(c["field"], c["enforcement"]) for c in plan["constraints"]] == [("type", "hard"), ("created", "strict_preferred")]
    assert plan["unsupported_constraints_dropped"] == 1
    assert plan["quoted_phrases"] == []


def test_raw_mode_keeps_everything_as_hard(fake):
    fake.reply = {"topic_words": [], "quoted_phrases": [], "ambiguities": [],
                  "constraints": [{"field": "type", "value": "docx", "span": "invented", "interpretation": "explicit", "restrictiveness": "plain"}]}
    plan = OllamaPlannerAdapter(endpoint=fake.endpoint, apply_gate=False).plan("word embeddings tutorial", REF)
    assert plan["constraints"][0]["enforcement"] == "hard" and plan["constraints"][0]["grounded"] is False


def test_invalid_output_raises(fake):
    fake.reply = "not json at all"
    with pytest.raises(ValueError):
        OllamaPlannerAdapter(endpoint=fake.endpoint).plan("anything", REF)
    fake.reply = {"topic_words": []}
    with pytest.raises(ValueError):
        OllamaPlannerAdapter(endpoint=fake.endpoint).plan("anything", REF)


def test_adjudicate_returns_a_constrained_answer(fake):
    fake.reply = {"answer": "topic"}
    adapter = OllamaPlannerAdapter(endpoint=fake.endpoint)
    assert adapter.adjudicate("word embeddings tutorial", "word", ["topic", "file_type=docx"]) == "topic"
    assert fake.requests[-1]["format"]["properties"]["answer"]["enum"] == ["topic", "file_type=docx", "unclear"]
    fake.reply = {"answer": "something else"}
    with pytest.raises(ValueError):
        adapter.adjudicate("word embeddings tutorial", "word", ["topic", "file_type=docx"])
