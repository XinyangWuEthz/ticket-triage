"""Compare two published Lambda versions on the same synthetic tickets.

This script invokes Lambda only. It never deploys resources or publishes messages.
Run from the project root; boto3 is needed only when making real AWS calls.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import re
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


CATEGORIES = ("HVAC", "ELECTRICAL", "PLUMBING", "OTHER")
URGENCIES = ("high", "medium", "low")
ERROR_COLUMNS = ("__invalid__", "__error__", "__unattempted__")
INPUT_USD_PER_MILLION = 0.09
OUTPUT_USD_PER_MILLION = 0.40
PRICED_MODEL = "openai.gpt-oss-20b-1:0"
PRICED_REGION = "eu-central-1"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def published_version(value: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]*", value):
        raise argparse.ArgumentTypeError("use a published numeric version, not an alias or $LATEST")
    return value


def load_dataset(path: Path) -> tuple[list[dict[str, str]], str]:
    raw = path.read_bytes()
    rows = []
    seen = set()
    for number, line in enumerate(raw.decode("utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise ValueError(f"invalid JSON on dataset line {number}") from None
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "text", "category", "urgency", "stratum"}
            or not all(isinstance(value, str) for value in row.values())
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", row["id"])
            or row["id"] in seen
            or not row["text"].strip()
            or row["category"] not in CATEGORIES
            or row["urgency"] not in URGENCIES
            or not re.fullmatch(r"[a-z0-9_]{1,64}", row["stratum"])
        ):
            raise ValueError(f"invalid fields on dataset line {number}")
        seen.add(row["id"])
        rows.append(row)
    if not rows:
        raise ValueError("dataset must contain at least one ticket")
    return rows, hashlib.sha256(raw).hexdigest()


def safe_identifier(value: Any, fallback: str = "UnknownError") -> str:
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", value) else fallback


def safe_exception(exc: Exception) -> dict[str, str]:
    """Keep exception types/codes only, never SDK messages, endpoints or credentials."""
    error = {"type": safe_identifier(type(exc).__name__)}
    response = getattr(exc, "response", None)
    if isinstance(response, dict) and isinstance(response.get("Error"), dict):
        error["code"] = safe_identifier(response["Error"].get("Code"))
    return error


def redact_prediction(value: Any) -> Any:
    """Retain returned predictions for review, redacting known credential/ARN forms."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            normalized = re.sub(r"[^a-z]", "", str(key).lower())
            safe_key = redact_prediction(str(key))
            if any(word in normalized for word in ("secret", "password", "token", "credential", "accesskey")):
                result[safe_key] = "[REDACTED]"
            else:
                result[safe_key] = redact_prediction(item)
        return result
    if isinstance(value, list):
        return [redact_prediction(item) for item in value]
    if isinstance(value, str):
        value = re.sub(r"arn:aws(?:-[a-z]+)*:[^\s\"'<>]+", "[REDACTED_ARN]", value)
        value = re.sub(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b", "[REDACTED_ACCESS_KEY]", value)
        return value[:4000]
    if isinstance(value, float) and not math.isfinite(value):
        return "[NON_FINITE_NUMBER]"
    return value


def nonnegative_number(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
        return float(value)
    return None


def token_count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def parse_tail(encoded: str | None) -> dict[str, Any]:
    result = {
        "backend": None,
        "backend_latency_ms": None,
        "lambda_duration_ms": None,
        "init_duration_ms": None,
        "cold_start": None,
        "input_tokens": None,
        "output_tokens": None,
        "model_id": None,
    }
    if not encoded:
        return result
    try:
        logs = base64.b64decode(encoded, validate=True).decode("utf-8", errors="replace")
    except (ValueError, TypeError):
        return result
    for line in logs.splitlines():
        if "REPORT RequestId:" in line:
            duration = re.search(r"\bDuration:\s*([0-9]+(?:\.[0-9]+)?)\s*ms", line)
            init = re.search(r"\bInit Duration:\s*([0-9]+(?:\.[0-9]+)?)\s*ms", line)
            if duration:
                result["lambda_duration_ms"] = float(duration.group(1))
                result["cold_start"] = init is not None
                result["init_duration_ms"] = float(init.group(1)) if init else None
        start = line.find("{")
        if start < 0:
            continue
        try:
            event, _ = json.JSONDecoder().raw_decode(line[start:])
            if isinstance(event, dict) and isinstance(event.get("message"), str):
                event = json.loads(event["message"])
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "platform.report":
            platform_record = event.get("record")
            metrics = platform_record.get("metrics") if isinstance(platform_record, dict) else None
            if not isinstance(metrics, dict):
                continue
            duration = nonnegative_number(metrics.get("durationMs"))
            if duration is not None:
                init = nonnegative_number(metrics.get("initDurationMs"))
                result.update(lambda_duration_ms=duration, init_duration_ms=init, cold_start=init is not None)
        if isinstance(event.get("backend"), str) and "latency_ms" in event:
            result.update(
                backend=safe_identifier(event["backend"], "unknown"),
                backend_latency_ms=nonnegative_number(event["latency_ms"]),
                input_tokens=token_count(event.get("input_tokens")),
                output_tokens=token_count(event.get("output_tokens")),
                model_id=redact_prediction(event.get("model_id")) if isinstance(event.get("model_id"), str) else None,
            )
    return result


def validate_prediction(prediction: Any) -> str | None:
    if not isinstance(prediction, dict) or set(prediction) != {"category", "urgency"}:
        return "InvalidShape"
    if not isinstance(prediction["category"], str) or prediction["category"] not in CATEGORIES:
        return "UnknownCategory"
    if not isinstance(prediction["urgency"], str) or prediction["urgency"] not in URGENCIES:
        return "UnknownUrgency"
    return None


def strict_json_loads(value: str | bytes) -> Any:
    def unique_object(pairs):
        result = {}
        for key, item in pairs:
            if key in result:
                raise ValueError("DuplicateJSONKey")
            result[key] = item
        return result

    def reject_constant(_value):
        raise ValueError("NonFiniteJSONNumber")

    return json.loads(value, object_pairs_hook=unique_object, parse_constant=reject_constant)


def invoke_once(client: Any, function: str, version: str, engine: str, ticket: dict[str, str]) -> dict[str, Any]:
    record = {
        "id": ticket["id"],
        "engine": engine,
        "version": version,
        "stratum": ticket["stratum"],
        "text": ticket["text"],
        "expected": {"category": ticket["category"], "urgency": ticket["urgency"]},
        "invoked_at_utc": utc_now(),
        "status": "error",
        "prediction": None,
        "raw_prediction": None,
        "error": None,
        "api_latency_ms": None,
        "lambda_duration_ms": None,
        "init_duration_ms": None,
        "cold_start": None,
        "backend": None,
        "backend_latency_ms": None,
    }
    if engine == "llm":
        record.update(input_tokens=None, output_tokens=None, model_id=None)
    started = time.perf_counter()
    try:
        response = client.invoke(
            FunctionName=function,
            Qualifier=version,
            InvocationType="RequestResponse",
            LogType="Tail",
            Payload=json.dumps({"text": ticket["text"]}, ensure_ascii=False).encode("utf-8"),
        )
        body = response["Payload"].read()
        record["api_latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
        metrics = parse_tail(response.get("LogResult"))
        record.update({key: value for key, value in metrics.items() if key in record})
        if response.get("StatusCode") != 200:
            record["error"] = {"type": "LambdaInvokeError", "code": "UnexpectedStatusCode"}
            return record
        if response.get("ExecutedVersion") != version:
            record["error"] = {"type": "LambdaInvokeError", "code": "UnexpectedExecutedVersion"}
            return record
        if response.get("FunctionError"):
            record["error"] = {"type": "LambdaFunctionError", "code": safe_identifier(response["FunctionError"])}
            return record
        try:
            prediction = strict_json_loads(body)
        except (ValueError, TypeError):
            record.update(status="invalid", error={"type": "InvalidPrediction", "code": "InvalidJSON"})
            record["raw_prediction"] = redact_prediction(body.decode("utf-8", errors="replace"))
            return record
        record["raw_prediction"] = redact_prediction(prediction)
        invalid = validate_prediction(prediction)
        if invalid:
            record.update(status="invalid", error={"type": "InvalidPrediction", "code": invalid})
        else:
            record.update(status="ok", prediction=prediction)
    except Exception as exc:
        record["api_latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
        record["error"] = safe_exception(exc)
    return record


def percentile(values: list[float], quantile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * quantile
    lower = math.floor(index)
    upper = math.ceil(index)
    return round(ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower), 3)


def latency_summary(records: list[dict[str, Any]], key: str) -> dict[str, Any]:
    values = [record[key] for record in records if record["status"] == "ok" and record.get(key) is not None]
    return {"sample_count": len(values), "p50": percentile(values, 0.5), "p95": percentile(values, 0.95)}


def score_records(tickets: list[dict[str, str]], records: list[dict[str, Any]], complete: bool) -> dict[str, Any]:
    counts = Counter(record["status"] for record in records)
    correct = {"category": 0, "urgency": 0, "joint": 0}
    matrices = {}
    for field, labels in (("category", CATEGORIES), ("urgency", URGENCIES)):
        matrices[field] = {truth: {prediction: 0 for prediction in labels + ERROR_COLUMNS} for truth in labels}
    indexed = {record["id"]: record for record in records}
    downgraded_high = []
    for ticket in tickets:
        record = indexed.get(ticket["id"])
        if record is None:
            for field in ("category", "urgency"):
                matrices[field][ticket[field]]["__unattempted__"] += 1
            continue
        if record["status"] != "ok":
            column = "__invalid__" if record["status"] == "invalid" else "__error__"
            for field in ("category", "urgency"):
                matrices[field][ticket[field]][column] += 1
            continue
        matches = []
        for field in ("category", "urgency"):
            prediction = record["prediction"][field]
            matrices[field][ticket[field]][prediction] += 1
            matched = prediction == ticket[field]
            correct[field] += int(matched)
            matches.append(matched)
        correct["joint"] += int(all(matches))
        if ticket["urgency"] == "high" and record["prediction"]["urgency"] != "high":
            downgraded_high.append(ticket["id"])
    attempted_accuracy = {field: count / len(records) if records else None for field, count in correct.items()}
    return {
        "expected_samples": len(tickets),
        "attempted_samples": len(records),
        "unattempted_samples": len(tickets) - len(records),
        "status_counts": {status: counts[status] for status in ("ok", "invalid", "error")},
        "correct_counts": correct,
        "accuracy": attempted_accuracy if complete and len(records) == len(tickets) else None,
        "attempted_accuracy": attempted_accuracy,
        "confusion_matrices": matrices,
        "high_urgency_downgraded_ids": downgraded_high,
    }


def build_report(tickets: list[dict[str, str]], records: list[dict[str, Any]], metadata: dict[str, Any], abort: dict[str, Any] | None) -> dict[str, Any]:
    complete = abort is None and len(records) == 2 * len(tickets)
    local = metadata.get("environment") == "local"
    summaries = {}
    for engine in ("keyword", "llm"):
        selected = [record for record in records if record["engine"] == engine]
        summary = score_records(tickets, selected, complete)
        summary["by_stratum"] = {}
        for stratum in sorted({ticket["stratum"] for ticket in tickets}):
            stratum_tickets = [ticket for ticket in tickets if ticket["stratum"] == stratum]
            stratum_records = [record for record in selected if record["stratum"] == stratum]
            detail = score_records(stratum_tickets, stratum_records, complete)
            detail.pop("confusion_matrices")
            summary["by_stratum"][stratum] = detail
        summary["latency_ms"] = {
            "scope": "valid predictions only; linear-interpolated percentiles; incurred local model loading included" if local else "valid predictions only; linear-interpolated percentiles; cold starts included",
            "api": latency_summary(selected, "api_latency_ms"),
            "lambda": latency_summary(selected, "lambda_duration_ms"),
            "backend": latency_summary(selected, "backend_latency_ms"),
        }
        if local:
            summary["latency_ms"]["local"] = latency_summary(selected, "local_latency_ms")
        summary["cold_start_count"] = sum(record["cold_start"] is True for record in selected)
        summary["cold_start_observations"] = sum(record["cold_start"] is not None for record in selected)
        summaries[engine] = summary
    llm_records = [record for record in records if record["engine"] == "llm"]
    observed = [record for record in llm_records if record.get("input_tokens") is not None and record.get("output_tokens") is not None]
    inputs = sum(record["input_tokens"] for record in observed)
    outputs = sum(record["output_tokens"] for record in observed)
    priced = bool(observed) and metadata.get("region") == PRICED_REGION and all(record.get("model_id") == PRICED_MODEL for record in observed)
    cost = {
        "pricing_status": "priced" if priced else "unpriced",
        "pricing_model": PRICED_MODEL if priced else None,
        "pricing_region": PRICED_REGION if priced else None,
        "input_usd_per_million_tokens": INPUT_USD_PER_MILLION if priced else None,
        "output_usd_per_million_tokens": OUTPUT_USD_PER_MILLION if priced else None,
        "observed_input_tokens": inputs,
        "observed_output_tokens": outputs,
        "calls_with_token_metrics": len(observed),
        "attempted_llm_calls": len(llm_records),
        "complete_token_coverage": complete and len(observed) == len(tickets),
        "estimated_usd": round((inputs * INPUT_USD_PER_MILLION + outputs * OUTPUT_USD_PER_MILLION) / 1_000_000, 8) if priced else None,
        "scope": "Estimate for observed token metrics only; excludes Lambda and ECR; not a bill. Missing metrics may omit incurred model costs." if priced else "Unpriced: token pricing is configured only for openai.gpt-oss-20b-1:0 in eu-central-1, with observed token metrics and matching model IDs. No cost estimate is applied to other models, regions, or missing metrics.",
    }
    if local:
        cost.update(
            pricing_status="not_applicable", pricing_model=None, pricing_region=None,
            input_usd_per_million_tokens=None, output_usd_per_million_tokens=None,
            estimated_usd=None, api_token_bill_usd=0,
            scope="Local Ollama inference has no API token bill. Electricity and hardware costs are not measured. Bedrock token rates do not apply.",
        )
    return {
        "schema_version": 1,
        "environment": "aws_lambda",
        **metadata,
        "finished_at_utc": utc_now(),
        "status": "complete" if complete else "incomplete",
        "abort_reason": abort,
        "planned_invocations": 2 * len(tickets),
        "completed_invocations": len(records),
        "method": {
            "invocations_per_sample_per_version": 1,
            "order": "paired sequential calls, first engine alternates by dataset row",
            "sdk_total_max_attempts": None if local else 1,
            "retry_attempts": 0,
            "log_type": None if local else "Tail",
            "latency_note": "Both engines run on the same local machine. Local wall time measures a direct Python keyword call or an Ollama HTTP request; no Lambda timings are measured." if local else "Both engines run as published versions of the same Lambda function; client and Lambda durations are separate.",
            "failure_note": "Invalid outputs and invocation errors count as incorrect. Incomplete runs have no full-dataset accuracy.",
            "raw_prediction_note": "Raw predictions are retained with known credential fields and ARN forms redacted; full service logs and exception messages are not retained.",
            "limitation": f"{len(tickets)}-sample synthetic diagnostic set with independently authored labels, not yet human reviewed; not a production performance guarantee.",
        },
        "summaries": summaries,
        "model_ids": sorted({record["model_id"] for record in llm_records if record.get("model_id")}),
        "llm_cost_estimate": cost,
        "records": records,
    }


def run_evaluation(client: Any, tickets: list[dict[str, str]], function: str, versions: dict[str, str], metadata: dict[str, Any], *, invoke=invoke_once) -> dict[str, Any]:
    records = []
    streaks = {"keyword": 0, "llm": 0}
    global_streak = 0
    abort = None
    try:
        for index, ticket in enumerate(tickets):
            order = ("keyword", "llm") if index % 2 == 0 else ("llm", "keyword")
            for engine in order:
                try:
                    record = invoke(client, function, versions[engine], engine, ticket)
                except KeyboardInterrupt:
                    abort = {
                        "type": "Interrupted",
                        "in_flight": {"id": ticket["id"], "engine": engine, "version": versions[engine]},
                    }
                    return build_report(tickets, records, metadata, abort)
                records.append(record)
                if record["status"] == "error":
                    streaks[engine] += 1
                    global_streak += 1
                else:
                    streaks[engine] = 0
                    global_streak = 0
                if global_streak >= 3 or streaks[engine] >= 3:
                    abort = {"type": "ThreeConsecutiveInvocationErrors", "engine": engine, "scope": "global" if global_streak >= 3 else "per_engine"}
                    return build_report(tickets, records, metadata, abort)
    except KeyboardInterrupt:
        abort = {"type": "Interrupted"}
    return build_report(tickets, records, metadata, abort)


def high_urgency_metrics(summary: dict[str, Any]) -> dict[str, Any]:
    """Score urgent detection independently of category correctness."""
    matrix = summary["confusion_matrices"]["urgency"]
    high = matrix["high"]
    expected = sum(high.values())
    evaluated = expected - high["__unattempted__"]
    return {
        "expected": expected,
        "evaluated": evaluated,
        "caught": high["high"],
        "missed": evaluated - high["high"],
        "recall": high["high"] / expected if summary["accuracy"] is not None and expected else None,
        "false_high": sum(matrix[urgency]["high"] for urgency in ("medium", "low")),
    }


def markdown_report(report: dict[str, Any]) -> str:
    def percent(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.1%}"

    local = report.get("environment") == "local"
    lines = [
        "# Local ticket classification evaluation" if local else "# Lambda ticket classification evaluation",
        "",
        f"Environment: `{report.get('environment', 'aws_lambda')}`.",
        f"Status: `{report['status']}`. Completed {report['completed_invocations']}/{report['planned_invocations']} invocations.",
        f"Started UTC: {report['started_at_utc']}. Finished UTC: {report['finished_at_utc']}.",
        f"Implementations: keyword `{report['versions']['keyword']}`, LLM `{report['versions']['llm']}`." if local else f"Function: `{report['function']}`. Region: `{report['region']}`. Versions: keyword `{report['versions']['keyword']}`, LLM `{report['versions']['llm']}`.",
        f"Dataset SHA256: `{report['dataset_sha256']}`.",
        "",
        "The labels were independently authored for fictional tickets and have not been reviewed by a human. This small diagnostic set does not guarantee production performance.",
        "Both engines run on the same local machine. Each ticket is evaluated once by each engine, with the first engine alternating between rows. No retries or fallback are used. Local wall time includes a direct Python call for keyword rules and HTTP overhead for Ollama. These results do not measure cloud performance." if local else "Both engines run in AWS Lambda. Each ticket is sent once to each version, with the first engine alternating between rows. SDK retries are disabled. Client and Lambda timings are reported separately.",
        "Invalid responses and invocation errors count as incorrect. Incomplete runs show attempted-sample statistics separately and do not report full-dataset accuracy.",
        "",
        "Urgent detection is reported first because missing an urgent maintenance request can delay a necessary response. Recall measures the share of expected high-urgency tickets predicted as high, regardless of category correctness. Misses include lower urgency predictions, invalid outputs, and invocation errors. Unattempted tickets remain separate; full-set recall is unavailable for incomplete runs or sets with no high-urgency tickets. False high counts medium/low tickets predicted as high.",
        "",
        "| Engine | High evaluated/expected | High caught | High missed | High recall | False high |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for engine, summary in report["summaries"].items():
        high = high_urgency_metrics(summary)
        lines.append(f"| {engine} | {high['evaluated']}/{high['expected']} | {high['caught']} | {high['missed']} | {percent(high['recall'])} | {high['false_high']} |")
    lines.extend([
        "",
        "| Engine | Attempted/planned | Category accuracy | Urgency accuracy | Joint accuracy | Invalid | Error |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for engine, summary in report["summaries"].items():
        accuracy = summary["accuracy"] or {"category": None, "urgency": None, "joint": None}
        lines.append(f"| {engine} | {summary['attempted_samples']}/{summary['expected_samples']} | {percent(accuracy['category'])} | {percent(accuracy['urgency'])} | {percent(accuracy['joint'])} | {summary['status_counts']['invalid']} | {summary['status_counts']['error']} |")
    if report["status"] != "complete":
        for engine, summary in report["summaries"].items():
            partial = summary["attempted_accuracy"]
            lines.append(f"\n{engine}, attempted samples only: category {percent(partial['category'])}, urgency {percent(partial['urgency'])}, joint {percent(partial['joint'])}.")
    if report["abort_reason"]:
        lines.extend(["", f"Abort reason: `{json.dumps(report['abort_reason'], ensure_ascii=False)}`."])
    for engine, summary in report["summaries"].items():
        latency_note = "Latency includes valid predictions only and any model loading incurred by the request. Percentiles use linear interpolation." if local else "Latency includes valid predictions only, including cold starts. Percentiles use linear interpolation."
        lines.extend(["", f"## {engine}", "", latency_note, "", "| Latency ms | Samples with metrics | p50 | p95 |", "|---|---:|---:|---:|"])
        for kind in (("local", "backend") if local else ("api", "lambda", "backend")):
            latency = summary["latency_ms"][kind]
            lines.append(f"| {kind} | {latency['sample_count']} | {latency['p50']} | {latency['p95']} |")
        runtime_note = "Lambda durations and cold starts are not measured. Per-request Ollama model loading time is recorded separately when available." if local else f"Observed cold starts: {summary['cold_start_count']}. Invocations with REPORT metrics: {summary['cold_start_observations']}."
        lines.extend(["", runtime_note, f"High urgency downgraded by valid predictions: {', '.join(summary['high_urgency_downgraded_ids']) or 'none'}.", "", "| Stratum | Attempted/planned | Category accuracy | Urgency accuracy | Joint accuracy |", "|---|---:|---:|---:|---:|"])
        for stratum, detail in summary["by_stratum"].items():
            accuracy = detail["accuracy"] or {"category": None, "urgency": None, "joint": None}
            lines.append(f"| {stratum} | {detail['attempted_samples']}/{detail['expected_samples']} | {percent(accuracy['category'])} | {percent(accuracy['urgency'])} | {percent(accuracy['joint'])} |")
        for field, matrix in summary["confusion_matrices"].items():
            columns = list(next(iter(matrix.values())))
            lines.extend(["", f"{field} confusion matrix, expected labels in rows and predictions in columns:", "", "| Expected / predicted | " + " | ".join(columns) + " |", "|---|" + "---:|" * len(columns)])
            for truth, values in matrix.items():
                lines.append("| " + truth + " | " + " | ".join(str(values[column]) for column in columns) + " |")
    cost = report["llm_cost_estimate"]
    lines.extend(["", "## LLM usage and cost", "", f"Models: {', '.join(report['model_ids']) or 'not observed'}.", f"Observed {cost['observed_input_tokens']} input tokens and {cost['observed_output_tokens']} output tokens, covering {cost['calls_with_token_metrics']}/{cost['attempted_llm_calls']} attempted LLM calls."])
    if local:
        lines.extend([cost["scope"], f"Installed model digest: `{report.get('local_model', {}).get('digest', 'unavailable')}`."])
    elif cost["pricing_status"] == "priced":
        lines.extend([f"At $0.09 per million input tokens and $0.40 per million output tokens, the observed usage estimate is {('$' + format(cost['estimated_usd'], '.8f')) if cost['estimated_usd'] is not None else 'unavailable'}.", "This estimate excludes Lambda and ECR and is not a bill. Missing logs and failed calls may omit incurred model costs."])
    else:
        lines.append(cost["scope"])
    lines.extend(["", "See `report.json` in this directory for each input, expected label, raw prediction, safe error type/code, and timing.", ""])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--function", default="ticket-triage")
    parser.add_argument("--keyword-version", type=published_version, required=True)
    parser.add_argument("--llm-version", type=published_version, required=True)
    parser.add_argument("--profile", default="ticket-triage")
    parser.add_argument("--region", default="eu-central-1")
    parser.add_argument("--dataset", type=Path, default=Path("eval/tickets.jsonl"))
    parser.add_argument("--output-dir", type=Path, default=Path("evaluation/results"))
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", args.function):
        parser.error("--function must be a plain Lambda function name, not an ARN")
    if args.keyword_version == args.llm_version:
        parser.error("choose two different published versions")
    try:
        tickets, digest = load_dataset(args.dataset)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"DatasetError: {safe_identifier(type(exc).__name__)}", file=sys.stderr)
        return 2
    metadata = {
        "started_at_utc": utc_now(),
        "function": args.function,
        "region": args.region,
        "versions": {"keyword": args.keyword_version, "llm": args.llm_version},
        "dataset_sha256": digest,
        "dataset_size": len(tickets),
    }
    try:
        import boto3
        from botocore.config import Config

        client = boto3.Session(profile_name=args.profile, region_name=args.region).client(
            "lambda",
            config=Config(retries={"total_max_attempts": 1}, connect_timeout=5, read_timeout=180),
        )
        report = run_evaluation(client, tickets, args.function, metadata["versions"], metadata)
    except Exception as exc:
        report = build_report(tickets, [], metadata, safe_exception(exc))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    (args.output_dir / "report.md").write_text(markdown_report(report), encoding="utf-8")
    print(f"Evaluation {report['status']}: {report['completed_invocations']}/{report['planned_invocations']} invocations. Reports: {args.output_dir}")
    return 0 if report["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
