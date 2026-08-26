"""Shared Pydantic contracts for the SSC GenAI platform."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class AccessScope(str, Enum):
    PUBLIC = "public"
    AUTHENTICATED = "authenticated"
    CANDIDATE_SELF = "candidate_self"


class EvidenceState(str, Enum):
    SUFFICIENT = "sufficient"
    INSUFFICIENT = "insufficient"
    FALLBACK = "fallback"


class RiskClass(str, Enum):
    PUBLIC_FACTUAL = "public_factual"
    CANDIDATE_PERSONAL = "candidate_personal"
    EXAM_RULE = "exam_rule"
    UNKNOWN = "unknown"


class AuthRole(str, Enum):
    ANONYMOUS = "anonymous"
    CANDIDATE = "candidate"
    ADMIN = "admin"


class ChunkMetadata(BaseModel):
    document_id: str
    document_version: str
    document_type: str = "notification"
    exam: str | None = None
    exam_cycle: str | None = None
    language: str = "en"
    section: str | None = None
    page: int | None = None
    effective_from: date | None = None
    effective_until: date | None = None
    supersedes_document_id: str | None = None
    classification: str = "public"
    access_scope: AccessScope = AccessScope.PUBLIC
    content_hash: str = ""
    parser_version: str = "md-v1"
    chunking_version: str = "chunk-v1"
    embedding_model_version: str = "hash-embed-v1"


class EvidenceChunk(BaseModel):
    chunk_id: str
    text: str
    score: float = 0.0
    metadata: ChunkMetadata


class Citation(BaseModel):
    document_id: str
    document_version: str
    section: str | None = None
    page: int | None = None
    excerpt: str | None = None


class AuthContext(BaseModel):
    subject_id: str | None = None
    role: AuthRole = AuthRole.ANONYMOUS
    session_id: str = Field(default_factory=lambda: str(uuid4()))
    channel: str = "web"

    @property
    def is_authenticated(self) -> bool:
        return self.role != AuthRole.ANONYMOUS and bool(self.subject_id)


class ToolCallRequest(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    requested_by: str = "orchestrator"


class ToolCallResult(BaseModel):
    tool_name: str
    allowed: bool
    data: dict[str, Any] | None = None
    deny_reason: str | None = None
    audit_id: str = Field(default_factory=lambda: str(uuid4()))


class ChatRequest(BaseModel):
    message: str
    conversation_id: str | None = None
    language_hint: str | None = None
    channel: str = "web"


class ChatResponse(BaseModel):
    conversation_id: str
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    evidence_state: EvidenceState
    tools_invoked: list[str] = Field(default_factory=list)
    disclaimer: str | None = None
    language: str = "en"
    latency_ms: float | None = None


class AuditEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    event_type: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    subject_id: str | None = None
    conversation_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class EvidencePack(BaseModel):
    chunks: list[EvidenceChunk] = Field(default_factory=list)
    tool_results: list[ToolCallResult] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    state: EvidenceState = EvidenceState.INSUFFICIENT


class PlatformCapabilities(BaseModel):
    channels: list[str]
    languages: list[str]
    generator_backend: str
    retrieval_mode: str
    agents: list[str]
    tools: list[str]
    cloud_llm_allowed: bool = False
