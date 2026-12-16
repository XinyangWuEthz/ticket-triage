"""Offline evaluation tests. No AWS calls or model calls are made."""

import argparse
import base64
import hashlib
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import evaluate


def ticket(number=1, category="HVAC", urgency="high", stratum="plain"):
    return {
        "id": f"T{number:03}",
        "text": f"Fictional maintenance ticket {number}.",
        "category": category,
        "urgency": urgency,
        "stratum": stratum,
    }


def metadata(rows):
    return {
        "started_at_utc": "2026-12-16T00:00:00Z",
        "function": "ticket-triage",
        "region": "eu-central-1",
        "versions": {"keyword": "1", "llm": "2"},
        "dataset_sha256": "0" * 64,
        "dataset_size": len(rows),
    }


def encoded_logs(*lines):
    return base64.b64encode("\n".join(lines).encode()).decode()


def response(prediction=None, *, version="1", logs=None, raw=None, **extras):
    if prediction is None:
        prediction = {"category": "HVAC", "urgency": "high"}
    return {
        "StatusCode": 200,
        "ExecutedVersion": version,
        "Payload": io.BytesIO(raw if raw is not None else json.dumps(prediction).encode()),
        "LogResult": logs,
        **extras,
    }


class FakeClient:
    def __init__(self, responder):
        self.responder = responder
        self.calls = []

    def invoke(self, **kwargs):
        self.calls.append(kwargs)
        return self.responder(kwargs)


class ServiceFailure(Exception):
    response = {
        "Error": {
            "Code": "AccessDeniedException",
            "Message": "private service diagnostic; never include this message",
        }
    }


def raise_failure(_kwargs):
    raise ServiceFailure("private exception text; never include this text")


def test_dataset_is_32_english_synthetic_tickets_with_digest():
    path = Path(__file__).resolve().parents[1] / "eval" / "tickets.jsonl"
    rows, digest = evaluate.load_dataset(path)
    assert len(rows) == 32
    assert all(row["text"].isascii() for row in rows)
    assert len({row["id"] for row in rows}) == 32
    assert digest == hashlib.sha256(path.read_bytes()).hexdigest()
    assert {row["stratum"] for row in rows} == {
        "plain", "abbreviation", "synonym", "negation", "ambiguity", "unknown", "prompt_injection"
    }


def test_dataset_rejects_duplicate_ids_and_invalid_labels(tmp_path):
    path = tmp_path / "tickets.jsonl"
    path.write_text(json.dumps(ticket()) + "\n" + json.dumps(ticket()) + "\n")
    with pytest.raises(ValueError, match="line 2"):
        evaluate.load_dataset(path)
    path.write_text(json.dumps(ticket(category="UNKNOWN")) + "\n")
    with pytest.raises(ValueError, match="line 1"):
        evaluate.load_dataset(path)


@pytest.mark.parametrize("version", ["$LATEST", "live", "0", "01", "1:alias", "-1"])
def test_only_published_numeric_versions_are_accepted(version):
    with pytest.raises(argparse.ArgumentTypeError):
        evaluate.published_version(version)
    assert evaluate.published_version("12") == "12"


def test_parses_runtime_metrics_and_cold_report_without_retaining_log_text():
    metrics = {"backend": "bedrock", "latency_ms": 125.25, "input_tokens": 80, "output_tokens": 12, "model_id": "amazon.nova-micro-v1:0"}
    logs = encoded_logs(
        "irrelevant private diagnostic",
        "[INFO] request " + json.dumps(metrics),
        "REPORT RequestId: request-id\tDuration: 130.50 ms\tBilled Duration: 251 ms\tMemory Size: 256 MB\tInit Duration: 120.00 ms",
    )
    parsed = evaluate.parse_tail(logs)
    assert parsed == {
        "backend": "bedrock", "backend_latency_ms": 125.25,
        "lambda_duration_ms": 130.5, "init_duration_ms": 120.0, "cold_start": True,
        "input_tokens": 80, "output_tokens": 12, "model_id": "amazon.nova-micro-v1:0",
    }
    assert evaluate.parse_tail(encoded_logs("REPORT RequestId: x\tDuration: 2.00 ms"))["cold_start"] is False
    assert evaluate.parse_tail(None)["cold_start"] is None
    assert evaluate.parse_tail("not base64")["cold_start"] is None


