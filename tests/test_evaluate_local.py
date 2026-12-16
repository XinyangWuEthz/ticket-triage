"""Local evaluation tests use fake Ollama responses and no network."""

import json
import sys
from types import SimpleNamespace

import pytest

from scripts import evaluate, evaluate_local


TICKET = {"id": "T001", "text": "A fictional current issue.", "category": "HVAC", "urgency": "high", "stratum": "plain"}
PREDICTION = {"category": "HVAC", "urgency": "high"}
SCHEMA = {"type": "object", "additionalProperties": False}
DIGEST = "a" * 64


class FakeOllama:
    def __init__(self, **overrides):
        self.calls = []
        self.overrides = overrides

    def request(self, path, payload=None):
        self.calls.append((path, payload))
        return {
            "model": "llama3.2:1b", "message": {"content": json.dumps(PREDICTION)},
            "done": True, "done_reason": "stop", "prompt_eval_count": 120, "eval_count": 15,
            "total_duration": 50_000_000, "load_duration": 10_000_000,
            **self.overrides,
        }


def test_local_llm_receives_text_only_with_same_prompt_schema_and_no_retries():
    client = FakeOllama()
    invoke = evaluate_local.make_invoker(lambda _: PREDICTION, "Frozen system prompt", SCHEMA)
    record = invoke(client, "local", "llama3.2:1b@" + DIGEST, "llm", TICKET)
    assert len(client.calls) == 1
    path, payload = client.calls[0]
    assert path == "/api/chat"
    assert payload == {
        "model": "llama3.2:1b", "messages": [
            {"role": "system", "content": "Frozen system prompt"},
            {"role": "user", "content": json.dumps({"ticket_text": TICKET["text"]})},
        ],
        "stream": False, "format": SCHEMA, "options": {"temperature": 0, "num_predict": 512},
    }
    assert record["status"] == "ok"
    assert record["prediction"] == PREDICTION
    assert record["input_tokens"] == 120
    assert record["output_tokens"] == 15
    assert record["backend_latency_ms"] == 50
    assert record["model_load_ms"] == 10
    assert record["local_latency_ms"] >= 0
    assert record["lambda_duration_ms"] is None
    assert record["api_latency_ms"] is None
    assert record["cold_start"] is None
    assert record["model_id"] == "llama3.2:1b"


def test_local_keyword_uses_direct_callable_and_never_contacts_ollama():
    client = FakeOllama()
    seen = []

    def classify(text):
        seen.append(text)
        return PREDICTION

    record = evaluate_local.make_invoker(classify, "Frozen prompt", SCHEMA)(client, "local", "local-working-tree", "keyword", TICKET)
    assert client.calls == []
    assert seen == [TICKET["text"]]
    assert record["status"] == "ok"
    assert "input_tokens" not in record
    assert record["backend"] == "local_keyword"
    assert record["lambda_duration_ms"] is None


@pytest.mark.parametrize("overrides,code", [
    ({"done_reason": "length"}, "IncompleteModelResponse"),
    ({"message": {"content": "not JSON"}}, "InvalidJSON"),
    ({"message": {"content": '{"category":"HVAC","category":"OTHER","urgency":"high"}'}}, "InvalidJSON"),
    ({"message": {"content": '{"category":"HVAC","urgency":"high","explanation":"extra"}'}}, "InvalidShape"),
    ({"message": {"content": '{"category":"UNKNOWN","urgency":"high"}'}}, "UnknownCategory"),
])
def test_bad_local_output_is_invalid_with_no_keyword_fallback(overrides, code):
    def forbidden_fallback(_):
        pytest.fail("LLM path must not fall back to keyword rules")

    client = FakeOllama(**overrides)
    record = evaluate_local.make_invoker(forbidden_fallback, "Frozen prompt", SCHEMA)(client, "local", "model", "llm", TICKET)
    assert record["status"] == "invalid"
    assert record["error"]["code"] == code
    assert record["prediction"] is None
    assert len(client.calls) == 1
    assert record["local_latency_ms"] is not None


def test_installed_model_requires_real_local_weights_and_known_digest(monkeypatch):
    client = evaluate_local.LocalOllama()
    model = {"name": "llama3:latest", "digest": DIGEST, "size": 4_000_000_000}
    monkeypatch.setattr(client, "request", lambda path: {"models": [model]})
    assert client.installed_model("llama3:latest") == {"name": "llama3:latest", "digest": DIGEST, "size_bytes": 4_000_000_000}
    with pytest.raises(ValueError, match="RequiredModelNotInstalled"):
        client.installed_model("llama3.2:1b")
    model["remote_host"] = "https://external.example"
    with pytest.raises(ValueError, match="LocalModelWeightsRequired"):
        client.installed_model("llama3:latest")
    monkeypatch.setattr(client, "request", lambda path: {"models": []})
    with pytest.raises(ValueError, match="RequiredModelNotInstalled"):
        client.installed_model("llama3:latest")


