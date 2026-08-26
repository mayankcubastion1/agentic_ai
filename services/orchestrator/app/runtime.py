"""Stateful agent runtime — LangGraph-compatible control flow behind ports.

LangGraph is optional; the default implementation is a pure-Python graph that
encodes the architectural invariant:

  auth → mandatory retrieve → specialists/tools → evidence judge
       → gap retrieve (bounded) → compose → cite → policy → persist
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from packages.contracts.models import (
    AuditEvent,
    AuthContext,
    ChatResponse,
    EvidencePack,
    EvidenceState,
    ToolCallRequest,
)
from packages.core.ports import (
    AuditSink,
    ConversationStore,
    Generator,
    PolicyEngine,
    Retriever,
    ToolGateway,
)
from packages.core.settings import get_settings
from services.orchestrator.app.citations import validate_citations
from services.orchestrator.app.evidence import gap_query, judge_evidence
from services.orchestrator.app.llm import _detect_language, build_generator
from services.retrieval.app.embeddings import embedder_from_settings
from services.retrieval.app.local_retriever import HybridRetriever, LocalHybridIndex
from services.tool_gateway.app.tools import DefaultPolicyEngine, DefaultToolGateway
from packages.core.stores import SqlAuditSink, SqlConversationStore


PERSONAL_RE = re.compile(
    r"\b(my|mera|meri|application status|admit|payment|status|आवेदन|स्थिति)\b",
    re.I,
)
ADMIT_RE = re.compile(r"\b(admit\s*card|प्रवेश\s*पत्र)\b", re.I)


@dataclass
class GraphState:
    query: str
    auth: AuthContext
    conversation_id: str
    language: str = "en"
    evidence: EvidencePack = field(default_factory=EvidencePack)
    hops: int = 0
    tools_invoked: list[str] = field(default_factory=list)
    answer: str = ""
    disclaimer: str | None = None
    route: str = "knowledge"


class AgentRuntime:
    def __init__(
        self,
        *,
        retriever: Retriever | None = None,
        generator: Generator | None = None,
        tools: ToolGateway | None = None,
        policy: PolicyEngine | None = None,
        conversations: ConversationStore | None = None,
        audit: AuditSink | None = None,
    ):
        settings = get_settings()
        self.settings = settings
        self.audit = audit or SqlAuditSink()
        self.policy = policy or DefaultPolicyEngine()
        self.tools = tools or DefaultToolGateway(policy=self.policy, audit=self.audit)
        self.conversations = conversations or SqlConversationStore()
        self.generator = generator or build_generator()

        if retriever is not None:
            self.retriever = retriever
        else:
            self.retriever = self._load_retriever()

        cfg_path = settings.config_dir / "agent_graph.yaml"
        self.agent_cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
        self._public_cache: dict[str, ChatResponse] = {}

    def _load_retriever(self) -> Retriever:
        settings = self.settings
        index_path = settings.index_path
        if not index_path.exists() or not list(index_path.glob("*.json")):
            from services.ingestion.app.pipeline import ingest_directory

            ingest_directory()
        index = LocalHybridIndex.load(index_path, alias=settings.index_alias)
        embedder = embedder_from_settings(settings)
        return HybridRetriever(index, embedder=embedder, top_k_final=settings.top_k)

    def handle(self, message: str, auth: AuthContext, conversation_id: str | None = None) -> ChatResponse:
        started = time.perf_counter()
        cid = self.conversations.get_or_create(conversation_id, auth)
        language = _detect_language(message)

        # Verified public cache (non-personal only)
        cache_key = f"{auth.role.value}:{message.strip().lower()}"
        if not PERSONAL_RE.search(message) and cache_key in self._public_cache:
            cached = self._public_cache[cache_key].model_copy()
            cached.conversation_id = cid
            return cached

        state = GraphState(
            query=message,
            auth=auth,
            conversation_id=cid,
            language=language,
            route=self._route(message),
        )

        self.conversations.append_turn(
            cid, role="user", content=message, subject_id=auth.subject_id
        )

        # 1) Mandatory retrieval
        state = self._node_retrieve(state)
        # 2) Specialist / tools
        state = self._node_specialist(state)
        # 3) Evidence judge (+ optional gap hop)
        state = self._node_judge(state)
        if (
            state.evidence.state == EvidenceState.INSUFFICIENT
            and state.hops < self.settings.max_gap_hops
            and not self.settings.degrade_skip_gap_retrieval
            and state.route != "candidate"
        ):
            state.hops += 1
            state = self._node_gap_retrieve(state)
            state = self._node_judge(state)

        # 4) Compose or safe fallback
        state = self._node_compose(state)
        # 5) Citations + output policy
        state = self._node_validate(state)

        latency_ms = (time.perf_counter() - started) * 1000
        response = ChatResponse(
            conversation_id=cid,
            answer=state.answer,
            citations=validate_citations(state.answer, state.evidence)[1],
            evidence_state=state.evidence.state,
            tools_invoked=state.tools_invoked,
            disclaimer=state.disclaimer,
            language=state.language,
            latency_ms=latency_ms,
        )

        self.conversations.append_turn(
            cid,
            role="assistant",
            content=response.answer,
            subject_id=auth.subject_id,
            meta={
                "evidence_state": response.evidence_state.value,
                "tools": response.tools_invoked,
            },
        )
        self.audit.emit(
            AuditEvent(
                event_type="chat_response",
                subject_id=auth.subject_id,
                conversation_id=cid,
                details={
                    "evidence_state": response.evidence_state.value,
                    "tools": response.tools_invoked,
                    "citation_count": len(response.citations),
                },
            )
        )

        if not PERSONAL_RE.search(message) and response.evidence_state == EvidenceState.SUFFICIENT:
            self._public_cache[cache_key] = response

        return response

    def _route(self, message: str) -> str:
        if PERSONAL_RE.search(message):
            return "candidate"
        cfg = self.agent_cfg.get("routing", {})
        exam_kw = cfg.get("exam_keywords", [])
        lowered = message.lower()
        if any(k in lowered for k in exam_kw):
            return "exam"
        return "knowledge"

    def _node_retrieve(self, state: GraphState) -> GraphState:
        filters: dict = {}
        if state.language == "hi":
            filters["language"] = "hi"
        chunks = self.retriever.retrieve(
            state.query,
            auth=state.auth,
            top_k=self.settings.top_k,
            filters=filters or None,
        )
        state.evidence.chunks = chunks
        return state

    def _node_specialist(self, state: GraphState) -> GraphState:
        if state.route != "candidate":
            return state

        if ADMIT_RE.search(state.query):
            tool_name = "candidate_admit_card_status"
        else:
            tool_name = "candidate_application_status"

        # LLM would *request* this; gateway decides. Anonymous → DENY.
        args: dict[str, Any] = {}
        if state.auth.subject_id:
            args["subject_id"] = state.auth.subject_id
        else:
            # Explicit request without subject — policy denies auth
            args["subject_id"] = None  # type: ignore[assignment]

        request = ToolCallRequest(tool_name=tool_name, arguments=args)
        # Normalize None subject for schema
        if request.arguments.get("subject_id") is None:
            request.arguments.pop("subject_id", None)
            request.arguments["subject_id"] = state.auth.subject_id or ""

        result = self.tools.invoke(state.auth, request)
        state.evidence.tool_results.append(result)
        state.tools_invoked.append(tool_name)
        return state

    def _node_judge(self, state: GraphState) -> GraphState:
        state.evidence = judge_evidence(state.query, state.evidence)
        return state

    def _node_gap_retrieve(self, state: GraphState) -> GraphState:
        q = gap_query(state.query, state.evidence)
        more = self.retriever.retrieve(q, auth=state.auth, top_k=self.settings.top_k)
        # merge unique
        seen = {c.chunk_id for c in state.evidence.chunks}
        for c in more:
            if c.chunk_id not in seen:
                state.evidence.chunks.append(c)
                seen.add(c.chunk_id)
        return state

    def _node_compose(self, state: GraphState) -> GraphState:
        if state.evidence.state != EvidenceState.SUFFICIENT:
            state.evidence.state = EvidenceState.FALLBACK
            state.disclaimer = "Response limited to verified official sources; evidence was insufficient."
        state.answer = self.generator.generate(
            query=state.query,
            evidence=state.evidence,
            auth=state.auth,
            language=state.language,
        )
        return state

    def _node_validate(self, state: GraphState) -> GraphState:
        cleaned, _ = validate_citations(state.answer, state.evidence)
        state.answer = self.policy.sanitize_output(cleaned, state.auth)
        return state


_runtime: AgentRuntime | None = None


def get_runtime() -> AgentRuntime:
    global _runtime
    if _runtime is None:
        _runtime = AgentRuntime()
    return _runtime


def reset_runtime() -> None:
    global _runtime
    _runtime = None
