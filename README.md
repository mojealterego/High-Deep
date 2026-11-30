# High-Deep
A modular DeepSeek-derived engineering platform, not a merged neural checkpoint.

## Reproducible upstream workspace
47 pinned Git submodules, grouped by responsibility. Each retains its upstream license and origin. Some repositories have no explicit root license; public visibility is not permission to redistribute. They are referenced rather than vendored pending license review. Recursive initialization of nested dependencies is a separate trust decision.

```sh
git clone https://github.com/mojealterego/High-Deep.git
cd High-Deep
git submodule update --init
python3 -m unittest discover -s tests -v
python3 -m highdeep inventory
```

Run text inference with a trusted operator-supplied configuration containing a JSON array of backend objects. Fields: name, hardware (cpu/cuda/ascend/remote), capabilities (chat/code/math/reasoning), endpoint (HTTPS origin or explicit loopback HTTP), model, max_tokens, priority (lower wins), optional token_env. Backend servers and model weights must be installed separately. No automatic execution of upstream scripts.

```sh
python3 -m highdeep run --config backends.json --capability reasoning --max-tokens 256 "Solve 2+2"
```

The control plane uses only Python 3.10+ standard library. The adapter implements non-streaming OpenAI-compatible chat completions. Hardware labels describe configured backends, not verified accelerator support. Configuration is trusted operator input; do not accept it from remote clients. No redirects, dynamic tools or shell execution. Per-socket timeout is not a strict overall request deadline. Do not expose this CLI directly as a multi-tenant service.

See docs/ROADMAP.md and docs/source-bom.cdx.json. The latter inventories pinned source projects, not their resolved transitive dependencies.

## Durable queue

```sh
python3 -m highdeep submit --db jobs.db --tenant local --key example-1 "Solve 2+2"
python3 -m highdeep work --db jobs.db --tenant local --worker local-1 --config backends.json
# Use the job identifier printed by submit:
python3 -m highdeep status --db jobs.db --tenant local JOB_ID
```

The SQLite queue provides atomic claims, tenant-scoped idempotency, bounded attempts after lease expiration, and fenced completion. Worker processes can execute concurrently. Tenant identifiers are operator-supplied, not authenticated identities; do not expose this to untrusted callers. Crash recovery is at-least-once execution, not exactly-once external inference. Store the database on a local filesystem with restrictive permissions; payloads and results are not encrypted by this module. Explicit inference failures are terminal, and expired claims are recovered on subsequent polling.

## Durable workflow orchestration

Run a bounded dependency graph using the same queue and worker:

```sh
FLOW=$(python3 -m highdeep flow-submit --db jobs.db --tenant local --key math-1 --budget 144 --plan examples/workflow.json)
python3 -m highdeep flow-tick --db jobs.db --tenant local "$FLOW"
python3 -m highdeep work --db jobs.db --tenant local --worker local-1 --config backends.json
python3 -m highdeep flow-tick --db jobs.db --tenant local "$FLOW"
python3 -m highdeep flow-status --db jobs.db --tenant local "$FLOW"
```

Repeat tick and worker polling until the workflow reaches succeeded or failed.
Workflow graphs contain at most 32 steps. Each node is scheduled atomically with
its queue record, after all dependencies succeed. Failed dependencies block
descendants; independent branches can finish. Exact-match output gates are
deterministic acceptance checks, not mathematical proofs or guarantees of
semantic correctness. Dependency text is serialized as untrusted data, but
this does not eliminate prompt injection. No tool execution is enabled.
The budget bounds requested generation tokens across workflow nodes, not input
tokens, actual backend usage or billing. Workflow jobs have one lease attempt;
an expired running job fails closed. This deliberately avoids automatic repeated
external inference. SQLite transactions provide local persistence, not
distributed consensus. Tenant labels still require an external authentication
boundary. The operator runs reconciliation and workers; no daemon is installed.

## Adaptive inference routing

An operator can opt into a bounded batch of queue executions with a shared
process-local circuit breaker:

```sh
python3 -m highdeep work-batch --db jobs.db --tenant local --worker local-1 \
  --config backends.json --max-jobs 100 --failure-threshold 3 --cooldown 30
```

