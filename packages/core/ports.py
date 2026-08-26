"""Port interfaces — domain depends on these, not on LangGraph/vLLM types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, AsyncIterator, Protocol

from packages.contracts.models import (
    AuditEvent,
    AuthContext,
    ChatResponse,
    EvidenceChunk,
    EvidencePack,
    ToolCallRequest,
    ToolCallResult,
)


class Retriever(ABC):
    @abstractmethod
    def retrieve(
        self,
        query: str,
        *,
        auth: AuthContext,
        top_k: int = 8,
        filters: dict[str, Any] | None = None,
    ) -> list[EvidenceChunk]:
        raise NotImplementedError


class Generator(ABC):
    @abstractmethod
    def generate(
        self,
        *,
        query: str,
        evidence: EvidencePack,
        auth: AuthContext,
        language: str = "en",
    ) -> str:
        raise NotImplementedError

    async def stream(
        self,
        *,
        query: str,
        evidence: EvidencePack,
        auth: AuthContext,
        language: str = "en",
    ) -> AsyncIterator[str]:
        text = self.generate(query=query, evidence=evidence, auth=auth, language=language)
        yield text


class PolicyEngine(ABC):
    @abstractmethod
    def allow_tool(self, auth: AuthContext, request: ToolCallRequest) -> tuple[bool, str | None]:
        raise NotImplementedError

    @abstractmethod
    def sanitize_output(self, text: str, auth: AuthContext) -> str:
        raise NotImplementedError


class ToolGateway(ABC):
    @abstractmethod
    def invoke(self, auth: AuthContext, request: ToolCallRequest) -> ToolCallResult:
        raise NotImplementedError


class ConversationStore(ABC):
    @abstractmethod
    def get_or_create(self, conversation_id: str | None, auth: AuthContext) -> str:
        raise NotImplementedError

    @abstractmethod
    def append_turn(
        self,
        conversation_id: str,
        *,
        role: str,
        content: str,
        subject_id: str | None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    def history(self, conversation_id: str, subject_id: str | None, limit: int = 10) -> list[dict]:
        raise NotImplementedError


class AuditSink(ABC):
    @abstractmethod
    def emit(self, event: AuditEvent) -> None:
        raise NotImplementedError


class Orchestrator(Protocol):
    def handle(self, message: str, auth: AuthContext, conversation_id: str | None = None) -> ChatResponse:
        ...
