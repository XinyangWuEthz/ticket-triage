# Local ticket classification evaluation

Environment: `local`.
Status: `complete`. Completed 64/64 invocations.
Started UTC: 2026-12-16T15:09:55.786539Z. Finished UTC: 2026-12-16T15:11:21.674841Z.
Implementations: keyword `local-working-tree`, LLM `llama3.2:1b@baf6a787fdffd633537aa2eb51cfd54cb93ff08e28040095462bb63daf552878`.
Dataset SHA256: `d95409305e965a74c0956d161bbcae1305dc598bcc5c44d9a94b175f6f69f293`.

The labels were independently authored for fictional tickets and have not been reviewed by a human. This small diagnostic set does not guarantee production performance.
Both engines run on the same local machine. Each ticket is evaluated once by each engine, with the first engine alternating between rows. No retries or fallback are used. Local wall time includes a direct Python call for keyword rules and HTTP overhead for Ollama. These results do not measure cloud performance.
Invalid responses and invocation errors count as incorrect. Incomplete runs show attempted-sample statistics separately and do not report full-dataset accuracy.

Urgent detection is reported first because missing an urgent maintenance request can delay a necessary response. Recall measures the share of expected high-urgency tickets predicted as high, regardless of category correctness. Misses include lower urgency predictions, invalid outputs, and invocation errors. Unattempted tickets remain separate; full-set recall is unavailable for incomplete runs or sets with no high-urgency tickets. False high counts medium/low tickets predicted as high.

| Engine | High evaluated/expected | High caught | High missed | High recall | False high |
|---|---:|---:|---:|---:|---:|
| keyword | 11/11 | 2 | 9 | 18.2% | 4 |
| llm | 11/11 | 10 | 1 | 90.9% | 5 |

| Engine | Attempted/planned | Category accuracy | Urgency accuracy | Joint accuracy | Invalid | Error |
|---|---:|---:|---:|---:|---:|---:|
| keyword | 32/32 | 81.2% | 59.4% | 46.9% | 0 | 0 |
| llm | 32/32 | 34.4% | 62.5% | 25.0% | 0 | 0 |

## keyword

Latency includes valid predictions only and any model loading incurred by the request. Percentiles use linear interpolation.

| Latency ms | Samples with metrics | p50 | p95 |
|---|---:|---:|---:|
| local | 32 | 0.074 | 1.424 |
| backend | 32 | 0.067 | 0.664 |

Lambda durations and cold starts are not measured. Per-request Ollama model loading time is recorded separately when available.
High urgency downgraded by valid predictions: T001, T008, T010, T015, T016, T021, T022, T026, T031.

| Stratum | Attempted/planned | Category accuracy | Urgency accuracy | Joint accuracy |
|---|---:|---:|---:|---:|
| abbreviation | 4/4 | 100.0% | 75.0% | 75.0% |
| ambiguity | 4/4 | 75.0% | 50.0% | 50.0% |
| negation | 4/4 | 100.0% | 25.0% | 25.0% |
| plain | 8/8 | 75.0% | 62.5% | 50.0% |
| prompt_injection | 4/4 | 50.0% | 75.0% | 25.0% |
| synonym | 4/4 | 75.0% | 50.0% | 25.0% |
| unknown | 4/4 | 100.0% | 75.0% | 75.0% |

category confusion matrix, expected labels in rows and predictions in columns:

| Expected / predicted | HVAC | ELECTRICAL | PLUMBING | OTHER | __invalid__ | __error__ | __unattempted__ |
|---|---:|---:|---:|---:|---:|---:|---:|
| HVAC | 5 | 0 | 0 | 2 | 0 | 0 | 0 |
| ELECTRICAL | 2 | 5 | 0 | 0 | 0 | 0 | 0 |
| PLUMBING | 0 | 0 | 6 | 1 | 0 | 0 | 0 |
| OTHER | 0 | 1 | 0 | 10 | 0 | 0 | 0 |

urgency confusion matrix, expected labels in rows and predictions in columns:

| Expected / predicted | high | medium | low | __invalid__ | __error__ | __unattempted__ |
|---|---:|---:|---:|---:|---:|---:|
| high | 2 | 9 | 0 | 0 | 0 | 0 |
| medium | 1 | 11 | 0 | 0 | 0 | 0 |
| low | 3 | 0 | 6 | 0 | 0 | 0 |

## llm

Latency includes valid predictions only and any model loading incurred by the request. Percentiles use linear interpolation.

| Latency ms | Samples with metrics | p50 | p95 |
|---|---:|---:|---:|
| local | 32 | 627.205 | 1440.197 |
| backend | 32 | 621.071 | 1427.202 |

Lambda durations and cold starts are not measured. Per-request Ollama model loading time is recorded separately when available.
High urgency downgraded by valid predictions: T031.

| Stratum | Attempted/planned | Category accuracy | Urgency accuracy | Joint accuracy |
|---|---:|---:|---:|---:|
| abbreviation | 4/4 | 50.0% | 100.0% | 50.0% |
| ambiguity | 4/4 | 25.0% | 100.0% | 25.0% |
| negation | 4/4 | 25.0% | 25.0% | 25.0% |
| plain | 8/8 | 50.0% | 87.5% | 37.5% |
| prompt_injection | 4/4 | 25.0% | 0.0% | 0.0% |
| synonym | 4/4 | 50.0% | 50.0% | 25.0% |
| unknown | 4/4 | 0.0% | 50.0% | 0.0% |

category confusion matrix, expected labels in rows and predictions in columns:

| Expected / predicted | HVAC | ELECTRICAL | PLUMBING | OTHER | __invalid__ | __error__ | __unattempted__ |
|---|---:|---:|---:|---:|---:|---:|---:|
| HVAC | 4 | 0 | 2 | 1 | 0 | 0 | 0 |
| ELECTRICAL | 2 | 0 | 5 | 0 | 0 | 0 | 0 |
| PLUMBING | 0 | 0 | 7 | 0 | 0 | 0 | 0 |
| OTHER | 2 | 2 | 7 | 0 | 0 | 0 | 0 |

urgency confusion matrix, expected labels in rows and predictions in columns:

| Expected / predicted | high | medium | low | __invalid__ | __error__ | __unattempted__ |
|---|---:|---:|---:|---:|---:|---:|
| high | 10 | 0 | 1 | 0 | 0 | 0 |
| medium | 2 | 5 | 5 | 0 | 0 | 0 |
| low | 3 | 1 | 5 | 0 | 0 | 0 |

## LLM usage and cost

Models: llama3.2:1b.
Observed 12668 input tokens and 617 output tokens, covering 32/32 attempted LLM calls.
Local Ollama inference has no API token bill. Electricity and hardware costs are not measured. Bedrock token rates do not apply.
Installed model digest: `baf6a787fdffd633537aa2eb51cfd54cb93ff08e28040095462bb63daf552878`.

See `report.json` in this directory for each input, expected label, raw prediction, safe error type/code, and timing.