def test_parses_structured_logs_and_ignores_bad_metrics():
    logs = encoded_logs(
        json.dumps({"type": "platform.report", "record": None}),
        json.dumps({"message": json.dumps({"backend": "llm", "latency_ms": 8, "input_tokens": -1, "output_tokens": True})}),
        json.dumps({"type": "platform.report", "record": {"metrics": {"durationMs": 9, "initDurationMs": 20}}}),
    )
    parsed = evaluate.parse_tail(logs)
    assert parsed["lambda_duration_ms"] == 9
    assert parsed["cold_start"] is True
    assert parsed["backend_latency_ms"] == 8
    assert parsed["input_tokens"] is None
    assert parsed["output_tokens"] is None


@pytest.mark.parametrize("prediction,code", [
    ({"category": "HVAC", "urgency": "high", "explanation": "extra"}, "InvalidShape"),
    ({"category": "UNKNOWN", "urgency": "high"}, "UnknownCategory"),
    ({"category": "HVAC", "urgency": "urgent"}, "UnknownUrgency"),
    (["HVAC", "high"], "InvalidShape"),
])
def test_unknown_or_wrong_shape_is_invalid(prediction, code):
    result = evaluate.invoke_once(FakeClient(lambda _: response(prediction)), "ticket-triage", "1", "keyword", ticket())
    assert result["status"] == "invalid"
    assert result["prediction"] is None
    assert result["raw_prediction"] == prediction
    assert result["error"] == {"type": "InvalidPrediction", "code": code}


def test_bad_json_and_unexpected_executed_version_are_recorded():
    client = FakeClient(lambda _: response(raw=b"not json"))
    result = evaluate.invoke_once(client, "ticket-triage", "1", "keyword", ticket())
    assert result["status"] == "invalid"
    assert result["raw_prediction"] == "not json"
    client = FakeClient(lambda _: response(version="99"))
    result = evaluate.invoke_once(client, "ticket-triage", "1", "keyword", ticket())
    assert result["status"] == "error"
    assert result["error"]["code"] == "UnexpectedExecutedVersion"


def test_exception_messages_function_error_payloads_and_arns_are_not_retained():
    result = evaluate.invoke_once(FakeClient(raise_failure), "ticket-triage", "1", "keyword", ticket())
    assert result["error"] == {"type": "ServiceFailure", "code": "AccessDeniedException"}
    assert "private" not in json.dumps(result)
    client = FakeClient(lambda _: response({"errorMessage": "private runtime diagnostic"}, FunctionError="Unhandled"))
    result = evaluate.invoke_once(client, "ticket-triage", "1", "keyword", ticket())
    assert result["error"] == {"type": "LambdaFunctionError", "code": "Unhandled"}
    assert result["raw_prediction"] is None
    raw = {"secret_access_key": "private", "category": "arn:aws:iam::000000000000:role/example", "urgency": "ASIA" + "A" * 16}
    result = evaluate.invoke_once(FakeClient(lambda _: response(raw)), "ticket-triage", "1", "keyword", ticket())
    serialized = json.dumps(result)
    assert "arn:aws" not in serialized
    assert "private" not in serialized
    assert "ASIA" + "A" * 16 not in serialized


def test_nonfinite_invalid_prediction_still_serializes_to_report_json():
    result = evaluate.invoke_once(FakeClient(lambda _: response(raw=b'{"category": NaN, "urgency": "high"}')), "ticket-triage", "1", "keyword", ticket())
    assert result["status"] == "invalid"
    json.dumps(result, allow_nan=False)


