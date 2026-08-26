# ADR 0001: Ports over framework types

## Status

Accepted

## Context

Agent frameworks (LangGraph, etc.) evolve quickly. SSC needs a multi-year maintainable platform with replaceable LLM serving and retrieval.

## Decision

Domain code depends on ports (`Retriever`, `Generator`, `ToolGateway`, …). Orchestration may use LangGraph-style graphs internally but must not leak framework types into contracts or API layers.

## Consequences

- Easier to swap vLLM ↔ Triton, Qdrant ↔ OpenSearch, or replace the graph runtime
- Slightly more boilerplate than calling LangChain objects directly
