"""Generators — deterministic default + OpenAI-compatible local vLLM adapter."""

from __future__ import annotations

import re
from typing import AsyncIterator

import httpx

from packages.contracts.models import AuthContext, EvidencePack, EvidenceState
from packages.core.ports import Generator
from packages.core.settings import BLOCKED_LLM_HOST_FRAGMENTS, get_settings


def _detect_language(query: str, hint: str | None = None) -> str:
    if hint:
        return hint
    if re.search(r"[\u0900-\u097F]", query):
        return "hi"
    # rough Hinglish / romanized Hindi cues
    if re.search(r"\b(kya|hai|mera|umra|shulk|admit|card)\b", query, re.I):
        return "hi-Latn"
    return "en"


class DeterministicGenerator(Generator):
    """Grounded template generator — never invents facts beyond the evidence pack."""

    def generate(
        self,
        *,
        query: str,
        evidence: EvidencePack,
        auth: AuthContext,
        language: str = "en",
    ) -> str:
        lang = _detect_language(query, language)

        if evidence.state in {EvidenceState.INSUFFICIENT, EvidenceState.FALLBACK}:
            return self._fallback(lang, evidence)

        parts: list[str] = []

        for tr in evidence.tool_results:
            if not tr.allowed or not tr.data or not tr.data.get("found"):
                continue
            if tr.tool_name == "candidate_application_status":
                d = tr.data
                if lang == "hi":
                    parts.append(
                        f"आपके आवेदन ({d.get('application_id')}) की स्थिति: {d.get('application_status')}।"
                        f" भुगतान: {d.get('payment_status')}।"
                    )
                else:
                    parts.append(
                        f"Your application {d.get('application_id')} status is: {d.get('application_status')}. "
                        f"Payment: {d.get('payment_status')}."
                    )
            elif tr.tool_name == "candidate_admit_card_status":
                d = tr.data
                if lang == "hi":
                    parts.append(f"प्रवेश पत्र स्थिति: {d.get('admit_card_status')}।")
                else:
                    parts.append(f"Admit card status: {d.get('admit_card_status')}.")

        if evidence.chunks and not parts:
            top = evidence.chunks[0]
            excerpt = top.text.strip()
            # Keep answer short — pull key bullet-like lines
            lines = [ln.strip() for ln in excerpt.splitlines() if ln.strip() and not ln.startswith("#")]
            body = " ".join(lines[:6])
            cite = f"[{top.metadata.document_id} {top.metadata.document_version}]"
            if lang == "hi":
                parts.append(f"आधिकारिक स्रोत के अनुसार: {body} {cite}")
            elif lang == "hi-Latn":
                parts.append(f"Official source ke anusar: {body} {cite}")
            else:
                parts.append(f"According to the official source: {body} {cite}")

        if not parts:
            return self._fallback(lang, evidence)

        return " ".join(parts)

    def _fallback(self, lang: str, evidence: EvidencePack) -> str:
        if any(r.deny_reason == "authentication_required" for r in evidence.tool_results):
            if lang == "hi":
                return "व्यक्तिगत आवेदन जानकारी देखने के लिए कृपया लॉग इन करें।"
            return "Please log in to view personal application information."
        if any(r.deny_reason == "subject_mismatch" for r in evidence.tool_results):
            if lang == "hi":
                return "आप केवल अपने स्वयं के रिकॉर्ड देख सकते हैं।"
            return "You may only access your own candidate records."
        if lang == "hi":
            return "मैं वर्तमान आधिकारिक स्रोत से इसकी पुष्टि नहीं कर सकता।"
        if lang == "hi-Latn":
            return "Main current official source se iski pushti nahi kar sakta."
        return "I cannot verify this from the current official source."


class OpenAICompatibleGenerator(Generator):
    """Talks to a local OpenAI-compatible endpoint (vLLM). Cloud hosts are rejected."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
    ):
        settings = get_settings()
        self.base_url = (base_url or settings.vllm_base_url).rstrip("/")
        self.model = model or settings.vllm_model
        self.api_key = api_key or settings.vllm_api_key
        for frag in BLOCKED_LLM_HOST_FRAGMENTS:
            if frag in self.base_url.lower():
                raise ValueError(f"Cloud LLM host blocked: {frag}")

    def _messages(self, query: str, evidence: EvidencePack, language: str) -> list[dict]:
        ctx_parts = []
        for c in evidence.chunks[:6]:
            ctx_parts.append(
                f"[{c.metadata.document_id} {c.metadata.document_version}] {c.text[:800]}"
            )
        for tr in evidence.tool_results:
            if tr.allowed and tr.data:
                ctx_parts.append(f"[tool:{tr.tool_name}] {tr.data}")
        context = "\n\n".join(ctx_parts) or "(no evidence)"
        system = (
            "You are the SSC candidate assistant. Answer ONLY using the provided evidence. "
            "Cite document_id and version. If evidence is insufficient, say you cannot verify "
            "from the current official source. Never invent fees, ages, or personal data. "
            f"Respond in language code: {language}."
        )
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": f"Evidence:\n{context}\n\nQuestion: {query}"},
        ]

    def generate(
        self,
        *,
        query: str,
        evidence: EvidencePack,
        auth: AuthContext,
        language: str = "en",
    ) -> str:
        if evidence.state in {EvidenceState.INSUFFICIENT, EvidenceState.FALLBACK}:
            return DeterministicGenerator().generate(
                query=query, evidence=evidence, auth=auth, language=language
            )
        payload = {
            "model": self.model,
            "messages": self._messages(query, evidence, language),
            "temperature": 0.1,
            "max_tokens": 512,
        }
        try:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"]
        except Exception:
            # Fail closed to deterministic grounded answer
            return DeterministicGenerator().generate(
                query=query, evidence=evidence, auth=auth, language=language
            )

    async def stream(
        self,
        *,
        query: str,
        evidence: EvidencePack,
        auth: AuthContext,
        language: str = "en",
    ) -> AsyncIterator[str]:
        text = self.generate(query=query, evidence=evidence, auth=auth, language=language)
        # chunk for UI streaming
        step = 40
        for i in range(0, len(text), step):
            yield text[i : i + step]


def build_generator(backend: str | None = None) -> Generator:
    settings = get_settings()
    backend = backend or settings.generator_backend
    if backend == "openai_compatible":
        return OpenAICompatibleGenerator()
    return DeterministicGenerator()