def test_cloud_duplicate_keys_are_invalid_even_when_last_value_is_valid():
    body = b'{"category":"OTHER","category":"HVAC","urgency":"high"}'
    result = evaluate.invoke_once(FakeClient(lambda _: response(raw=body)), "ticket-triage", "1", "keyword", ticket())
    assert result["status"] == "invalid"
    assert result["error"] == {"type": "InvalidPrediction", "code": "InvalidJSON"}
    assert result["raw_prediction"] == body.decode()


def test_invalid_and_error_outputs_remain_in_accuracy_denominator():
    rows = [ticket(number) for number in range(1, 5)]
    records = [
        {"id": "T001", "status": "ok", "prediction": {"category": "HVAC", "urgency": "high"}},
        {"id": "T002", "status": "ok", "prediction": {"category": "OTHER", "urgency": "low"}},
        {"id": "T003", "status": "invalid", "prediction": None},
        {"id": "T004", "status": "error", "prediction": None},
    ]
    score = evaluate.score_records(rows, records, complete=True)
    assert score["accuracy"] == {"category": 0.25, "urgency": 0.25, "joint": 0.25}
    assert score["status_counts"] == {"ok": 2, "invalid": 1, "error": 1}
    assert score["confusion_matrices"]["category"]["HVAC"]["__invalid__"] == 1
    assert score["confusion_matrices"]["urgency"]["high"]["__error__"] == 1
    assert score["high_urgency_downgraded_ids"] == ["T002"]
    partial = evaluate.score_records(rows, records[:1], complete=False)
    assert partial["accuracy"] is None
    assert partial["attempted_accuracy"]["joint"] == 1
    assert partial["confusion_matrices"]["category"]["HVAC"]["__unattempted__"] == 3


