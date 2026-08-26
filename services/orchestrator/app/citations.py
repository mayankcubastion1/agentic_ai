"""Citation validation and light output policy."""

from __future__ import annotations

import re

from packages.contracts.models import Citation, EvidencePack


CITE_RE = re.compile(r"\[([^\]]+?)\s+(v\d+)\]")


def citations_from_evidence(pack: EvidencePack) -> list[Citation]:
    seen: set[str] = set()
    out: list[Citation] = []
    for c in pack.chunks:
        key = f"{c.metadata.document_id}:{c.metadata.document_version}"
        if key in seen:
            continue
        seen.add(key)
        out.append(
            Citation(
                document_id=c.metadata.document_id,
                document_version=c.metadata.document_version,
                section=c.metadata.section,
                page=c.metadata.page,
                excerpt=c.text[:180],
            )
        )
    for tr in pack.tool_results:
        if tr.allowed and tr.data and tr.data.get("found"):
            key = f"tool:{tr.tool_name}"
            if key in seen:
                continue
            seen.add(key)
            out.append(
                Citation(
                    document_id=f"structured:{tr.tool_name}",
                    document_version="live",
                    section="candidate_record",
                    excerpt=str(tr.data)[:180],
                )
            )
    return out


def validate_citations(answer: str, pack: EvidencePack) -> tuple[str, list[Citation]]:
    """Ensure cited docs exist in the evidence pack; drop hallucinated cites."""
    allowed = {
        (c.metadata.document_id, c.metadata.document_version) for c in pack.chunks
    }
    citations = citations_from_evidence(pack)

    def _replace(match: re.Match) -> str:
        doc_id, ver = match.group(1).strip(), match.group(2).strip()
        if (doc_id, ver) in allowed:
            return match.group(0)
        return ""

    cleaned = CITE_RE.sub(_replace, answer)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned, citations
