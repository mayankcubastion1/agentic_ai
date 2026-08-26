# SSC GenAI — Architecture

## Purpose

Self-hosted Generative AI conversational chatbot for SSC candidates (RFP Part 6 / §5.7):

- Hindi + English (+ Hinglish evaluation)
- Open-weight models only; embeddings and inference on-prem
- RAG over structured and unstructured SSC-approved sources
- Personal data only after authentication
- Auditable, citable, multi-turn with conversation isolation
- Designed toward 20k concurrent users (queues/cache/degradation hooks)

## Control plane

| Port | Responsibility |
|------|----------------|
| `Retriever` | Hybrid BM25 + dense + RRF + ACL/date filters |
| `Generator` | Deterministic or OpenAI-compatible local vLLM |
| `PolicyEngine` | Tool allowlists, subject checks, output sanitization |
| `ToolGateway` | Authorize then execute typed read-only tools |
| `ConversationStore` | Isolated multi-turn history |
| `AuditSink` | Immutable-style audit events |

LangGraph-style orchestration lives in `services/orchestrator/app/runtime.py` **behind** these ports. Domain code does not import `langgraph.*`.

## Agents (v1)

- **Supervisor** — route knowledge / exam / candidate
- **Knowledge / Exam** — public RAG only
- **Candidate** — RAG + authenticated tools
- **Evidence verifier** — sufficiency / gaps
- **Response composer** — grounded generation + citations

## Index versioning

Indexes are named `ssc-public-embed-v1-chunk-v1` with alias `ssc-public-current`. Rebuild a parallel index and atomically switch the alias; never overwrite in place.

## Degradation ladder

1. Skip second (gap) retrieval hop  
2. Prefer smaller / deterministic generator  
3. Serve verified public cache  
4. Deterministic source-only / refusal  

Authorization and ACL filtering are **never** degraded.