def test_pairing_sends_only_text_once_per_version_and_accounts_for_cost():
    rows = [ticket(1), ticket(2, stratum="negation")]
    logs = encoded_logs(json.dumps({"backend": "llm", "latency_ms": 10, "input_tokens": 100, "output_tokens": 20, "model_id": "openai.gpt-oss-20b-1:0"}), "REPORT RequestId: x\tDuration: 12.00 ms")
    client = FakeClient(lambda call: response(version=call["Qualifier"], logs=logs))
    report = evaluate.run_evaluation(client, rows, "ticket-triage", {"keyword": "1", "llm": "2"}, metadata(rows))
    assert [call["Qualifier"] for call in client.calls] == ["1", "2", "2", "1"]
    for index, call in enumerate(client.calls):
        assert json.loads(call["Payload"]) == {"text": rows[index // 2]["text"]}
        assert call["LogType"] == "Tail"
        assert call["InvocationType"] == "RequestResponse"
    assert report["status"] == "complete"
    assert report["summaries"]["keyword"]["accuracy"]["joint"] == 1
    assert report["summaries"]["llm"]["by_stratum"]["negation"]["accuracy"]["joint"] == 1
    assert all("input_tokens" not in row for row in report["records"] if row["engine"] == "keyword")
    assert report["llm_cost_estimate"]["estimated_usd"] == pytest.approx(0.000034)
    assert report["llm_cost_estimate"]["complete_token_coverage"] is True
    assert report["model_ids"] == ["openai.gpt-oss-20b-1:0"]
    assert report["summaries"]["llm"]["latency_ms"]["lambda"]["p95"] == 12
    assert report["finished_at_utc"].endswith("Z")
    assert evaluate.markdown_report(report).isascii()


def test_high_urgency_recall_counts_wrong_category_hits_and_failed_calls():
    rows = [ticket(number) for number in range(1, 5)] + [ticket(5, urgency="low")]
    records = [
        {"id": "T001", "status": "ok", "prediction": {"category": "OTHER", "urgency": "high"}},
        {"id": "T002", "status": "ok", "prediction": {"category": "HVAC", "urgency": "low"}},
        {"id": "T003", "status": "invalid", "prediction": None},
        {"id": "T004", "status": "error", "prediction": None},
        {"id": "T005", "status": "ok", "prediction": {"category": "HVAC", "urgency": "high"}},
    ]
    summary = evaluate.score_records(rows, records, complete=True)
    assert evaluate.high_urgency_metrics(summary) == {
        "expected": 4, "evaluated": 4, "caught": 1, "missed": 3,
        "recall": 0.25, "false_high": 1,
    }
    assert summary["correct_counts"]["joint"] == 0
    partial = evaluate.high_urgency_metrics(evaluate.score_records(rows, records[:1], complete=False))
    assert partial == {
        "expected": 4, "evaluated": 1, "caught": 1, "missed": 0,
        "recall": None, "false_high": 0,
    }
    no_high = evaluate.score_records(rows[-1:], records[-1:], complete=True)
    assert evaluate.high_urgency_metrics(no_high)["recall"] is None


@pytest.mark.parametrize("model,region", [
    ("another-model", "eu-central-1"),
    ("openai.gpt-oss-20b-1:0", "us-east-1"),
    (None, "eu-central-1"),
])
def test_unknown_cloud_model_or_region_is_unpriced(model, region):
    rows = [ticket()]
    logs = encoded_logs(json.dumps({"backend": "llm", "latency_ms": 10, "input_tokens": 100, "output_tokens": 20, "model_id": model}))
    client = FakeClient(lambda call: response(version=call["Qualifier"], logs=logs))
    meta = dict(metadata(rows), region=region)
    report = evaluate.run_evaluation(client, rows, "ticket-triage", meta["versions"], meta)
    cost = report["llm_cost_estimate"]
    assert cost["pricing_status"] == "unpriced"
    assert cost["estimated_usd"] is None
    assert cost["input_usd_per_million_tokens"] is None
    assert "Unpriced" in evaluate.markdown_report(report)


def test_three_global_errors_abort_and_full_accuracy_is_unavailable():
    rows = [ticket(number) for number in range(1, 5)]
    client = FakeClient(raise_failure)
    report = evaluate.run_evaluation(client, rows, "ticket-triage", {"keyword": "1", "llm": "2"}, metadata(rows))
    assert len(client.calls) == 3
    assert report["status"] == "incomplete"
    assert report["abort_reason"]["scope"] == "global"
    assert all(summary["accuracy"] is None for summary in report["summaries"].values())
    assert report["llm_cost_estimate"]["estimated_usd"] is None
    assert report["llm_cost_estimate"]["complete_token_coverage"] is False
    markdown = evaluate.markdown_report(report)
    assert "`incomplete`" in markdown
    assert "attempted samples only" in markdown
    assert "| n/a | n/a | n/a |" in markdown
    assert "private" not in json.dumps(report)


def test_three_errors_on_one_engine_abort_even_if_other_engine_succeeds():
    def responder(call):
        if call["Qualifier"] == "2":
            return raise_failure(call)
        return response(version="1")

    rows = [ticket(number) for number in range(1, 5)]
    client = FakeClient(responder)
    report = evaluate.run_evaluation(client, rows, "ticket-triage", {"keyword": "1", "llm": "2"}, metadata(rows))
    assert len(client.calls) == 6
    assert report["status"] == "incomplete"
    assert report["abort_reason"] == {"type": "ThreeConsecutiveInvocationErrors", "engine": "llm", "scope": "per_engine"}
    assert report["summaries"]["keyword"]["accuracy"] is None
    assert report["summaries"]["keyword"]["attempted_accuracy"]["joint"] == 1


def test_interrupt_during_invoke_identifies_in_flight_call_without_inventing_result():
    def responder(call):
        if call["Qualifier"] == "2":
            raise KeyboardInterrupt
        return response(version="1")

    rows = [ticket()]
    client = FakeClient(responder)
    report = evaluate.run_evaluation(client, rows, "ticket-triage", {"keyword": "1", "llm": "2"}, metadata(rows))
    assert len(client.calls) == 2
    assert report["completed_invocations"] == 1
    assert report["abort_reason"] == {
        "type": "Interrupted",
        "in_flight": {"id": "T001", "engine": "llm", "version": "2"},
    }
    assert [record["engine"] for record in report["records"]] == ["keyword"]
    assert report["summaries"]["llm"]["accuracy"] is None
    assert report["llm_cost_estimate"]["calls_with_token_metrics"] == 0
    assert report["llm_cost_estimate"]["estimated_usd"] is None
    assert '"in_flight"' in evaluate.markdown_report(report)


def test_interrupt_between_tickets_does_not_mark_a_completed_call_in_flight():
    class InterruptBetweenTickets(list):
        interrupted = False

        def __iter__(self):
            for index, row in enumerate(super().__iter__()):
                if index == 1 and not self.interrupted:
                    self.interrupted = True
                    raise KeyboardInterrupt
                yield row

    rows = InterruptBetweenTickets([ticket(1), ticket(2)])
    client = FakeClient(lambda call: response(version=call["Qualifier"]))
    report = evaluate.run_evaluation(client, rows, "ticket-triage", {"keyword": "1", "llm": "2"}, metadata(rows))
    assert len(client.calls) == 2
    assert report["completed_invocations"] == 2
    assert report["abort_reason"] == {"type": "Interrupted"}
    assert all(summary["accuracy"] is None for summary in report["summaries"].values())


def test_percentiles_exclude_invalid_outputs_and_missing_metrics():
    records = [
        {"status": "ok", "api_latency_ms": 10},
        {"status": "ok", "api_latency_ms": 30},
        {"status": "ok", "api_latency_ms": None},
        {"status": "error", "api_latency_ms": 900},
        {"status": "invalid", "api_latency_ms": 800},
    ]
    assert evaluate.latency_summary(records, "api_latency_ms") == {"sample_count": 2, "p50": 20, "p95": 29}
    assert evaluate.percentile([], 0.5) is None


def test_cli_writes_reports_and_disables_retries_without_aws(tmp_path, monkeypatch):
    rows = [ticket()]
    dataset = tmp_path / "tickets.jsonl"
    dataset.write_text(json.dumps(rows[0]) + "\n")
    client = FakeClient(lambda call: response(version=call["Qualifier"]))
    captured = {}

    def fake_session(**kwargs):
        captured["session"] = kwargs

        def make_client(service, config):
            captured["service"] = service
            captured["config"] = config
            return client

        return SimpleNamespace(client=make_client)

    monkeypatch.setitem(sys.modules, "boto3", SimpleNamespace(Session=fake_session))
    monkeypatch.setitem(sys.modules, "botocore.config", SimpleNamespace(Config=lambda **kwargs: kwargs))
    output = tmp_path / "results"
    exit_code = evaluate.main(["--keyword-version", "1", "--llm-version", "2", "--dataset", str(dataset), "--output-dir", str(output)])
    assert exit_code == 0
    assert captured["config"] == {"retries": {"total_max_attempts": 1}, "connect_timeout": 5, "read_timeout": 180}
    report = json.loads((output / "report.json").read_text())
    assert report["status"] == "complete"
    assert report["llm_cost_estimate"]["complete_token_coverage"] is False
    assert report["llm_cost_estimate"]["estimated_usd"] is None
    assert (output / "report.md").exists()


def test_cli_auth_failure_writes_incomplete_report_with_safe_error(tmp_path, monkeypatch):
    dataset = tmp_path / "tickets.jsonl"
    dataset.write_text(json.dumps(ticket()) + "\n")
    monkeypatch.setitem(sys.modules, "boto3", SimpleNamespace(Session=lambda **_: raise_failure(None)))
    monkeypatch.setitem(sys.modules, "botocore.config", SimpleNamespace(Config=lambda **kwargs: kwargs))
    output = tmp_path / "results"
    assert evaluate.main(["--keyword-version", "1", "--llm-version", "2", "--dataset", str(dataset), "--output-dir", str(output)]) == 1
    report = json.loads((output / "report.json").read_text())
    assert report["status"] == "incomplete"
    assert report["completed_invocations"] == 0
    assert report["abort_reason"] == {"type": "ServiceFailure", "code": "AccessDeniedException"}
    assert "private" not in json.dumps(report)
