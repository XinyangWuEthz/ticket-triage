"""Compare local keyword rules with an already installed Ollama model.

Only http://localhost:11434 is contacted. This script does not pull models,
start servers, open ports, call AWS, or deploy resources.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts import evaluate


DEFAULT_MODEL = "llama3.2:1b"
BASE_URL = "http://localhost:11434"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class LocalOllama:
    def __init__(self):
        # Ignore environment proxies and reject redirects away from localhost.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, path: str, payload: dict | None = None) -> dict:
        if path not in ("/api/tags", "/api/chat"):
            raise ValueError("UnsupportedLocalEndpoint")
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(BASE_URL + path, data=body, headers={"Content-Type": "application/json"})
        with self.opener.open(request, timeout=180) as response:
            result = json.load(response)
        if not isinstance(result, dict):
            raise ValueError("InvalidLocalResponse")
        return result

    def installed_model(self, name: str) -> dict:
        models = self.request("/api/tags").get("models", [])
        for model in models:
            if not isinstance(model, dict) or model.get("name") != name:
                continue
            digest = model.get("digest")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("InvalidInstalledModelDigest")
            if model.get("remote_host") or model.get("remote_model") or model.get("size", 0) < 1_000_000:
                raise ValueError("LocalModelWeightsRequired")
            return {"name": name, "digest": digest, "size_bytes": model["size"]}
        raise ValueError("RequiredModelNotInstalled")


def make_invoker(keyword_classify, system_prompt: str, schema: dict, *, model: str = DEFAULT_MODEL, progress=None):
    def invoke(client, _function, version, engine, ticket):
        record = {
            "id": ticket["id"], "engine": engine, "version": version,
            "stratum": ticket["stratum"], "text": ticket["text"],
            "expected": {"category": ticket["category"], "urgency": ticket["urgency"]},
            "invoked_at_utc": evaluate.utc_now(), "status": "error",
            "prediction": None, "raw_prediction": None, "error": None,
            "api_latency_ms": None, "lambda_duration_ms": None,
            "init_duration_ms": None, "cold_start": None,
            "local_latency_ms": None, "backend_latency_ms": None,
            "backend": "local_keyword" if engine == "keyword" else "local_ollama",
        }
        if engine == "llm":
            record.update(input_tokens=None, output_tokens=None, model_id=model, model_load_ms=None)
        started = time.perf_counter()
        try:
            if engine == "keyword":
                prediction = keyword_classify(ticket["text"])
                record["backend_latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
            else:
                response = client.request("/api/chat", {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": json.dumps({"ticket_text": ticket["text"]}, ensure_ascii=False)},
                    ],
                    "stream": False,
                    "format": schema,
                    "options": {"temperature": 0, "num_predict": 512},
                })
                record["input_tokens"] = evaluate.token_count(response.get("prompt_eval_count"))
                record["output_tokens"] = evaluate.token_count(response.get("eval_count"))
                for source, target in (("total_duration", "backend_latency_ms"), ("load_duration", "model_load_ms")):
                    duration = evaluate.nonnegative_number(response.get(source))
                    record[target] = duration / 1_000_000 if duration is not None else None
                if response.get("model") != model:
                    record["error"] = {"type": "LocalModelError", "code": "UnexpectedModel"}
                    return record
                content = response.get("message", {}).get("content")
                record["raw_prediction"] = evaluate.redact_prediction(content)
                if response.get("done") is not True or response.get("done_reason") != "stop":
                    record.update(status="invalid", error={"type": "InvalidPrediction", "code": "IncompleteModelResponse"})
                    return record
                if not isinstance(content, str):
                    record.update(status="invalid", error={"type": "InvalidPrediction", "code": "InvalidContent"})
                    return record
                try:
                    prediction = evaluate.strict_json_loads(content)
                except (ValueError, TypeError):
                    record.update(status="invalid", error={"type": "InvalidPrediction", "code": "InvalidJSON"})
                    return record
            record["raw_prediction"] = evaluate.redact_prediction(prediction)
            invalid = evaluate.validate_prediction(prediction)
            if invalid:
                record.update(status="invalid", error={"type": "InvalidPrediction", "code": invalid})
            else:
                record.update(status="ok", prediction=prediction)
        except Exception as exc:
            record["error"] = evaluate.safe_exception(exc)
        finally:
            record["local_latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
        return record

    def monitored_invoke(client, function, version, engine, ticket):
        record = invoke(client, function, version, engine, ticket)
        if progress is not None:
            progress(record)
        return record

    return monitored_invoke


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL, help="exact installed model name from Ollama /api/tags; default: %(default)s")
    parser.add_argument("--dataset", type=Path, default=Path("eval/tickets.jsonl"))
    parser.add_argument("--output-dir", type=Path, default=Path("evaluation/local-results"))
    args = parser.parse_args(argv)
    try:
        tickets, digest = evaluate.load_dataset(args.dataset)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"DatasetError: {evaluate.safe_identifier(type(exc).__name__)}", file=sys.stderr)
        return 2
    metadata = {
        "started_at_utc": evaluate.utc_now(), "environment": "local",
        "function": None, "region": None,
        "versions": {"keyword": "local-working-tree", "llm": args.model},
        "dataset_sha256": digest, "dataset_size": len(tickets),
        "local_machine": {"system": platform.system(), "architecture": platform.machine(), "python": platform.python_version()},
        "local_model": {"name": args.model, "digest": None},
        "ollama_options": {"temperature": 0, "num_predict": 512},
    }
    try:
        import keyword_classifier
        from llm_classifier import RESULT_SCHEMA, SYSTEM_PROMPT

        metadata["keyword_source_sha256"] = hashlib.sha256(Path(keyword_classifier.__file__).read_bytes()).hexdigest()
        metadata["system_prompt_sha256"] = hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()
        metadata["result_schema_sha256"] = hashlib.sha256(json.dumps(RESULT_SCHEMA, sort_keys=True).encode()).hexdigest()
        client = LocalOllama()
        metadata["local_model"] = client.installed_model(args.model)
        metadata["versions"]["llm"] = args.model + "@" + metadata["local_model"]["digest"]
        completed_calls = 0

        def progress(record):
            nonlocal completed_calls
            completed_calls += 1
            print(
                f"Completed {completed_calls}/{2 * len(tickets)}: {record['id']} "
                f"{record['engine']} status={record['status']} "
                f"local_latency_ms={record['local_latency_ms']:.3f}",
                flush=True,
            )

        print(f"Evaluating {len(tickets)} tickets with installed model {args.model}, digest={metadata['local_model']['digest']}.", flush=True)
        report = evaluate.run_evaluation(
            client, tickets, "local", metadata["versions"], metadata,
            invoke=make_invoker(keyword_classifier.classify, SYSTEM_PROMPT, RESULT_SCHEMA, model=args.model, progress=progress),
        )
    except Exception as exc:
        report = evaluate.build_report(tickets, [], metadata, evaluate.safe_exception(exc))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    (args.output_dir / "report.md").write_text(evaluate.markdown_report(report), encoding="utf-8")
    print(f"Local evaluation {report['status']}: {report['completed_invocations']}/{report['planned_invocations']} calls. Reports: {args.output_dir}")
    return 0 if report["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
