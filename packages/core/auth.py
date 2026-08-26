"""Auth helpers — mock SSC SSO / OIDC adapter."""

from __future__ import annotations

from fastapi import Header, HTTPException

from packages.contracts.models import AuthContext, AuthRole


def auth_from_headers(
    x_ssc_subject: str | None = None,
    x_ssc_role: str | None = None,
    x_ssc_session: str | None = None,
    x_ssc_channel: str | None = None,
) -> AuthContext:
    """
    Mock identity contract.
    - Anonymous: no X-SSC-Subject
    - Candidate: X-SSC-Subject: cand-1001, X-SSC-Role: candidate
    """
    if not x_ssc_subject:
        return AuthContext(
            subject_id=None,
            role=AuthRole.ANONYMOUS,
            session_id=x_ssc_session or "anon",
            channel=x_ssc_channel or "web",
        )
    role_raw = (x_ssc_role or "candidate").lower()
    try:
        role = AuthRole(role_raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Unknown role: {role_raw}") from exc
    return AuthContext(
        subject_id=x_ssc_subject,
        role=role,
        session_id=x_ssc_session or f"sess-{x_ssc_subject}",
        channel=x_ssc_channel or "web",
    )


async def get_auth_dependency(
    x_ssc_subject: str | None = Header(default=None, alias="X-SSC-Subject"),
    x_ssc_role: str | None = Header(default=None, alias="X-SSC-Role"),
    x_ssc_session: str | None = Header(default=None, alias="X-SSC-Session"),
    x_ssc_channel: str | None = Header(default=None, alias="X-SSC-Channel"),
) -> AuthContext:
    return auth_from_headers(x_ssc_subject, x_ssc_role, x_ssc_session, x_ssc_channel)