The executor filters by capability, generation-token limit, circuit state and
capacity, then ranks eligible backends by configured priority, in-flight count,
EWMA response latency and name. The circuit states are closed, open and
half-open (one recovery probe at a time). In-flight responses from an older
circuit epoch cannot close a circuit opened by a newer failure. Metrics contain
backend labels, counters and EWMA latency, not request content or credentials.

The batch worker is sequential; applications embedding AdaptiveExecutor can
share it across threads. Circuit state and concurrency bounds are per executor
instance, not per cluster, and reset at process exit. Backends are trusted
operator configuration: do not mix providers with incompatible data-handling
policies. A failed request is not automatically replayed; a later independent
job may be routed elsewhere. If no backend is available the existing worker
marks that job failed. The metrics do not measure actual tokens or GPU usage.

## Memory, symbolic verification and controlled policy evolution

Memory is opt-in, tenant-scoped and persistent in the existing SQLite database.
It supports lexical cosine ranking over normalized word counts, typed graph
edges, bounded breadth-first traversal, chronological episodes and logical
deletion. It does not implement learned embeddings, neural Engram, secure
physical erasure or authenticated tenant identity.

```sh
ID=$(python3 -m highdeep memory-put --db jobs.db --tenant local --key note-1 "Model routing observations")
python3 -m highdeep memory-search --db jobs.db --tenant local routing
python3 -m highdeep memory-neighbors --db jobs.db --tenant local "$ID"
python3 -m highdeep run --config backends.json --memory-db jobs.db --memory-tenant local --memory-query routing "Summarize routing"
python3 -m highdeep symbolic '1/3+1/6'
```

A workflow step may specify `rational_expected` instead of `expected`.
The verifier compares exact rational values using a restricted AST interpreter,
with bounded length, nesting, operations and integer size. Calls, names,
floating-point literals, powers and arbitrary Python execution are rejected.
This proves arithmetic equality only, not general theorems. Retrieved memory
is untrusted context, not a security boundary; only explicitly selected records
are sent to a configured inference backend.

For controlled evolution, initialize a policy, collect paired observations on
trusted evaluation tasks, evaluate a candidate ordering, and explicitly use
the promoted policy at runtime:

```sh
python3 -m highdeep evolve-init --db jobs.db --tenant local --config backends.json
python3 -m highdeep evolve-collect --config backends.json --tasks evaluation.json > replay.json
python3 -m highdeep evolve-status --db jobs.db --tenant local
python3 -m highdeep evolve-promote --db jobs.db --tenant local --config backends.json --evidence replay.json --expected HEAD_SHA BACKEND_B BACKEND_A
python3 -m highdeep evolve-verify --db jobs.db --tenant local
python3 -m highdeep work-batch --db jobs.db --tenant local --worker local-1 --config backends.json --evolved-policy
```

Here HEAD_SHA is the evolution ledger head returned by evolve-status, not a Git
commit. Backend names must be a complete permutation of the configured names.
Evaluation tasks are JSON objects containing id, capability, max_tokens,
prompt and exactly one trusted expected or rational_expected answer.
The collector performs real HTTP inference, alternates backend ordering,
and records measured wall-clock latency and checked correctness. It is bounded
to 2,048 calls; operators should estimate provider costs before running it.
The replay report requires no per-case correctness regression, at least four
paired correct cases, at least 5% mean latency gain on jointly correct cases
and at most 5% p95 latency regression. The policy and evidence fingerprints
are bound to the configuration and a compare-and-swap ledger head.
Repeated identical case sets are rejected, even when timings change.
The local hash chain detects accidental edits but is neither signed nor
externally anchored and cannot prove dataset independence or prevent a
privileged database administrator from rewriting the complete ledger.
The replay gate is a controlled configuration optimization, not autonomous
source mutation, neural training, DGM or general recursive self-improvement.
Production promotion requires representative, independently controlled cases
and real model benchmarks; the integration tests use local HTTP fixtures.

## Native image-to-text protocol

Vision accepts one to four local PNG/JPEG files, up to 4 MiB each and
8 MiB combined. It checks file size and format signatures (not full image
decoding) and sends inline base64 image data to a configured vision backend.
No external image URL is fetched. Non-loopback destinations are excluded
by default; use explicit opt-in only for an authorized provider and image.
The command is synchronous and does not add images to the durable text queue.

```sh
python3 -m highdeep vision --config backends.json --image photo.png "Describe the photograph"
```

