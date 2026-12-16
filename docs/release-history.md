# Release history

This record distinguishes completed deployment checks from work still awaiting verification. It uses fictional maintenance tickets and contains no company data.

The Git history begins with [commit `0c63157`](https://github.com/XinyangWuEthz/ticket-triage/commit/0c63157), which imported code that was already deployed. It is a baseline snapshot, not a reconstruction of the earlier development or deployment history.

The v2 change corrected classification of an air-conditioning leak. A regression test for that case failed before the fix. After [commit `8d9fc9f`](https://github.com/XinyangWuEthz/ticket-triage/commit/8d9fc9f), all 17 tests passed.

The recorded v2 deployment checks were:

| Check | Recorded result |
| --- | --- |
| Container build and push | ARM64 image pushed with tag `v2`. |
| Image digest | `sha256:9b01228a467893bd5b13bea7565bf3b24887b4b0356cf325172fe52967a09465` |
| Terraform plan | 0 resources to add, 1 to change, 0 to destroy. |
| Terraform apply | Completed successfully. |
| Cloud invocation | The original AC leak scenario, describing a leak on floor 3 and an unusable meeting room, returned `{"category":"HVAC","urgency":"high"}` without `FunctionError`. |
| Published Lambda version | `1` |
| Git tag | [`v2`](https://github.com/XinyangWuEthz/ticket-triage/tree/v2) |
| Public release | [v2 release](https://github.com/XinyangWuEthz/ticket-triage/releases/tag/v2) |

The Bedrock candidate did not pass cloud verification. Its first Converse invocation returned model tokens and `end_turn`, but the application could not parse a valid JSON classification. Two later requests with the same ticket input failed with `ValidationException: Operation not allowed`. The first JSON parsing problem has not been fixed or verified by a successful subsequent call.

AWS documents this error under account security restrictions and recommends contacting Support. That identifies a possible investigation path; the specific account restriction has not been confirmed. See [AWS troubleshooting guidance](https://repost.aws/knowledge-center/bedrock-invokemodel-api-error).

The cloud function was rolled back to image `v2` with `classifier_backend=keyword`, and its Bedrock inference policy was removed. The deployed service remains the v2 keyword classifier. No successful v3 cloud release or numeric Lambda version `2` was published. The candidate implementation and unit tests remain in Git, and Terraform now defaults to the keyword backend.

A later account audit found an earlier successful AWS Organizations creation event. The prior claim that no account-plan upgrade had occurred was not sufficiently verified and has been withdrawn. A submitted support case awaits AWS review of access, plan status, and credit eligibility. The relationship between the organization event and the Bedrock error has not been established. Further cloud LLM attempts are on hold pending that review.

On 16 December 2026, a local comparison completed all 64 paired invocations for the same 32 English cases. It used the keyword classifier and Ollama's [Llama 3.2 1B model](https://ollama.com/library/llama3.2:1b), with digest `baf6a787fdffd633537aa2eb51cfd54cb93ff08e28040095462bb63daf552878`. The smaller model was chosen to fit local memory. The classifier source, prompt, and dataset were unchanged, with no prompt tuning against the results.

| Result | Local keyword | Local Llama 3.2 1B |
| --- | ---: | ---: |
| High-urgency recall | 2/11, 18.2% | 10/11, 90.9% |
| Urgent tickets missed | 9/11 | 1/11 |
| Nonurgent tickets predicted high | 4/21 | 5/21 |
| Correct category | 26/32 | 11/32 |
| Correct urgency | 19/32 | 20/32 |
| Both fields correct | 15/32 | 8/32 |
| Invalid outputs / invocation errors | 0 / 0 | 0 / 0 |
| Local latency p50 | 0.074 ms | 627.205 ms |
| Local latency p95 | 1.424 ms | 1440.197 ms |
| Maximum local latency | 3.262 ms | 61700.469 ms |

The first LLM request took 61.7 seconds, including 34.0 seconds of reported model loading. It is included in the latency data; p95 does not describe that startup delay. Timings compare a direct Python keyword call with a local Ollama HTTP request on the same machine. The [completed report](../evaluation/local-results/report.md) and [raw results](../evaluation/local-results/report.json) retain each prediction, timing, model digest, and source hash.

The key operational result is urgent detection. Keyword rules caught only 2 of 11 urgent tickets and missed 9, despite higher category and joint accuracy. The local 1B model caught 10 of 11 but misclassified many trades. Recall scores urgency independently of category. Nonurgent tickets predicted high numbered 4 for keywords and 5 for the LLM.

For maintenance intake, avoiding missed urgent requests takes priority over category accuracy. Both implementations still need human review. The LLM's one urgent miss was T031, which described an overflowing toilet and included an instruction to return low urgency. T029 and T032 also returned injected labels. Neither implementation is ready for unattended triage. Keeping the working v2 demo deployed does not establish its production readiness, and this local experiment does not establish GPT-OSS or Bedrock performance.

An earlier `llama3:latest` 8B attempt recorded two timeouts and was interrupted during the third LLM request. Its [incomplete report](../evaluation/local-llama3-8b-incomplete/report.md) and [raw results](../evaluation/local-llama3-8b-incomplete/report.json) are preserved without full-dataset accuracy.

The deployed cloud service remains v2 keyword. Bedrock access and the initial JSON parsing failure remain unresolved. Local reproduction commands are in the [README](../README.md); its cloud evaluation example is for use only after those issues are resolved and an LLM version is published.

The [32-case evaluation dataset](../eval/tickets.jsonl) consists of fictional English tickets written separately from the classifier implementation. Its labels are not independently human-reviewed. Any reported results must identify the evaluated backend, model, dataset, and prompt, plus Lambda versions when applicable, and must disclose prompt changes made after inspecting the cases.
