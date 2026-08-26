"""Conversation isolation store."""

from __future__ import annotations

import json
from datetime import datetime
from uuid import uuid4

from packages.contracts.models import AuditEvent, AuthContext
from packages.core.db import AuditEventRow, ConversationRow, MessageRow, get_session_factory, init_db
from packages.core.ports import AuditSink, ConversationStore


class SqlConversationStore(ConversationStore):
    def __init__(self) -> None:
        init_db()

    def get_or_create(self, conversation_id: str | None, auth: AuthContext) -> str:
        Session = get_session_factory()
        cid = conversation_id or str(uuid4())
        with Session() as session:
            row = session.get(ConversationRow, cid)
            if row is None:
                row = ConversationRow(
                    id=cid,
                    subject_id=auth.subject_id,
                    channel=auth.channel,
                    created_at=datetime.utcnow(),
                    updated_at=datetime.utcnow(),
                )
                session.add(row)
                session.commit()
            else:
                # Isolation: authenticated users cannot read another subject's conversation
                if auth.subject_id and row.subject_id and row.subject_id != auth.subject_id:
                    raise PermissionError("conversation_subject_mismatch")
                if auth.subject_id and row.subject_id is None:
                    row.subject_id = auth.subject_id
                    session.commit()
        return cid

    def append_turn(
        self,
        conversation_id: str,
        *,
        role: str,
        content: str,
        subject_id: str | None,
        meta: dict | None = None,
    ) -> None:
        Session = get_session_factory()
        with Session() as session:
            session.add(
                MessageRow(
                    conversation_id=conversation_id,
                    role=role,
                    content=content,
                    subject_id=subject_id,
                    meta_json=json.dumps(meta or {}),
                    created_at=datetime.utcnow(),
                )
            )
            conv = session.get(ConversationRow, conversation_id)
            if conv:
                conv.updated_at = datetime.utcnow()
            session.commit()

    def history(self, conversation_id: str, subject_id: str | None, limit: int = 10) -> list[dict]:
        Session = get_session_factory()
        with Session() as session:
            conv = session.get(ConversationRow, conversation_id)
            if conv is None:
                return []
            if subject_id and conv.subject_id and conv.subject_id != subject_id:
                raise PermissionError("conversation_subject_mismatch")
            from sqlalchemy import select

            rows = list(
                session.scalars(
                    select(MessageRow)
                    .where(MessageRow.conversation_id == conversation_id)
                    .order_by(MessageRow.id.desc())
                    .limit(limit)
                )
            )
            return [
                {"role": r.role, "content": r.content, "subject_id": r.subject_id}
                for r in reversed(rows)
            ]


class SqlAuditSink(AuditSink):
    def __init__(self) -> None:
        init_db()
        self.events: list[AuditEvent] = []

    def emit(self, event: AuditEvent) -> None:
        self.events.append(event)
        Session = get_session_factory()
        with Session() as session:
            session.add(
                AuditEventRow(
                    id=event.event_id,
                    event_type=event.event_type,
                    timestamp=event.timestamp,
                    subject_id=event.subject_id,
                    conversation_id=event.conversation_id,
                    details_json=json.dumps(event.details),
                )
            )
            session.commit()
