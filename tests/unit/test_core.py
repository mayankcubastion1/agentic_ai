"""Unit tests — tool gateway, evidence judge, citations, embeddings."""

from __future__ import annotations

from packages.contracts.models import (
    AuthContext,
    AuthRole,
    ChunkMetadata,
    EvidenceChunk,
    EvidencePack,
    ToolCallRequest,
)
from packages.core.settings import Settings
from services.orchestrator.app.citations import validate_citations
from services.orchestrator.app.evidence import judge_evidence
from services.retrieval.app.embeddings import HashEmbedder, cosine
from services.tool_gateway.app.tools import DefaultToolGateway
import pytest


def test_hash_embedder_deterministic():
    e = HashEmbedder(dim=64)
    a = e.embed("SSC CGL age limit")
    b = e.embed("SSC CGL age limit")
    assert a == b
    assert cosine(a, a) > 0.99


def test_tool_gateway_anonymous_denied():
    gw = DefaultToolGateway()
    result = gw.invoke(
        AuthContext(role=AuthRole.ANONYMOUS),
        ToolCallRequest(
            tool_name="candidate_application_status",
            arguments={"subject_id": "cand-1001"},
        ),
    )
    assert result.allowed is False
    assert result.deny_reason == "authentication_required"


def test_tool_gateway_subject_mismatch():
    gw = DefaultToolGateway()
    result = gw.invoke(
        AuthContext(subject_id="cand-1001", role=AuthRole.CANDIDATE),
        ToolCallRequest(
            tool_name="candidate_application_status",
            arguments={"subject_id": "cand-2002"},
        ),
    )
    assert result.allowed is False
    assert result.deny_reason == "subject_mismatch"


def test_tool_gateway_allow_self():
    gw = DefaultToolGateway()
    result = gw.invoke(
        AuthContext(subject_id="cand-1001", role=AuthRole.CANDIDATE),
        ToolCallRequest(
            tool_name="candidate_application_status",
            arguments={"subject_id": "cand-1001"},
        ),
    )
    assert result.allowed is True
    assert result.data["application_id"] == "CGL2026-1001"


def test_evidence_judge_personal_without_tool():
    pack = EvidencePack(
        chunks=[
            EvidenceChunk(
                chunk_id="x",
                text="Public FAQ",
                score=0.9,
                metadata=ChunkMetadata(document_id="d", document_version="v1"),
            )
        ]
    )
    judged = judge_evidence("What is my application status?", pack)
    assert judged.state.value == "insufficient"


def test_citation_validator_drops_unknown():
    pack = EvidencePack(
        chunks=[
            EvidenceChunk(
                chunk_id="c1",
                text="Age limit is 32 years",
                score=1.0,
                metadata=ChunkMetadata(
                    document_id="ssc-cgl-2026-notification",
                    document_version="v3",
                ),
            )
        ]
    )
    answer = "Age is 32 [ssc-cgl-2026-notification v3] and also [fake-doc v9]"
    cleaned, cites = validate_citations(answer, pack)
    assert "fake-doc" not in cleaned
    assert any(c.document_id == "ssc-cgl-2026-notification" for c in cites)


def test_cloud_llm_url_rejected():
    with pytest.raises(Exception):
        Settings(vllm_base_url="https://api.openai.com/v1")