For the official DeepSeek API, configure the credential environment variable
DEEPSEEK_API_KEY and use examples/deepseek-flash.json. The remote request
requires --allow-remote and may incur provider charges. No API key is committed.
The example imposes its own 32,768 output-token limit, not the model maximum.

Primary references (verified 2026-11-28):
- https://api-docs.deepseek.com/news/news261017/
- https://api-docs.deepseek.com/quick_start/pricing/
- https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1017

The published benchmarks are upstream measurements, not HIGH-DEEP results.
DeepSeek's self-feedback RL is a training technique; this project does not
reproduce that training. The existing evidence-gated policy engine is a
different runtime optimization. The API profile is for the official model,
not a third-party product labeled uncensored. Live model access, image
understanding quality, OCR specialization, image generation, tool protocol
and native accelerator integration require separate validation.

## Unified official DeepSeek source catalog

The frozen public inventory contains 47 GitHub repositories, 106 Hugging Face
models, two datasets and five Spaces. These are separate repository identities
even when a model and code project share a name. All references are pinned.
Hugging Face submodules use update=none to prevent accidental bulk weight
downloads; use an explicitly selected submodule path and GIT_LFS_SKIP_SMUDGE=1
with git submodule update --init --checkout if its license and size are suitable.
Non-LFS files may still be large. Do not execute upstream remote code without review.

```sh
python3 -m highdeep catalog
python3 -m highdeep catalog --kind models --query Flash
python3 -m highdeep catalog --kind models --resolve deepseek-ai/DeepSeek-V4.1-Flash-1017
```

Selected MIT-licensed Flash 1017 reference code is vendored under
vendor/hf/DeepSeek-V4.1-Flash-1017 with its original LICENSE, immutable revision
and individual Git/SHA-256 hashes. It is not imported or executed by the control
plane; its native dependencies and weights must be installed and audited separately.
The catalog is not a claim of native interoperability or full local replication.
ModelScope mirrors, private repositories, LFS weights and dataset contents are
outside this import.

## Native V4.1 text codec and resource planning

The official vendored V4.1 Flash 1017 encoder is now invoked by the
control plane. Its exact source bytes are SHA-256 checked before loading.
NativeCodec accepts plain user text, blocks reserved protocol markers,
and parses complete EOS-terminated responses. Tool calls are rejected,
not automatically executed.

The native adapter requires a trusted loopback runtime already serving the
pinned V4.1 Flash 1017 model via POST /v1/completions. The runtime must
accept preformatted prompts without applying a second chat template,
preserve the EOS marker in returned text and report finish_reason=stop.
The model/revision binding checks catalog metadata; it does not attest
the model actually loaded by the server. No native model is downloaded,
launched or trained automatically.

Use a configured backend name with capabilities chat/code/math/reasoning:

```sh
python3 -m highdeep native-run --config backends.json --backend local-flash "Explain MoE"
python3 -m highdeep native-work --config backends.json --backend local-flash --db jobs.db --tenant native --worker native-1
```

Use a dedicated tenant queue for native jobs. This adapter is opt-in and
does not replace the existing chat-completions or vision adapters.

The model-footprints manifest records the actual safetensors file sizes
reported by the Hugging Face tree API at the pinned revisions. The
following command compares the file payload to a user-specified byte budget:

```sh
python3 -m highdeep model-plan --total-bytes 12884901888 --reserved-bytes 1073741824 deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B
```

This is a storage/payload comparison, NOT a proof of runtime RAM/VRAM
fit. KV cache, activations, allocator overhead, quantization, offloading
and platform support must be measured separately. No model weights or
paid inference requests were downloaded or invoked.

## Distributed specialist fabric

The coordinator owns the SQLite database. Remote workers authenticate with a
node-specific bearer secret loaded from an environment variable. Node
configuration fixes tenant, capabilities and maximum requested generation
tokens. The queue atomically selects eligible jobs, allows one active lease
per node, and fences completion by tenant, worker, lease and expiry. Worker
requests and results are bounded; no remote shell or arbitrary tool execution
is exposed.

```sh
# Generate a random secret once and securely share it with the authorized node.
export HIGHDEEP_PHONE_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 -m highdeep fabric-serve --db jobs.db --nodes examples/fabric-nodes.json
```

In a separate terminal with the same authorized node secret, after starting a
compatible local model server and checking its actual model name:

