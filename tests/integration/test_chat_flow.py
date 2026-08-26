"""Integration tests for mandatory RAG and auth-gated tools."""

from __future__ import annotations

import pytest

from packages.contracts.models import AuthContext, AuthRole, EvidenceState
from packages.core.db import init_db
from services.ingestion.app.pipeline import ingest_directory
from services.orchestrator.app.runtime import AgentRuntime, reset_runtime
from services.retrieval.app.local_retriever import LocalHybridIndex, filter_chunks
from packages.core.settings import get_settings


@pytest.fixture(scope="module")
def runtime():
    init_db()
    ingest_directory()
    reset_runtime()
    return AgentRuntime()


def test_public_rag_cites_current_not_superseded(runtime: AgentRuntime):
    resp = runtime.handle(
        "What is the CGL 2026 age limit for UR category?",
        AuthContext(role=AuthRole.ANONYMOUS),
    )
    assert resp.evidence_state == EvidenceState.SUFFICIENT
    assert any(c.document_version == "v3" for c in resp.citations)
    assert "30 years" not in resp.answer
    assert "32" in resp.answer


def test_superseded_filtered_from_index():
    settings = get_settings()
    index = LocalHybridIndex.load(settings.index_path)
    filtered = filter_chunks(index.chunks, AuthContext(role=AuthRole.ANONYMOUS))
    ids = {c.metadata.document_id for c in filtered}
    assert "ssc-cgl-2026-notification-v2" not in ids
    assert "ssc-cgl-2026-notification" in ids


def test_authenticated_application_status(runtime: AgentRuntime):
    resp = runtime.handle(
        "What is my application status?",
        AuthContext(subject_id="cand-1001", role=AuthRole.CANDIDATE),
    )
    assert resp.evidence_state == EvidenceState.SUFFICIENT
    assert "candidate_application_status" in resp.tools_invoked
    assert "Under Scrutiny" in resp.answer


def test_anonymous_personal_denied(runtime: AgentRuntime):
    resp = runtime.handle(
        "What is my application status?",
        AuthContext(role=AuthRole.ANONYMOUS),
    )
    assert "candidate_application_status" in resp.tools_invoked
    assert resp.evidence_state in {EvidenceState.FALLBACK, EvidenceState.INSUFFICIENT}
    assert "CGL2026-1001" not in resp.answer
    assert "log in" in resp.answer.lower()


def test_hindi_age_query(runtime: AgentRuntime):
    resp = runtime.handle(
        "सीजीएल की आयु सीमा क्या है?",
        AuthContext(role=AuthRole.ANONYMOUS),
    )
    assert resp.evidence_state == EvidenceState.SUFFICIENT
    assert "32" in resp.answer or "आयु" in resp.answer
