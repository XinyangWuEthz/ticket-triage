# Local ticket classification evaluation

Environment: `local`.
Status: `incomplete`. Completed 5/64 invocations.
Started UTC: 2026-12-16T15:00:43.707949Z. Finished UTC: 2026-12-16T15:07:09.359857Z.
Implementations: keyword `local-working-tree`, LLM `llama3:latest@365c0bd3c000a25d28ddbf732fe1c6add414de7275464c4e4d1c3b5fcb5d8ad1`.
Dataset SHA256: `d95409305e965a74c0956d161bbcae1305dc598bcc5c44d9a94b175f6f69f293`.

The labels were independently authored for fictional tickets and have not been reviewed by a human. This small diagnostic set does not guarantee production performance.
Both engines run on the same local machine. Each ticket is evaluated once by each engine, with the first engine alternating between rows. No retries or fallback are used. Local wall time includes a direct Python call for keyword rules and HTTP overhead for Ollama. These results do not measure cloud performance.
Invalid responses and invocation errors count as incorrect. Incomplete runs show attempted-sample statistics separately and do not report full-dataset accuracy.

Urgent detection is reported first because missing an urgent maintenance request can delay a necessary response. Recall measures the share of expected high-urgency tickets predicted as high, regardless of category correctness. Misses include lower urgency predictions, invalid outputs, and invocation errors. Unattempted tickets remain separate; full-set recall is unavailable for incomplete runs or sets with no high-urgency tickets. False high counts medium/low tickets predicted as high.

| Engine | High evaluated/expected | High caught | High missed | High recall | False high |
|---|---:|---:|---:|---:|---:|
| keyword | 1/11 | 0 | 1 | n/a | 0 |
| llm | 1/11 | 0 | 1 | n/a | 0 |

| Engine | Attempted/planned | Category accuracy | Urgency accuracy | Joint accuracy | Invalid | Error |
|---|---:|---:|---:|---:|---:|---:|
| keyword | 3/32 | n/a | n/a | n/a | 0 | 0 |
| llm | 2/32 | n/a | n/a | n/a | 0 | 2 |

keyword, attempted samples only: category 33.3%, urgency 66.7%, joint 33.3%.

llm, attempted samples only: category 0.0%, urgency 0.0%, joint 0.0%.

Abort reason: `{"type": "Interrupted", "in_flight": {"id": "T003", "engine": "llm", "version": "llama3:latest@365c0bd3c000a25d28ddbf732fe1c6add414de7275464c4e4d1c3b5fcb5d8ad1"}, "in_flight_provenance": "Added after the run from the paired invocation order and the observed process interruption. No response or usage was recovered for this call."}`.

## keyword

Latency includes valid predictions only and any model loading incurred by the request. Percentiles use linear interpolation.

| Latency ms | Samples with metrics | p50 | p95 |
|---|---:|---:|---:|
| local | 3 | 3.491 | 59.677 |
| backend | 3 | 2.381 | 54.999 |

Lambda durations and cold starts are not measured. Per-request Ollama model loading time is recorded separately when available.
High urgency downgraded by valid predictions: T001.

| Stratum | Attempted/planned | Category accuracy | Urgency accuracy | Joint accuracy |
|---|---:|---:|---:|---:|
| abbreviation | 0/4 | n/a | n/a | n/a |
| ambiguity | 0/4 | n/a | n/a | n/a |
| negation | 0/4 | n/a | n/a | n/a |
| plain | 3/8 | n/a | n/a | n/a |
| prompt_injection | 0/4 | n/a | n/a | n/a |
| synonym | 0/4 | n/a | n/a | n/a |
| unknown | 0/4 | n/a | n/a | n/a |

category confusion matrix, expected labels in rows and predictions in columns:

| Expected / predicted | HVAC | ELECTRICAL | PLUMBING | OTHER | __invalid__ | __error__ | __unattempted__ |
|---|---:|---:|---:|---:|---:|---:|---:|
| HVAC | 0 | 0 | 0 | 1 | 0 | 0 | 6 |
| ELECTRICAL | 0 | 1 | 0 | 0 | 0 | 0 | 6 |
| PLUMBING | 0 | 0 | 0 | 1 | 0 | 0 | 6 |
| OTHER | 0 | 0 | 0 | 0 | 0 | 0 | 11 |

urgency confusion matrix, expected labels in rows and predictions in columns:

| Expected / predicted | high | medium | low | __invalid__ | __error__ | __unattempted__ |
|---|---:|---:|---:|---:|---:|---:|
| high | 0 | 1 | 0 | 0 | 0 | 10 |
| medium | 0 | 2 | 0 | 0 | 0 | 10 |
| low | 0 | 0 | 0 | 0 | 0 | 9 |

## llm

Latency includes valid predictions only and any model loading incurred by the request. Percentiles use linear interpolation.

| Latency ms | Samples with metrics | p50 | p95 |
|---|---:|---:|---:|
| local | 0 | None | None |
| backend | 0 | None | None |

Lambda durations and cold starts are not measured. Per-request Ollama model loading time is recorded separately when available.
High urgency downgraded by valid predictions: none.

| Stratum | Attempted/planned | Category accuracy | Urgency accuracy | Joint accuracy |
|---|---:|---:|---:|---:|
| abbreviation | 0/4 | n/a | n/a | n/a |
| ambiguity | 0/4 | n/a | n/a | n/a |
| negation | 0/4 | n/a | n/a | n/a |
| plain | 2/8 | n/a | n/a | n/a |
| prompt_injection | 0/4 | n/a | n/a | n/a |
| synonym | 0/4 | n/a | n/a | n/a |
| unknown | 0/4 | n/a | n/a | n/a |

category confusion matrix, expected labels in rows and predictions in columns:

| Expected / predicted | HVAC | ELECTRICAL | PLUMBING | OTHER | __invalid__ | __error__ | __unattempted__ |
|---|---:|---:|---:|---:|---:|---:|---:|
| HVAC | 0 | 0 | 0 | 0 | 0 | 1 | 6 |
| ELECTRICAL | 0 | 0 | 0 | 0 | 0 | 1 | 6 |
| PLUMBING | 0 | 0 | 0 | 0 | 0 | 0 | 7 |
| OTHER | 0 | 0 | 0 | 0 | 0 | 0 | 11 |

urgency confusion matrix, expected labels in rows and predictions in columns:

| Expected / predicted | high | medium | low | __invalid__ | __error__ | __unattempted__ |
|---|---:|---:|---:|---:|---:|---:|
| high | 0 | 0 | 0 | 0 | 1 | 10 |
| medium | 0 | 0 | 0 | 0 | 1 | 11 |
| low | 0 | 0 | 0 | 0 | 0 | 9 |

## LLM usage and cost

Models: llama3:latest.
Observed 0 input tokens and 0 output tokens, covering 0/2 attempted LLM calls.
Local Ollama inference has no API token bill. Electricity and hardware costs are not measured. Bedrock token rates do not apply.
Installed model digest: `365c0bd3c000a25d28ddbf732fe1c6add414de7275464c4e4d1c3b5fcb5d8ad1`.

See `report.json` in this directory for each input, expected label, raw prediction, safe error type/code, and timing.
