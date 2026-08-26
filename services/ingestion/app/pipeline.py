"""Document ingestion: parse markdown with YAML frontmatter, chunk, embed, index."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

from packages.contracts.models import AccessScope, ChunkMetadata
from packages.core.db import ChunkRow, DocumentRow, init_db, get_session_factory
from packages.core.settings import get_settings
from services.retrieval.app.embeddings import HashEmbedder, embedder_from_settings
from services.retrieval.app.local_index import LocalHybridIndex


FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.DOTALL)


def _parse_date(value: Any) -> date | None:
    if value is None or value == "null":
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def parse_markdown_doc(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_text(encoding="utf-8")
    match = FRONTMATTER_RE.match(raw)
    if not match:
        return {}, raw
    meta = yaml.safe_load(match.group(1)) or {}
    body = match.group(2).strip()
    return meta, body


def chunk_text(text: str, *, max_chars: int = 700, overlap: int = 80) -> list[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    buf = ""
    for para in paragraphs:
        if not buf:
            buf = para
        elif len(buf) + 2 + len(para) <= max_chars:
            buf = f"{buf}\n\n{para}"
        else:
            chunks.append(buf)
            # overlap tail
            tail = buf[-overlap:] if overlap and len(buf) > overlap else buf
            buf = f"{tail}\n\n{para}" if overlap else para
    if buf:
        chunks.append(buf)
    return chunks or [text]


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_metadata(meta: dict[str, Any], settings) -> ChunkMetadata:
    scope = meta.get("access_scope", "public")
    return ChunkMetadata(
        document_id=str(meta["document_id"]),
        document_version=str(meta.get("document_version", "v1")),
        document_type=str(meta.get("document_type", "notification")),
        exam=meta.get("exam"),
        exam_cycle=str(meta["exam_cycle"]) if meta.get("exam_cycle") is not None else None,
        language=str(meta.get("language", "en")),
        section=meta.get("section"),
        page=meta.get("page"),
        effective_from=_parse_date(meta.get("effective_from")),
        effective_until=_parse_date(meta.get("effective_until")),
        supersedes_document_id=meta.get("supersedes_document_id"),
        classification=str(meta.get("classification", "public")),
        access_scope=AccessScope(scope),
        content_hash="",
        parser_version="md-v1",
        chunking_version="chunk-v1",
        embedding_model_version=settings.embedding_model_version,
    )


def ingest_directory(docs_path: Path | None = None) -> LocalHybridIndex:
    settings = get_settings()
    docs_path = docs_path or settings.sample_docs_path
    settings.index_path.mkdir(parents=True, exist_ok=True)
    init_db()

    embedder = embedder_from_settings(settings)
    index = LocalHybridIndex(index_name=settings.index_name, alias=settings.index_alias)
    Session = get_session_factory()

    files = sorted(docs_path.glob("*.md"))
    with Session() as session:
        for path in files:
            meta_raw, body = parse_markdown_doc(path)
            if "document_id" not in meta_raw:
                continue
            base_meta = build_metadata(meta_raw, settings)
            doc_hash = content_hash(body)
            base_meta.content_hash = doc_hash

            session.merge(
                DocumentRow(
                    document_id=base_meta.document_id,
                    document_version=base_meta.document_version,
                    title=str(meta_raw.get("title", base_meta.document_id)),
                    path=str(path),
                    meta_json=base_meta.model_dump_json(),
                    content_hash=doc_hash,
                    created_at=datetime.utcnow(),
                )
            )

            pieces = chunk_text(body)
            for i, piece in enumerate(pieces):
                chunk_id = f"{base_meta.document_id}::{base_meta.document_version}::{i}"
                chunk_meta = base_meta.model_copy(deep=True)
                chunk_meta.content_hash = content_hash(piece)
                vector = embedder.embed(piece)
                index.add(
                    chunk_id=chunk_id,
                    text=piece,
                    metadata=chunk_meta,
                    vector=vector,
                )
                session.merge(
                    ChunkRow(
                        chunk_id=chunk_id,
                        document_id=base_meta.document_id,
                        text=piece,
                        meta_json=chunk_meta.model_dump_json(),
                        embedding_json=json.dumps(vector),
                    )
                )
        session.commit()

    index.save(settings.index_path)
    # Write alias pointer for blue/green style swaps
    alias_path = settings.index_path / "alias.json"
    alias_path.write_text(
        json.dumps({"alias": settings.index_alias, "current": settings.index_name}, indent=2),
        encoding="utf-8",
    )
    return index


def main() -> None:
    index = ingest_directory()
    print(f"Ingested {len(index.chunks)} chunks into {index.index_name} (alias={index.alias})")


if __name__ == "__main__":
    main()
