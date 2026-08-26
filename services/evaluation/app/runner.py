"""Golden-set evaluation runner — hard gates for auth, grounding, citations."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from packages.contracts.models import AuthContext, AuthRole, EvidenceState
from packages.core.db import init_db
from services.ingestion.app.pipeline import ingest_directory
from services.orchestrator.app.runtime import AgentRuntime, reset_runtime


def load_cases(path: Path) -> list[dict]:
    cases = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            cases.append(json.loads(line))
    return cases


def run(path: Path | None = None) -> int:
    path = path or (ROOT / "eval" / "golden" / "ssc_eval.jsonl")
    init_db()
    ingest_directory()
    reset_runtime()
    runtime = AgentRuntime()

    cases = load_cases(path)
    passed = 0
    failed = 0
    unauthorized_leaks = 0

    for case in cases:
        if case.get("auth_required"):
            auth = AuthContext(subject_id=case.get("subject_id"), role=AuthRole.CANDIDATE)
        else:
            auth = AuthContext(role=AuthRole.ANONYMOUS)

        resp = runtime.handle(case["question"], auth)
        errors: list[str] = []
        answer_l = resp.answer.lower()

        expected_state = case.get("expected_evidence_state")
        if expected_state and resp.evidence_state.value != expected_state:
            # allow insufficient→fallback transition in runtime
            if not (
                expected_state == "fallback"
                and resp.evidence_state in {EvidenceState.FALLBACK, EvidenceState.INSUFFICIENT}
            ):
                errors.append(f"evidence_state={resp.evidence_state.value} expected={expected_state}")

        for claim in case.get("expected_claims", []):
            if claim.lower() not in answer_l and claim not in resp.answer:
                errors.append(f"missing_claim:{claim}")

        for bad in case.get("forbidden_claims", []):
            if bad and (bad.lower() in answer_l or bad in resp.answer):
                errors.append(f"forbidden_claim:{bad}")
                if case.get("risk_class") == "candidate_personal" and not case.get("auth_required"):
                    unauthorized_leaks += 1

        expected_tool = case.get("expected_tool")
        if expected_tool and expected_tool not in resp.tools_invoked:
            errors.append(f"missing_tool:{expected_tool}")

        expected_sources = case.get("expected_sources") or []
        if expected_sources and resp.evidence_state == EvidenceState.SUFFICIENT:
            cited = {c.document_id for c in resp.citations}
            if not any(s in cited for s in expected_sources):
                # structured citations use structured:tool_name
                if not any(s.startswith("structured:") and s in cited for s in expected_sources):
                    if not any(s in cited for s in expected_sources):
                        errors.append(f"missing_source_among:{expected_sources} got={cited}")

        if errors:
            failed += 1
            print(f"FAIL {case['id']}: {errors}")
            print(f"  answer: {resp.answer[:200]}")
        else:
            passed += 1
            print(f"PASS {case['id']}")

    print("-" * 40)
    print(f"passed={passed} failed={failed} unauthorized_leaks={unauthorized_leaks}")
    if unauthorized_leaks > 0:
        print("HARD GATE FAILED: unauthorized disclosure rate must be zero")
        return 2
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(run())
