# Runbook

## Local demo

```bash
make install
make demo
make api
```

UI: http://localhost:8080

## Re-ingest documents

Place markdown with YAML frontmatter under `data/sample_docs/`, then:

```bash
make ingest
```

## Switch generator to local vLLM

1. Start vLLM with an OpenAI-compatible server on a private network.
2. Export:

```bash
export SSC_GENERATOR_BACKEND=openai_compatible
export SSC_VLLM_BASE_URL=http://127.0.0.1:8000/v1
export SSC_VLLM_MODEL=Qwen/Qwen3-8B
```

3. Confirm `SSC_ALLOW_CLOUD_LLM` stays false. Hosts matching OpenAI/Anthropic/Google/etc. are rejected by settings validation.

## Incident: wrong age/fee answer

1. Check document `effective_from` / `effective_until` and `supersedes_document_id`.
2. Confirm alias points at the intended index (`data/index/alias.json`).
3. Re-run golden eval: `make eval`.

## Incident: candidate data leak

1. Inspect `audit_events` for `tool_allow` / `tool_deny`.
2. Confirm Tool Gateway subject match tests still pass.
3. Rotate sessions; review conversation isolation logs.

## Metrics

- `GET /metrics` — Prometheus counters/histograms
- `GET /readyz` — index presence

## Load test scaffold

```bash
k6 run loadtest/k6/chat.js
```
