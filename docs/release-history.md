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

The cloud function was rolled back to image `v2` with `classifier_backend=keyword`, and its Bedrock inference policy was removed. The deployed service remains the v2 keyword classifier. No successful v3 cloud release or numeric Lambda version `2` was published. The candidate implementation and unit tests remain in Git, and Terraform now defaults to the keyword backend. No paid-plan upgrade was performed as part of this work.

A separate local comparison with the already installed Ollama `llama3:latest` model is being prepared. It will evaluate a real local LLM on the same 32 English cases, but cannot establish the performance of GPT-OSS on Bedrock or serve as proof of a cloud LLM deployment. No local result is recorded here yet. Cloud evaluation commands in the [README](../README.md) are retained only for use after the access and parsing issues are resolved.

The [32-case evaluation dataset](../eval/tickets.jsonl) consists of fictional English tickets written separately from the classifier implementation. Its labels are not independently human-reviewed. Any reported results must identify the evaluated backend, model, dataset, and prompt, plus Lambda versions when applicable, and must disclose prompt changes made after inspecting the cases.