def test_ollama_client_only_allows_tags_and_chat_on_fixed_localhost():
    client = evaluate_local.LocalOllama()
    with pytest.raises(ValueError, match="UnsupportedLocalEndpoint"):
        client.request("/api/pull", {"model": "another-model"})
    with pytest.raises(ValueError, match="UnsupportedLocalEndpoint"):
        client.request("https://external.example/api/chat", {})
    assert evaluate_local.BASE_URL == "http://localhost:11434"
    assert evaluate_local.NoRedirect().redirect_request(None, None, 302, "", {}, "https://external.example") is None


@pytest.mark.parametrize("model_args,selected_model", [
    ([], "llama3.2:1b"),
    (["--model", "llama3:latest"], "llama3:latest"),
])
def test_local_main_records_selected_model_hash_cost_and_progress(tmp_path, monkeypatch, capsys, model_args, selected_model):
    dataset = tmp_path / "tickets.jsonl"
    dataset.write_text(json.dumps(TICKET) + "\n")
    source = tmp_path / "fake_keyword.py"
    source.write_text("# Fictional source for hash coverage.\n")
    fake = FakeOllama(model=selected_model)
    lookups = []

    def installed_model(name):
        lookups.append(name)
        return {"name": name, "digest": DIGEST, "size_bytes": 1_000_000_000}

    fake.installed_model = installed_model
    monkeypatch.setattr(evaluate_local, "LocalOllama", lambda: fake)
    monkeypatch.setitem(sys.modules, "keyword_classifier", SimpleNamespace(classify=lambda _: PREDICTION, __file__=str(source)))
    monkeypatch.setitem(sys.modules, "llm_classifier", SimpleNamespace(SYSTEM_PROMPT="Frozen prompt", RESULT_SCHEMA=SCHEMA))
    output = tmp_path / "results"
    assert evaluate_local.main(["--dataset", str(dataset), "--output-dir", str(output), *model_args]) == 0
    assert lookups == [selected_model]
    assert fake.calls[0][1]["model"] == selected_model
    progress = capsys.readouterr().out
    assert "Completed 1/2: T001 keyword status=ok local_latency_ms=" in progress
    assert "Completed 2/2: T001 llm status=ok local_latency_ms=" in progress
    report = json.loads((output / "report.json").read_text())
    assert report["status"] == "complete"
    assert report["environment"] == "local"
    assert report["local_model"]["digest"] == DIGEST
    assert report["local_model"]["name"] == selected_model
    assert report["versions"]["llm"] == selected_model + "@" + DIGEST
    assert report["model_ids"] == [selected_model]
    assert len(report["system_prompt_sha256"]) == 64
    assert len(report["keyword_source_sha256"]) == 64
    assert report["llm_cost_estimate"]["api_token_bill_usd"] == 0
    assert report["llm_cost_estimate"]["estimated_usd"] is None
    assert report["llm_cost_estimate"]["input_usd_per_million_tokens"] is None
    assert report["summaries"]["llm"]["latency_ms"]["lambda"]["sample_count"] == 0
    assert report["summaries"]["llm"]["latency_ms"]["local"]["sample_count"] == 1
    assert all(row["lambda_duration_ms"] is None for row in report["records"])
    markdown = (output / "report.md").read_text()
    assert "Environment: `local`" in markdown
    assert "no API token bill" in markdown
    assert "$0.09" not in markdown
    assert "Both engines run in AWS Lambda" not in markdown
    assert markdown.isascii()


def test_local_connection_errors_use_shared_incomplete_abort_rule():
    class Unavailable:
        def request(self, *_args):
            raise ConnectionRefusedError("private host details")

    rows = [dict(TICKET, id=f"T{index:03}") for index in range(1, 5)]
    invoke = evaluate_local.make_invoker(lambda _: PREDICTION, "Frozen prompt", SCHEMA)
    report = evaluate.run_evaluation(
        Unavailable(), rows, "local", {"keyword": "local", "llm": "local"},
        {"environment": "local"}, invoke=invoke,
    )
    assert report["status"] == "incomplete"
    assert report["abort_reason"]["scope"] == "per_engine"
    assert report["summaries"]["llm"]["accuracy"] is None
    assert "private host details" not in json.dumps(report)
