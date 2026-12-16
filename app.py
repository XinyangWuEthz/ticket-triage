"""Direct Lambda entry point for keyword or Bedrock ticket classification."""

import json
import os
import time

from keyword_classifier import classify as classify_keyword

MAX_TEXT_LENGTH = 4000


def handler(event: dict, context: object) -> dict[str, str]:
    """Classify one ticket, preserving the two-field response contract."""
    if not isinstance(event, dict):
        raise ValueError("event must be a JSON object")

    text = event.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text must be a non-empty string")
    if len(text) > MAX_TEXT_LENGTH:
        raise ValueError(f"text must be at most {MAX_TEXT_LENGTH} characters")

    backend = os.environ.get("TRIAGE_BACKEND", "keyword")
    if backend == "keyword":
        start = time.perf_counter()
        result = classify_keyword(text)
        print(json.dumps({
            "backend": "keyword",
            "latency_ms": round((time.perf_counter() - start) * 1000, 3),
            "input_tokens": 0,
            "output_tokens": 0,
            "model_id": None,
        }))
        return result
    if backend == "bedrock":
        # Import the SDK only when this backend is selected.
        from llm_classifier import classify

        return classify(text)
    raise RuntimeError("TRIAGE_BACKEND must be keyword or bedrock")
