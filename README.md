# SSC GenAI Platform

On-prem **agentic RAG** chatbot for SSC (RFP Part 6): mandatory retrieval, authorization outside the LLM, typed read-only candidate tools, citations, and safe fallback when evidence is insufficient.

> Cloud / public LLM APIs are **not permitted** at any stage (RFP §5.7).

## Architecture invariant

```text
query → auth context → ALWAYS retrieve → fuse/rerank → specialist (optional typed tools)
      → evidence sufficiency → (gap retrieval | safe fallback) → local LLM
      → citation + policy + PII checks → response
```

The model never writes SQL. Candidate facts come from tools such as `candidate_application_status(subject_id=current_user)` after Tool Gateway checks.

## Quick start

```bash
# Python 3.12+
make install
make demo          # control-flow smoke tests
make test          # unit + integration
make eval          # golden set (en / hi / hi-Latn)
make api           # http://localhost:8080
```

Demo UI: open http://localhost:8080 — toggle Public vs logged-in candidate.

Optional stack:

```bash
make up            # postgres + redis + qdrant + api
make down
```

Local vLLM (optional):

```bash
export SSC_GENERATOR_BACKEND=openai_compatible
export SSC_VLLM_BASE_URL=http://127.0.0.1:8000/v1
export SSC_VLLM_MODEL=Qwen/Qwen3-8B
make api
```

## API

| Method | Path | Description |
|--------|------|-------------|
| POST | `/v1/chat` | Conversation turn |
| POST | `/v1/chat/stream` | SSE stream |
| GET | `/v1/platform/capabilities` | Platform contract |
| GET | `/healthz` `/readyz` `/metrics` | Ops |

Auth headers (mock SSC SSO):

- Anonymous: omit subject
- Candidate: `X-SSC-Subject: cand-1001`, `X-SSC-Role: candidate`

Example:

```bash
curl -s http://localhost:8080/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"message":"What is the CGL 2026 age limit for UR?"}' | jq .

curl -s http://localhost:8080/v1/chat \
  -H 'Content-Type: application/json' \
  -H 'X-SSC-Subject: cand-1001' \
  -H 'X-SSC-Role: candidate' \
  -d '{"message":"What is my application status?"}' | jq .
```

## Layout

```text
apps/api          FastAPI gateway + static UI
apps/web          Chat demo
packages/         contracts + ports + settings + stores
services/         orchestrator, retrieval, tool_gateway, ingestion, evaluation
config/           agent_graph / retrieval / models YAML
data/sample_docs  SSC-like notices (EN/HI) with version metadata
eval/golden       Release-gate cases
security/opa      Example tool policy
infra/            Helm/K8s scaffolds
loadtest/k6       Load script scaffold
```

## Hard release gates

- Unauthorized disclosure rate = 0
- No-evidence → refusal / disclaimer (not invention)
- Citations resolve to retrieved chunks / allowed tools
- Superseded documents must not win over current effective versions

See [docs/architecture.md](docs/architecture.md) and [docs/runbook.md](docs/runbook.md).
