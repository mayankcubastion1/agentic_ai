"""Evidence sufficiency judge — prefers refusal over hallucination."""

from __future__ import annotations

import re

from packages.contracts.models import EvidencePack, EvidenceState, ToolCallResult
from services.retrieval.app.embeddings import tokenize


PERSONAL_RE = re.compile(
    r"\b(my|mera|meri|application status|admit card|payment|status)\b",
    re.IGNORECASE,
)
FACT_HINTS = re.compile(
    r"\b(age|limit|fee|syllabus|eligibility|date|cutoff|cut[- ]?off|qualification|"
    r"उम्र|आयु|शुल्क|पात्रता)\b",
    re.IGNORECASE,
)

# Very common tokens that should not alone prove relevance
STOP = {
    "the", "a", "an", "is", "are", "what", "for", "of", "in", "to", "and", "or",
    "ssc", "exam", "candidate", "क्या", "है", "के", "की", "में", "और",
}


def _tool_has_data(results: list[ToolCallResult]) -> bool:
    return any(r.allowed and r.data and r.data.get("found") for r in results)


def _content_overlap(query: str, text: str) -> float:
    q = {t for t in tokenize(query) if t not in STOP and len(t) > 2}
    if not q:
        return 0.0
    t = set(tokenize(text))
    return len(q & t) / len(q)


def judge_evidence(query: str, pack: EvidencePack) -> EvidencePack:
    """
    Mark pack.state based on whether retrieved evidence / tools can support an answer.
    """
    gaps: list[str] = list(pack.gaps)
    has_chunks = bool(pack.chunks)
    personal = bool(PERSONAL_RE.search(query))

    if personal:
        if _tool_has_data(pack.tool_results):
            pack.state = EvidenceState.SUFFICIENT
            pack.gaps = []
            return pack
        denied = any(not r.allowed for r in pack.tool_results)
        if denied:
            gaps.append("authorized_candidate_record_unavailable")
        else:
            gaps.append("candidate_tool_result_missing")
        pack.gaps = gaps
        pack.state = EvidenceState.INSUFFICIENT
        return pack

    if has_chunks:
        top = pack.chunks[0]
        overlap = _content_overlap(query, top.text)
        # Require meaningful lexical support — prevents weakly related FAQ hits
        # from becoming "confident" answers to unrelated questions.
        if top.text.strip() and top.score > 0 and overlap >= 0.34:
            pack.state = EvidenceState.SUFFICIENT
            pack.gaps = []
            return pack
        if overlap < 0.34:
            gaps.append("low_query_overlap")
        else:
            gaps.append("low_relevance_chunks")
    else:
        gaps.append("no_retrieved_chunks")

    pack.gaps = gaps
    pack.state = EvidenceState.INSUFFICIENT
    return pack


def gap_query(query: str, pack: EvidencePack) -> str:
    """Produce a focused follow-up retrieval query from gaps."""
    if "no_retrieved_chunks" in pack.gaps or "low_relevance_chunks" in pack.gaps:
        return f"SSC official notification {query}"
    if "low_query_overlap" in pack.gaps:
        return f"SSC official policy document {query}"
    return query
