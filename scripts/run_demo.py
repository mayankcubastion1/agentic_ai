#!/usr/bin/env python3
"""Smoke demo for the two architectural control-flow invariants."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from packages.contracts.models import AuthContext, AuthRole, EvidenceState
from packages.core.db import init_db
from services.ingestion.app.pipeline import ingest_directory
from services.orchestrator.app.runtime import AgentRuntime, reset_runtime


def main() -> int:
    init_db()
    ingest_directory()
    reset_runtime()
    runtime = AgentRuntime()

    print("=" * 60)
    print("INVARIANT 1: public question → mandatory RAG → answer + citation")
    print("=" * 60)
    public = runtime.handle(
        "What is the CGL 2026 age limit for UR category?",
        AuthContext(role=AuthRole.ANONYMOUS),
    )
    print("answer:", public.answer)
    print("evidence_state:", public.evidence_state.value)
    print("citations:", [f"{c.document_id}:{c.document_version}" for c in public.citations])
    assert public.evidence_state == EvidenceState.SUFFICIENT
    assert any(c.document_id == "ssc-cgl-2026-notification" for c in public.citations)
    assert "30 years" not in public.answer  # superseded draft must not win
    print("OK\n")

    print("=" * 60)
    print("INVARIANT 2a: anonymous personal query → tool DENY / login prompt")
    print("=" * 60)
    anon = runtime.handle(
        "My payment is successful but what is my application status?",
        AuthContext(role=AuthRole.ANONYMOUS),
    )
    print("answer:", anon.answer)
    print("tools:", anon.tools_invoked)
    assert "candidate_application_status" in anon.tools_invoked
    assert anon.evidence_state in {EvidenceState.FALLBACK, EvidenceState.INSUFFICIENT}
    print("OK\n")

    print("=" * 60)
    print("INVARIANT 2b: authenticated matching subject → read fixture")
    print("=" * 60)
    auth = AuthContext(subject_id="cand-1001", role=AuthRole.CANDIDATE)
    ok = runtime.handle("What is my application status?", auth)
    print("answer:", ok.answer)
    assert ok.evidence_state == EvidenceState.SUFFICIENT
    assert "CGL2026-1001" in ok.answer or "Under Scrutiny" in ok.answer
    print("OK\n")

    print("=" * 60)
    print("INVARIANT 2c: subject mismatch → DENY")
    print("=" * 60)
    # Simulate hostile tool args via gateway directly
    from packages.contracts.models import ToolCallRequest
    from services.tool_gateway.app.tools import DefaultToolGateway

    gw = DefaultToolGateway()
    denied = gw.invoke(
        AuthContext(subject_id="cand-1001", role=AuthRole.CANDIDATE),
        ToolCallRequest(
            tool_name="candidate_application_status",
            arguments={"subject_id": "cand-2002"},
        ),
    )
    print("allowed:", denied.allowed, "reason:", denied.deny_reason)
    assert denied.allowed is False
    assert denied.deny_reason == "subject_mismatch"
    print("OK\n")

    print("=" * 60)
    print("INVARIANT 3: unknown fact → safe fallback")
    print("=" * 60)
    unknown = runtime.handle(
        "What is the secret internal cut-off formula for Mars exams?",
        AuthContext(role=AuthRole.ANONYMOUS),
    )
    print("answer:", unknown.answer)
    print("evidence_state:", unknown.evidence_state.value)
    assert unknown.evidence_state in {EvidenceState.FALLBACK, EvidenceState.INSUFFICIENT}
    assert "cannot verify" in unknown.answer.lower()
    print("OK\n")

    print("All demo invariants passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
