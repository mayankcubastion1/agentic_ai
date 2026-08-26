"""Tool Gateway — authorization outside the LLM."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from packages.contracts.models import (
    AuditEvent,
    AuthContext,
    AuthRole,
    ToolCallRequest,
    ToolCallResult,
)
from packages.core.ports import AuditSink, PolicyEngine, ToolGateway
from packages.core.settings import get_settings


ToolHandler = Callable[[AuthContext, dict[str, Any]], dict[str, Any]]


class InMemoryAuditSink(AuditSink):
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def emit(self, event: AuditEvent) -> None:
        self.events.append(event)


class DefaultPolicyEngine(PolicyEngine):
    """Schema + subject/resource + role checks for candidate tools."""

    ALLOWED_TOOLS = {
        "candidate_application_status": {"roles": {AuthRole.CANDIDATE}, "self_only": True},
        "candidate_admit_card_status": {"roles": {AuthRole.CANDIDATE}, "self_only": True},
    }

    def allow_tool(self, auth: AuthContext, request: ToolCallRequest) -> tuple[bool, str | None]:
        spec = self.ALLOWED_TOOLS.get(request.tool_name)
        if spec is None:
            return False, "tool_not_allowlisted"
        if auth.role not in spec["roles"] or not auth.is_authenticated:
            return False, "authentication_required"
        if spec.get("self_only"):
            subject = request.arguments.get("subject_id")
            if subject is None:
                return False, "subject_id_required"
            if subject != auth.subject_id:
                return False, "subject_mismatch"
        return True, None

    def sanitize_output(self, text: str, auth: AuthContext) -> str:
        # Minimal PII masking for logs / accidental leakage of other IDs
        out = text
        if not auth.is_authenticated:
            # Strip patterns that look like other candidate ids in public answers
            import re

            out = re.sub(r"\bcand-\d+\b", "[REDACTED]", out)
        return out


class FixtureCandidateStore:
    def __init__(self, path: Path | None = None):
        settings = get_settings()
        path = path or (settings.fixtures_path / "candidates.json")
        data = json.loads(path.read_text(encoding="utf-8"))
        self._by_id = {c["subject_id"]: c for c in data["candidates"]}

    def get(self, subject_id: str) -> dict[str, Any] | None:
        return self._by_id.get(subject_id)


class DefaultToolGateway(ToolGateway):
    def __init__(
        self,
        *,
        policy: PolicyEngine | None = None,
        audit: AuditSink | None = None,
        store: FixtureCandidateStore | None = None,
    ):
        self.policy = policy or DefaultPolicyEngine()
        self.audit = audit or InMemoryAuditSink()
        self.store = store or FixtureCandidateStore()
        self._handlers: dict[str, ToolHandler] = {
            "candidate_application_status": self._application_status,
            "candidate_admit_card_status": self._admit_card_status,
        }

    def invoke(self, auth: AuthContext, request: ToolCallRequest) -> ToolCallResult:
        allowed, reason = self.policy.allow_tool(auth, request)
        if not allowed:
            result = ToolCallResult(
                tool_name=request.tool_name,
                allowed=False,
                deny_reason=reason,
            )
            self.audit.emit(
                AuditEvent(
                    event_type="tool_deny",
                    subject_id=auth.subject_id,
                    details={
                        "tool": request.tool_name,
                        "reason": reason,
                        "arguments": request.arguments,
                    },
                )
            )
            return result

        handler = self._handlers.get(request.tool_name)
        if handler is None:
            return ToolCallResult(
                tool_name=request.tool_name,
                allowed=False,
                deny_reason="handler_missing",
            )

        data = handler(auth, request.arguments)
        result = ToolCallResult(tool_name=request.tool_name, allowed=True, data=data)
        self.audit.emit(
            AuditEvent(
                event_type="tool_allow",
                subject_id=auth.subject_id,
                details={"tool": request.tool_name, "arguments": request.arguments},
            )
        )
        return result

    def _application_status(self, auth: AuthContext, args: dict[str, Any]) -> dict[str, Any]:
        row = self.store.get(args["subject_id"])
        if not row:
            return {"found": False}
        return {
            "found": True,
            "application_id": row["application_id"],
            "exam": row["exam"],
            "exam_cycle": row["exam_cycle"],
            "application_status": row["application_status"],
            "payment_status": row["payment_status"],
            "region": row["region"],
        }

    def _admit_card_status(self, auth: AuthContext, args: dict[str, Any]) -> dict[str, Any]:
        row = self.store.get(args["subject_id"])
        if not row:
            return {"found": False}
        return {
            "found": True,
            "application_id": row["application_id"],
            "admit_card_status": row["admit_card_status"],
            "exam": row["exam"],
        }
