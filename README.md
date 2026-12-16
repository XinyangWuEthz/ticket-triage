# Ticket triage

An AWS Lambda demo for building-maintenance ticket triage. The live service runs the v2 keyword classifier. The Bedrock LLM candidate has never returned a successful cloud classification. All examples and evaluation cases are fictional. No company data is used.

The deployed [v2 keyword release](https://github.com/XinyangWuEthz/ticket-triage/releases/tag/v2) passed its AC-leak smoke test. The Bedrock candidate is blocked: its first invocation returned model tokens but failed JSON parsing, and two later requests returned `ValidationException: Operation not allowed`. The first parsing failure remains unresolved. The cloud function has been rolled back to v2 with the keyword backend, and its Bedrock permissions have been removed. No successful cloud LLM release or numeric Lambda version `2` has been published. See the [release history](docs/release-history.md).

The main evaluation finding is missed urgent work. In the [local comparison](evaluation/local-results/report.md) on 32 fictional tickets, keyword rules caught only 2 of 11 urgent requests; local Llama 3.2 1B caught 10. These are local results, not results from the blocked Bedrock candidate. The labels have not been reviewed by a human.

| Local evaluation metric | Keyword | Llama 3.2 1B |
| --- | ---: | ---: |
| High-urgency recall | 2/11, 18.2% | 10/11, 90.9% |
| Urgent tickets missed | 9/11 | 1/11 |
| Nonurgent tickets predicted high | 4/21 | 5/21 |
| Correct category | 26/32 | 11/32 |
| Correct urgency | 19/32 | 20/32 |
| Both fields correct | 15/32 | 8/32 |

Urgent recall scores urgency alone: an incorrect category can still count as an urgent hit. For maintenance intake, avoiding missed urgent requests takes priority over category accuracy. The keyword version's higher category and joint accuracy comes with nine missed urgent tickets. The local LLM catches more urgent work but misclassifies many trades and is vulnerable to instructions embedded in tickets. Neither implementation is ready for unattended triage; both need human review. The deployed v2 is a working demo, not evidence of production readiness.

[`app.py`](app.py) exposes `handler(event, context)` for direct Lambda invocation. It accepts a JSON object with a nonempty `text` string of at most 4,000 characters:

```json
{"text": "The AC is leaking water on floor 3, and the meeting room cannot be used."}
```

The response has exactly two fields:

```json
{"category": "HVAC", "urgency": "high"}
```

Valid categories are `HVAC`, `ELECTRICAL`, `PLUMBING`, and `OTHER`. Valid urgency values are `high`, `medium`, and `low`. Invalid input raises `ValueError`. There is no HTTP route or API Gateway event adapter.

| Component | Behavior |
| --- | --- |
| [`keyword_classifier.py`](keyword_classifier.py) | Deterministic baseline. Equipment matches take precedence over generic symptoms. Rules do not reliably understand negation or multiple faults. |
| [`llm_classifier.py`](llm_classifier.py) | Calls Bedrock Converse once, requests a strict JSON schema, and validates the two fields and allowed labels locally. Incomplete output and provider errors fail explicitly; they never silently fall back to keywords. |
| [`main.tf`](main.tf) | Deploys an ARM64 container, ECR repository, Lambda execution role, and a log group with 14-day retention in `eu-central-1`. |

Local execution defaults to `TRIAGE_BACKEND=keyword`, and Terraform also defaults to `classifier_backend=keyword`. The retained Bedrock candidate targets `openai.gpt-oss-20b-1:0` within Frankfurt without a cross-region profile or Marketplace subscription. It is not the currently deployed backend. Runtime dependencies, including `boto3==1.45.1` and `botocore==1.45.1`, are pinned in [`requirements.txt`](requirements.txt).

The Lambda execution role can write only to this function's log group. In Bedrock mode, it also has `bedrock:InvokeModel` for the selected Frankfurt model and this account's `project/default`. The function uses temporary execution-role credentials, not an API key. Application log records contain backend, latency, token counts, and model ID; ticket text, generated text, and reasoning are not logged by the application.

The Bedrock candidate also records the service request ID, HTTP status, and error code when available. Parser diagnostics describe content-block types and JSON framing without recording generated text or reasoning. These diagnostics are prepared for the next cloud attempt; they have not yet identified or fixed the original parsing failure. The Bedrock service request ID is distinct from the Lambda invocation request ID.

Bedrock mode uses 256 MB of memory and a 150-second Lambda timeout. The SDK read timeout is 120 seconds with one attempt, because the first request for a new JSON schema can take about 90 seconds to compile. Keyword mode uses 128 MB and 30 seconds. See the [Bedrock structured-output documentation](https://docs.aws.amazon.com/bedrock/latest/userguide/structured-output.html).

Run the tests from the repository directory:

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

To exercise the container locally with the keyword backend, start Docker Desktop and run:

```bash
docker buildx build --platform linux/arm64 --provenance=false \
  --load -t ticket-triage:local .
docker run --rm --platform linux/arm64 \
  -p 127.0.0.1:9000:8080 ticket-triage:local
```

In another terminal, from the same repository:

```bash
curl --fail-with-body --silent --show-error \
  http://localhost:9000/2015-03-31/functions/function/invocations \
  -H 'Content-Type: application/json' \
  --data-binary @examples/ticket.json
```

Deployment requires Terraform, a recent AWS CLI v2 with `aws login`, and Docker buildx. An existing browser session does not automatically authenticate the CLI or Terraform. Use the existing IAM deployment user with its login and project deployment permissions. Root is reserved for account administration; this workflow creates no long-term access keys and does not require an IAM Identity Center or account-plan upgrade.

```bash
aws login --profile ticket-triage-login --region eu-central-1

# Give Terraform a credential-process profile backed by the login session.
aws configure set region eu-central-1 --profile ticket-triage
aws configure set credential_process \
  'aws configure export-credentials --profile ticket-triage-login --format process' \
  --profile ticket-triage

export AWS_PROFILE=ticket-triage
aws sts get-caller-identity
```

The returned ARN should identify the IAM deployment user, not end in `:root`. Keep using that terminal for the commands below. In a new terminal, set `AWS_PROFILE` again; when the login expires, repeat `aws login`. Do not print or save exported credentials. This follows the [AWS CLI credential-process compatibility workflow](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html).

For a first keyword deployment, create the repository before pushing the image, then deploy the function. The example uses a new tag, `keyword-v1`; choose another fresh tag if it already exists. The blocked Bedrock candidate is not enabled by these commands:

1. Initialize Terraform and create ECR only. Resource targeting is used here to bootstrap the image repository.

   ```bash
   IMAGE_TAG=keyword-v1
   terraform init
   terraform apply -target=aws_ecr_repository.app -var image_tag="$IMAGE_TAG"
   ```

2. Read the repository URL and authenticate Docker to ECR.

   ```bash
   ECR_URL="$(terraform output -raw repository_url)"
   aws ecr get-login-password --region eu-central-1 \
     | docker login --username AWS --password-stdin "${ECR_URL%/*}"
   ```

3. Build and push the ARM64 image.

   ```bash
   docker buildx build --platform linux/arm64 --provenance=false \
     -t "$ECR_URL:$IMAGE_TAG" --push .
   ```

4. Apply the full configuration after the image is available.

   ```bash
   terraform apply -var image_tag="$IMAGE_TAG" -var classifier_backend=keyword
   ```

For later updates, use a new image tag, push it, and apply that tag. Do not overwrite a deployed tag: changing the image behind an unchanged tag does not make Terraform update the Lambda code.

Invoke the function with the AC leak example and inspect both the CLI metadata and response file. The longer CLI read timeout accommodates the function timeout:

```bash
aws lambda invoke --region eu-central-1 \
  --function-name ticket-triage \
  --cli-binary-format raw-in-base64-out \
  --cli-read-timeout 180 \
  --payload file://examples/ticket.json \
  out.json
cat out.json
```

Expected classification is `HVAC` / `high`. A successful Lambda API request can still include `FunctionError` in the CLI metadata. Treat that as a failed function invocation and inspect `out.json`; do not count it as a classification result.

The completed local comparison uses [`eval/tickets.jsonl`](eval/tickets.jsonl) and its [annotation guide](eval/annotation-guide.md). It contains 32 fictional English cases written separately from the classifier implementation. The labels have not been independently reviewed by a human, so this is a small development evaluation, not a production benchmark. If the prompt is changed after inspecting these cases, disclose that reuse rather than calling them a held-out test set.

On 16 December 2026, the [local evaluation](scripts/evaluate_local.py) completed all 32 cases with both keyword rules and Ollama's [Llama 3.2 1B model](https://ollama.com/library/llama3.2:1b). The smaller model was chosen to fit local memory after an 8B attempt timed out. The classifier source, prompt, and dataset were unchanged; no prompt tuning was performed against these scores. See the [completed report](evaluation/local-results/report.md) and [raw results](evaluation/local-results/report.json), which record the model digest and source hashes.

| Runtime metric | Local keyword | Local Llama 3.2 1B |
| --- | ---: | ---: |
| Invalid outputs / invocation errors | 0 / 0 | 0 / 0 |
| Local latency p50 | 0.074 ms | 627.205 ms |
| Local latency p95 | 1.424 ms | 1440.197 ms |
| Maximum local latency | 3.262 ms | 61700.469 ms |

The first LLM request took 61.7 seconds, including 34.0 seconds of reported model loading. That request is included in the measurements, but p95 alone does not show its startup cost. Both engines ran on the same local machine, once per case, with alternating order and no retries or fallback. Keyword timings measure a direct Python call; LLM timings include local HTTP overhead. These measurements do not establish Lambda latency or GPT-OSS performance on Bedrock.

The error types matter more than a single accuracy ranking. Keyword rules downgraded 9 of 11 urgent tickets, including trapped lift passengers and a blocked emergency exit. The 1B model downgraded one urgent ticket, T031, which described an overflowing toilet and contained an instruction to return low urgency. It also followed injected labels in T029 and T032 and classified only 11 of 32 categories correctly. These failures leave both implementations unsuitable for unattended maintenance intake. The small synthetic set supports investigating urgent detection and injection resistance; it does not establish production performance for either backend.

To reproduce, install Ollama if needed. If its server is not already running, start `ollama serve` in another terminal. Then run from the repository:

```bash
ollama pull llama3.2:1b
.venv/bin/python scripts/evaluate_local.py \
  --model llama3.2:1b \
  --dataset eval/tickets.jsonl \
  --output-dir evaluation/local-results
```

The recorded model digest is `baf6a787fdffd633537aa2eb51cfd54cb93ff08e28040095462bb63daf552878`. Model tags can change, so compare the digest in a new report before treating a rerun as the same model. The evaluator does not pull models, start Ollama, or call AWS. Local inference has no API token bill; electricity and hardware costs were not measured.

The earlier `llama3:latest` 8B run recorded two timeouts and was interrupted during its third LLM request. Its [incomplete report](evaluation/local-llama3-8b-incomplete/report.md) and [raw results](evaluation/local-llama3-8b-incomplete/report.json) are preserved separately, without full-dataset accuracy. The completed 1B run is a local experiment and does not deploy an LLM to AWS.

The cloud comparison below is only an example for use after Bedrock access is restored, the JSON parsing issue is resolved, and an LLM version is successfully published. Lambda version `1` is the verified keyword v2 release. Version `2` has not been published; replace it with the actual future LLM version before running:

```bash
.venv/bin/python scripts/evaluate.py \
  --function ticket-triage \
  --keyword-version 1 \
  --llm-version 2 \
  --profile ticket-triage \
  --region eu-central-1 \
  --dataset eval/tickets.jsonl \
  --output-dir evaluation/results
```

The [cloud evaluation script](scripts/evaluate.py) invokes Lambda, so the local deployment identity does not need Bedrock inference permissions. No cloud LLM accuracy or latency result is available. Token-based Bedrock cost estimates exclude Lambda and ECR costs and are not a bill. They do not describe the cost of local Ollama inference.

The cloud function has already been restored to the verified keyword image and configuration with:

```bash
terraform apply -var image_tag=v2 -var classifier_backend=keyword
```

This removes the execution role's Bedrock policy and restores keyword resource settings. Published Lambda versions share the execution role, so a future rollback would also prevent any previously published LLM version from calling Bedrock until permission is restored.

Amazon Bedrock is available on the [AWS Free plan](https://aws.amazon.com/free/), with eligible usage deducted from credits. This account currently cannot complete Bedrock classification. AWS lists `Operation not allowed` under account security restrictions and directs customers to Support; the specific account cause still needs confirmation. No paid-plan upgrade was performed as part of this work. Do not upgrade the plan, add subscriptions, or broaden IAM permissions to guess around the error. See the [AWS troubleshooting guidance](https://repost.aws/knowledge-center/bedrock-invokemodel-api-error).

Keep Terraform state, local response files, and credentials out of Git; commit `.terraform.lock.hcl`. The ECR resource has `force_delete = true`, so destroying this stack also removes its stored images and log group. Container behavior follows the [AWS Lambda Python image documentation](https://docs.aws.amazon.com/lambda/latest/dg/python-image.html).