```sh
python3 -m highdeep submit --db jobs.db --tenant local --key example --max-tokens 128 "Explain MoE"
python3 -m highdeep fabric-work --nodes examples/fabric-nodes.json --node phone --coordinator http://127.0.0.1:8095 --specialists examples/specialists.json
python3 -m highdeep specialist-run --specialists examples/specialists.json --capability reasoning "Explain MoE"
python3 -m highdeep accelerators --smoke cpu
```

Use an operator-managed trusted TLS certificate and key with fabric-serve
for a non-loopback bind; the worker verifies server certificates using the
system trust store. Restrict the coordinator to trusted networks. Worker
credentials are scoped per node and should be independently generated.
The specialist dispatcher validates pinned Hub model revisions, uses adaptive
routing across admitted text backends and selects either the chat protocol
or the verified Flash 1017 native raw adapter. Remote inference is opt-in.
Model revision metadata is not attestation of the model served by a backend.
Vision remains on its separate privacy-gated command.

Local CUDA and Ascend backends require successful device utility discovery.
The optional accelerator smoke command executes a real 2x2 tensor
multiplication through installed PyTorch (and torch_npu for Ascend) in a
bounded subprocess. Utility detection is not kernel proof. No runtime
dependencies are automatically installed. Neither smoke nor discovery
benchmarks DeepGEMM, FlashMLA, DeepEP or an actual model.

The coordinator is single-leader and durable on one host, not a consensus
cluster; independent worker processes can connect via HTTPS. The tests use
loopback HTTP and local protocol fixtures. Lost or expired leases can cause
re-execution; exactly-once inference is not guaranteed. Circuit and hardware
state are process-local. Socket timeouts are idle timeouts, not total request
deadlines. Production TLS deployment, physical multi-host testing, GPU/NPU
kernels, native upstream acceleration and untrusted-tenant isolation remain
separate acceptance gates.

## Durable local multimodal pipelines

Image artifacts are immutable SQLite BLOBs scoped to a tenant and named by
SHA-256. Repeated insertion of identical bytes is deduplicated. The default
quota is 64 MiB per tenant; individual image and combined request limits
remain 4 MiB and 8 MiB. Image bytes are checked against the digest on reads.
Jobs and workflow definitions contain references, not base64 data.

```sh
IMAGE=$(python3 -m highdeep artifact-put --db jobs.db --tenant local photo.png)
python3 -m highdeep vision-submit --db jobs.db --tenant local --key image-1 --artifact "$IMAGE" "Describe the image"
python3 -m highdeep pipeline-drain --db jobs.db --tenant local --worker local-mm --config backends.json
python3 -m highdeep flow-reconcile --db jobs.db --tenant local
```

A workflow node with capability vision must include an artifacts array of
one to four existing image digests belonging to the same tenant. Its text
output can feed dependent text steps, including verification gates. Use
flow-submit and then pipeline-drain with the existing backend configuration.
Optionally add --specialists with a catalog-bound text specialist profile.
The local pipeline reconciles before execution and after each job. It admits
jobs according to their exact capability and output-token limits, and leaves
unsupported jobs queued. Each reconciliation covers up to 128 active workflows,
prioritizing those least recently reconciled. Repeat bounded drains when
necessary; this command is not a continuously running daemon.

Vision is deliberately local-only in this durable path. Remote workers and
legacy text workers do not claim vision jobs. A separate explicitly authorized
text worker could process text derived from an image; keep confidential
workflows in dedicated local tenant queues. Do not expose SQLite or the local
model server to untrusted users. Artifacts are not encrypted, automatically
expired or securely erased; this release does not implement artifact garbage
collection or remote image transfer. No OCR accuracy or model quality claims
are made from the local protocol fixture tests.

## Supply-chain audit

The sequential G03 evidence is in [docs/supply-chain](docs/supply-chain/README.md).
The audit distinguishes pinned source inventory, exact version advisory
matches, and unresolved deployment dependencies. Advisory matches must be
triaged before activating optional upstream runtimes. No installed runtime
or full dependency resolution is implied by the static SBOM.

All optional upstream submodules now default to reference-only checkout
(`update=none`). See [G03 remediation](docs/supply-chain/README.md#g03-remediation--reference-only-and-admission-checks)
for exact-pin screening with `supply-check` and provenance inspection with
`source-policy`. These are explicit preflight checks, not runtime sandboxing.
