# Release gates
- G01: provenance for 47 sources, SHA-256 verified against original archive; Gitlinks pin immutable revisions.
- G02: standard-library registry, deterministic capability/token routing, HTTP adapter and CLI; local tests required.
- G03: complete license audit, dependency locks, resolved SBOM, supply-chain vulnerability scan; OPEN.
- G04: native DeepInfer/DeepEP/FlashMLA/DeepGEMM/Ascend integration and real hardware benchmarks; OPEN.
- G05: modality-specific OCR, vision, image generation and 3D adapters with real model weights; OPEN.
- G06: agent DAG, scoped tool gateway, checkpoint and tenant isolation; OPEN.
- G07: 3FS/smallpond data plane, distributed recovery and accelerator stress tests; OPEN.
- G08: baseline/paired quality and performance measurements (TTFT, inter-token latency, throughput, VRAM, task success, p95/p99); OPEN.
- G09: reproducible release, security evidence and deployment verification; OPEN.

No automatic claim of faster inference, better reasoning, or improved model weights. Source references are not equivalent to runtime integration. Use a hardware-specific environment for each native project rather than merging incompatible toolchains. Do not run upstream build scripts before review.

G06 partial: SQLite durable queue, worker, idempotent submission, tenant-key scoping and fenced lease recovery implemented. Authentication, sandbox, DAG, distributed state and end-to-end tool authorization remain OPEN.

G06 update: durable DAG definitions and state, topological validation, bounded
step count and requested generation-token reservation, atomic enqueue/binding,
dependency failure propagation, exact-match gates, fail-closed lease expiry,
and CLI reconciliation/status implemented. Local test evidence covers restart
and concurrent scheduling. Tool authorization, semantic/formal verification,
distributed execution, authenticated tenancy and sandbox remain OPEN.

G02/G08 update: optional adaptive execution with process-local circuit breaker,
exclusive half-open probes, epoch fencing, per-backend concurrency bounds,
EWMA latency and content-free counters; bounded batch CLI integrated with
durable queue. Local HTTP failure/alternate-backend regression and concurrent
circuit tests added. Shared cross-process breaker state, admission queues,
authenticated provider policy and real model performance benchmarks remain OPEN.

## Stages v0.4–v0.6
- v0.4 Memory Fabric: persistent lexical retrieval, episodic records, typed graph
  links, bounded context export and opt-in inference integration implemented.
  Learned embeddings, native Engram and distributed memory remain OPEN.
- v0.5 Symbolic Engine: restricted exact-rational interpreter and workflow
  acceptance gate implemented. General SMT/Lean proof verification remains OPEN.
- v0.6 Evolution Engine: measured replay collection, per-case non-regression,
  paired latency gating, configuration-bound policy promotion with CAS and
  local hash chain, optional batch activation implemented. Signed/anchored
  evidence, external holdout governance, code evolution and weight training
  remain OPEN.

Validation: 69 local tests pass (44 baseline + 25 new). Includes subprocess CLI,
SQLite persistence and real local HTTP protocol fixtures. No real accelerator
or model-quality benchmark was run. Native upstream suites remain separate.

## v0.7 initial vision integration
- Image-to-text adapter with bounded local JPEG/PNG payloads, loopback-only
  default, explicit remote opt-in, shared HTTP transport and CLI implemented.
- Official V4.1-Flash-1017 API profile (deepseek-flash) added as optional,
  credential-free configuration example. No paid API invocation performed.
- Local protocol tests cover image encoding and routing; upstream model
  quality, provider compatibility, OCR/generation and durable multimodal
  artifact storage remain OPEN.

## Unified official source inventory
Public GitHub re-audit: 47/47 already present, no missing entries.
Hugging Face inventory: 106 models, 2 datasets, 5 Spaces; 113 optional pinned
Gitlinks. Selected V4.1 Flash 1017 reference code copied verbatim with its MIT
license and verified blob hashes. Other Hub entries are pinned references only;
weights, datasets, native runtimes and full license review remain OPEN.

## Native codec and admission integration
- Verified official V4.1 Flash 1017 text encoder/decoder used at runtime;
  pinned revision and immutable encoder SHA-256, explicit loopback raw
  completion adapter and durable worker integration.
- Pinned safetensors payload inventories for V4.1 Flash 1017 and R1
  Distill Qwen 1.5B; deterministic byte-budget planner.
- 93 core tests passed, including actual local HTTP protocol fixtures
  and vendor encoder execution. Full upstream pytest suite not run
  (pytest unavailable). Native GPU inference, actual loaded model identity
  attestation, runtime memory measurements and multi-backend native
  dispatch remain OPEN.

## Distributed execution, accelerator admission and specialist dispatch
Implemented: authenticated coordinator/worker protocol, capability-aware
atomic claims, per-node capacity, fenced completion, TLS-required external
binds, bounded HTTP handling, separate-process worker integration, catalog-
bound specialist profiles, adaptive dispatch over chat/native text adapters,
CPU/CUDA/Ascend discovery and optional real tensor smoke command.
Local CUDA and Ascend discovery found no devices; the optional PyTorch
runtime was unavailable. Accelerator kernel execution, 3FS/smallpond,
HA consensus, physical multi-host TLS deployment and actual model quality
remain OPEN. This is a verified control-plane integration, not proof of
complete native integration of 160 repositories.

## Durable multimodal pipeline
Implemented: tenant-scoped immutable image BLOBs, SHA-256 read verification,
quota and deduplication, vision job submissions, image-reference DAG nodes,
local-only admission, per-capability token limits, bounded reconciliation
with durable ordering, and mixed vision-to-text workflow execution with
optional catalog-bound specialist dispatch.
Verification: 117 core tests including actual local HTTP and subprocess
vision-to-text integration. Remote artifact transport, encrypted storage,
retention/GC, continuous scheduler, real model inference and native
accelerator execution remain OPEN.

## G03 — sequential supply-chain remediation, 2026-11-30
Audited all 160 pinned source trees; 965 selected files verified against Git
blob hashes, 34 nested Gitlinks recorded, 9 lockfiles inspected. Static OSV
scan of 3,182 exact package versions returned matches for 109 versions
(564 unique advisory IDs). 102 repositories have recognized root license
text; 58 lack recognized root text. 217 dependency declarations in the
supported parsers remain unresolved. Source and exact-version CycloneDX
inventories, raw advisory IDs, file evidence and tested static parsers are
in docs/supply-chain and highdeep/supplychain.py. Core static imports are
stdlib-only; optional/native dependencies are not resolved. G03 remains OPEN
pending per-target lock/graph resolution, license and advisory disposition.
No subsequent roadmap gate was implemented in this change.

### G03 remediation: admission and nested provenance

Added explicit reference-only disposition for all 160 source identities,
classified license evidence (102 root signatures, 27 card-only declarations,
31 unresolved), and disabled automatic submodule updates by default.
Mapped 32/34 first-level nested Gitlinks and inspected 30 distinct pinned
root trees; 17 recognized root license signatures. Two missing URLs remain
unresolved. Added integrity-checked, freshness-bounded exact-package
advisory screening with fail-closed unknown and affected versions.
All 109 previously matched package versions remain denied by the screening
command; no claim that upstream vulnerabilities have been patched.
G03 stays OPEN: resolve complete per-target dependency graphs and native
dependency locks, deeper Gitlinks, license ambiguities, advisory disposition
and enforce approved runtime activation. No subsequent gate was implemented.
