import json

import pytest
from fastapi.testclient import TestClient

from docground import answer, app as appmod, guard
from docground.ingest import clean, sections
from docground.retrieve import rrf


def test_clean_keeps_tooltip_text_and_drops_shortcodes():
    raw = 'A {{< glossary_tooltip text="Pod" term_id="pod" >}} and {{< glossary_tooltip term_id="config-map" >}}.' \
          '\n{{< caution >}}\nCareful.\n{{< /caution >}}\n<!-- hidden -->See [docs](https://x).'
    out = clean(raw)
    assert "A Pod and config map." in out and "Careful." in out
    assert "{{" not in out and "hidden" not in out and "See docs." in out


def test_sections_ignore_headings_inside_code_fences():
    body = "intro\n## Setup\ntext\n```bash\n## not a heading\n```\n### Detail\nmore"
    got = [(h2, h3) for h2, h3, _ in sections(body)]
    assert got == [("", ""), ("Setup", ""), ("Setup", "Detail")]


def test_rrf_rewards_items_ranked_high_in_both_lists():
    assert rrf([1, 2, 3], [3, 1, 4])[:2] == [1, 3]


def test_citations_drop_numbers_that_were_never_retrieved():
    text = "Secrets are base64 [1]. Use KMS [3][9]."
    assert answer.citations(text, 3) == [1, 3]
    assert answer.strip_invalid(text, 3) == "Secrets are base64 [1]. Use KMS [3]."


def test_rate_limit_and_client_ip():
    ip = "203.0.113.9"
    allowed = [guard.allow(ip, now=1000.0 + i) for i in range(guard.PER_IP_PER_HOUR + 1)]
    assert allowed[:-1] == [True] * guard.PER_IP_PER_HOUR and allowed[-1] is False
    assert guard.allow(ip, now=1000.0 + 3601 + guard.PER_IP_PER_HOUR)          # window slid
    assert guard.client_ip({"x-forwarded-for": "1.1.1.1, 9.9.9.9"}, "10.0.0.1") == "9.9.9.9"


def test_passcode(monkeypatch):
    monkeypatch.setattr(guard, "PASSCODE", "")
    assert guard.passcode_ok(None)
    monkeypatch.setattr(guard, "PASSCODE", "s3cret")
    assert guard.passcode_ok("s3cret") and not guard.passcode_ok("nope") and not guard.passcode_ok(None)


class FakeRetriever:
    chunks = [{}]

    def __init__(self, abstain):
        self.abstain = abstain

    def search(self, q, group, mode="hybrid_rerank", k=5):
        hit = {"title": "Secrets", "section": "Intro", "url": "https://kubernetes.io/docs/x/", "group": "public",
               "score": 7.1, "body": "A Secret holds sensitive data.", "doc": "concepts/configuration/secret"}
        return {"hits": [] if self.abstain else [hit], "abstain": self.abstain}


def events(resp):
    out = []
    for block in resp.text.strip().split("\n\n"):
        lines = dict(l.split(": ", 1) for l in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(guard, "PASSCODE", "")
    monkeypatch.setattr(guard, "allow", lambda ip: True)
    return TestClient(appmod.app)          # not used as a context manager, so the real models never load


def test_abstain_makes_no_model_call(client, monkeypatch):
    monkeypatch.setitem(appmod.state, "retriever", FakeRetriever(abstain=True))
    monkeypatch.setattr(answer, "stream_answer", lambda *a: pytest.fail("model must not be called"))
    ev = events(client.post("/api/ask", json={"question": "capital of France?", "group": "admin"}))
    assert [e for e, _ in ev] == ["retrieval", "delta", "done"]
    assert ev[1][1]["text"] == answer.NOT_FOUND and ev[2][1]["mode"] == "abstain"


def test_without_llm_returns_evidence_only(client, monkeypatch):
    monkeypatch.setitem(appmod.state, "retriever", FakeRetriever(abstain=False))
    monkeypatch.setenv("DISABLE_LLM", "1")
    ev = events(client.post("/api/ask", json={"question": "Are secrets encrypted?"}))
    assert ev[0][1]["hits"][0]["n"] == 1 and ev[-1][1]["mode"] == "extractive"


def test_llm_answer_citations_are_checked(client, monkeypatch):
    monkeypatch.setitem(appmod.state, "retriever", FakeRetriever(abstain=False))
    monkeypatch.delenv("DISABLE_LLM", raising=False)
    monkeypatch.setattr(answer, "_no_credentials", False)

    def fake_stream(q, hits, result):
        yield "Not encrypted by default [1][4]."
        result.update(text="Not encrypted by default [1][4].", stop_reason="end_turn", cost_usd=0.001)
    monkeypatch.setattr(answer, "stream_answer", fake_stream)
    done = events(client.post("/api/ask", json={"question": "Are secrets encrypted?"}))[-1][1]
    assert done["mode"] == "llm" and done["citations"] == [1]
    assert done["text"] == "Not encrypted by default [1]."


def test_rejects_bad_input_and_wrong_passcode(client, monkeypatch):
    assert client.post("/api/ask", json={"question": "hi there", "group": "root"}).status_code == 400
    assert client.post("/api/ask", json={"question": "x" * 501}).status_code == 422
    monkeypatch.setattr(guard, "PASSCODE", "s3cret")
    assert client.post("/api/ask", json={"question": "hi there"}).status_code == 401
