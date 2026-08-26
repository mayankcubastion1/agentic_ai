"""Local hybrid index: dense + BM25 + RRF, with ACL / effective-date filters."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from rank_bm25 import BM25Okapi

from packages.contracts.models import AccessScope, AuthContext, AuthRole, ChunkMetadata, EvidenceChunk
from services.retrieval.app.embeddings import Embedder, HashEmbedder, cosine, tokenize


@dataclass
class IndexedChunk:
    chunk_id: str
    text: str
    metadata: ChunkMetadata
    vector: list[float]


@dataclass
class LocalHybridIndex:
    index_name: str
    alias: str
    chunks: list[IndexedChunk] = field(default_factory=list)
    _bm25: BM25Okapi | None = field(default=None, repr=False)
    _tokenized: list[list[str]] = field(default_factory=list, repr=False)

    def add(self, *, chunk_id: str, text: str, metadata: ChunkMetadata, vector: list[float]) -> None:
        self.chunks.append(IndexedChunk(chunk_id=chunk_id, text=text, metadata=metadata, vector=vector))
        self._bm25 = None

    def _ensure_bm25(self) -> None:
        if self._bm25 is None:
            self._tokenized = [tokenize(c.text) for c in self.chunks]
            self._bm25 = BM25Okapi(self._tokenized) if self._tokenized else None

    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        payload = {
            "index_name": self.index_name,
            "alias": self.alias,
            "chunks": [
                {
                    "chunk_id": c.chunk_id,
                    "text": c.text,
                    "metadata": c.metadata.model_dump(mode="json"),
                    "vector": c.vector,
                }
                for c in self.chunks
            ],
        }
        (directory / f"{self.index_name}.json").write_text(json.dumps(payload), encoding="utf-8")

    @classmethod
    def load(cls, directory: Path, *, alias: str | None = None, index_name: str | None = None) -> LocalHybridIndex:
        if index_name is None:
            alias_path = directory / "alias.json"
            if alias_path.exists():
                alias_data = json.loads(alias_path.read_text(encoding="utf-8"))
                index_name = alias_data["current"]
                alias = alias or alias_data.get("alias")
            else:
                # pick first index file
                files = list(directory.glob("ssc-public-*.json"))
                if not files:
                    raise FileNotFoundError(f"No index in {directory}")
                index_name = files[0].stem
        path = directory / f"{index_name}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        idx = cls(index_name=data["index_name"], alias=alias or data.get("alias", "ssc-public-current"))
        for row in data["chunks"]:
            idx.add(
                chunk_id=row["chunk_id"],
                text=row["text"],
                metadata=ChunkMetadata.model_validate(row["metadata"]),
                vector=row["vector"],
            )
        return idx


def rrf_fuse(
    ranked_lists: list[list[str]],
    *,
    k: int = 60,
) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranked in ranked_lists:
        for rank, cid in enumerate(ranked):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)


def _is_active(meta: ChunkMetadata, as_of: date | None = None) -> bool:
    as_of = as_of or date.today()
    if meta.effective_from and as_of < meta.effective_from:
        return False
    if meta.effective_until and as_of > meta.effective_until:
        return False
    return True


def _acl_allows(meta: ChunkMetadata, auth: AuthContext) -> bool:
    if meta.access_scope == AccessScope.PUBLIC:
        return True
    if meta.access_scope == AccessScope.AUTHENTICATED:
        return auth.is_authenticated
    if meta.access_scope == AccessScope.CANDIDATE_SELF:
        return auth.role == AuthRole.CANDIDATE and bool(auth.subject_id)
    return False


def filter_chunks(
    chunks: list[IndexedChunk],
    auth: AuthContext,
    *,
    drop_superseded: bool = True,
    respect_effective_dates: bool = True,
) -> list[IndexedChunk]:
    # Collect ids superseded by a currently-active document in the corpus
    superseded_ids: set[str] = set()
    if drop_superseded:
        for c in chunks:
            if c.metadata.supersedes_document_id and _is_active(c.metadata):
                superseded_ids.add(c.metadata.supersedes_document_id)

    out: list[IndexedChunk] = []
    for c in chunks:
        if drop_superseded and c.metadata.document_id in superseded_ids:
            continue
        if respect_effective_dates and not _is_active(c.metadata):
            continue
        if not _acl_allows(c.metadata, auth):
            continue
        out.append(c)
    return out


def lexical_rerank(query: str, candidates: list[EvidenceChunk]) -> list[EvidenceChunk]:
    q_tokens = set(tokenize(query))
    if not q_tokens:
        return candidates

    def score(chunk: EvidenceChunk) -> float:
        t_tokens = set(tokenize(chunk.text))
        overlap = len(q_tokens & t_tokens) / max(len(q_tokens), 1)
        return 0.65 * chunk.score + 0.35 * overlap

    return sorted(candidates, key=score, reverse=True)


class HybridRetriever:
    """Retriever port implementation using LocalHybridIndex."""

    def __init__(
        self,
        index: LocalHybridIndex,
        embedder: Embedder | None = None,
        *,
        top_k_dense: int = 20,
        top_k_sparse: int = 20,
        top_k_final: int = 8,
        rrf_k: int = 60,
        rerank: bool = True,
    ):
        self.index = index
        self.embedder = embedder or HashEmbedder()
        self.top_k_dense = top_k_dense
        self.top_k_sparse = top_k_sparse
        self.top_k_final = top_k_final
        self.rrf_k = rrf_k
        self.rerank = rerank

    def retrieve(
        self,
        query: str,
        *,
        auth: AuthContext,
        top_k: int = 8,
        filters: dict[str, Any] | None = None,
    ) -> list[EvidenceChunk]:
        filters = filters or {}
        eligible = filter_chunks(
            self.index.chunks,
            auth,
            drop_superseded=filters.get("drop_superseded", True),
            respect_effective_dates=filters.get("respect_effective_dates", True),
        )
        if not eligible:
            return []

        # Dense
        q_vec = self.embedder.embed(query)
        dense_scored = sorted(
            ((c.chunk_id, cosine(q_vec, c.vector)) for c in eligible),
            key=lambda x: x[1],
            reverse=True,
        )[: self.top_k_dense]
        dense_ids = [cid for cid, _ in dense_scored]

        # Sparse BM25 over eligible only
        tokenized = [tokenize(c.text) for c in eligible]
        bm25 = BM25Okapi(tokenized) if tokenized else None
        if bm25 is not None:
            scores = bm25.get_scores(tokenize(query))
            sparse_ranked = sorted(
                range(len(eligible)),
                key=lambda i: float(scores[i]),
                reverse=True,
            )[: self.top_k_sparse]
            sparse_ids = [eligible[i].chunk_id for i in sparse_ranked]
        else:
            sparse_ids = []

        fused = rrf_fuse([dense_ids, sparse_ids], k=self.rrf_k)
        by_id = {c.chunk_id: c for c in eligible}
        dense_map = dict(dense_scored)

        results: list[EvidenceChunk] = []
        for cid, rrf_score in fused[: max(top_k, self.top_k_final)]:
            c = by_id[cid]
            results.append(
                EvidenceChunk(
                    chunk_id=cid,
                    text=c.text,
                    score=float(rrf_score + 0.01 * dense_map.get(cid, 0.0)),
                    metadata=c.metadata,
                )
            )

        if self.rerank:
            results = lexical_rerank(query, results)

        # Optional language / exam filters
        if exam := filters.get("exam"):
            results = [r for r in results if r.metadata.exam == exam] or results
        if lang := filters.get("language"):
            preferred = [r for r in results if r.metadata.language == lang]
            if preferred:
                results = preferred + [r for r in results if r not in preferred]

        return results[:top_k]
