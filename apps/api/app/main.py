"""FastAPI conversation gateway."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.responses import Response

from packages.contracts.models import (
    AuthContext,
    ChatRequest,
    ChatResponse,
    PlatformCapabilities,
)
from packages.core.auth import get_auth_dependency
from packages.core.settings import get_settings
from services.orchestrator.app.runtime import get_runtime

REQUESTS = Counter("ssc_chat_requests_total", "Chat requests", ["channel", "role"])
LATENCY = Histogram("ssc_chat_latency_seconds", "Chat latency")
TOOL_DENIES = Counter("ssc_tool_denies_total", "Tool gateway denies")

app = FastAPI(
    title="SSC GenAI Platform",
    version="0.1.0",
    description="On-prem agentic RAG chatbot — mandatory retrieval, auth outside the model.",
)

WEB_DIR = Path(__file__).resolve().parents[2] / "web"
if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.on_event("startup")
def _startup() -> None:
    # Warm index / runtime
    get_runtime()


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


@app.get("/readyz")
def readyz() -> dict:
    settings = get_settings()
    ready = settings.index_path.exists()
    return {"status": "ready" if ready else "degraded", "index_path": str(settings.index_path)}


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/v1/platform/capabilities", response_model=PlatformCapabilities)
def capabilities() -> PlatformCapabilities:
    settings = get_settings()
    return PlatformCapabilities(
        channels=["web", "mobile", "whatsapp_stub", "umang_stub"],
        languages=["en", "hi", "hi-Latn"],
        generator_backend=settings.generator_backend,
        retrieval_mode="hybrid_bm25_dense_rrf",
        agents=["supervisor", "knowledge", "exam", "candidate", "evidence_verifier", "composer"],
        tools=["candidate_application_status", "candidate_admit_card_status"],
        cloud_llm_allowed=False,
    )


@app.post("/v1/chat", response_model=ChatResponse)
def chat(body: ChatRequest, auth: AuthContext = Depends(get_auth_dependency)) -> ChatResponse:
    auth.channel = body.channel or auth.channel
    REQUESTS.labels(channel=auth.channel, role=auth.role.value).inc()
    t0 = time.perf_counter()
    runtime = get_runtime()
    response = runtime.handle(body.message, auth, body.conversation_id)
    LATENCY.observe(time.perf_counter() - t0)
    if any("deny" in t for t in []):  # placeholder
        pass
    return response


@app.post("/v1/chat/stream")
async def chat_stream(body: ChatRequest, auth: AuthContext = Depends(get_auth_dependency)):
    auth.channel = body.channel or auth.channel
    runtime = get_runtime()
    response = runtime.handle(body.message, auth, body.conversation_id)

    async def event_gen():
        text = response.answer
        step = 32
        for i in range(0, len(text), step):
            chunk = text[i : i + step]
            yield f"data: {chunk}\n\n"
        meta = response.model_dump_json()
        yield f"event: done\ndata: {meta}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    index_path = WEB_DIR / "index.html"
    if index_path.exists():
        return HTMLResponse(index_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>SSC GenAI</h1><p>Web UI missing.</p>")


# Channel adapter stubs (WhatsApp / UMANG) — contracts only
@app.post("/v1/channels/whatsapp/webhook")
async def whatsapp_stub(request: Request) -> dict:
    return {
        "status": "accepted_stub",
        "message": "WhatsApp Business adapter scaffold — wire to conversation API in production.",
    }


@app.post("/v1/channels/umang/webhook")
async def umang_stub(request: Request) -> dict:
    return {
        "status": "accepted_stub",
        "message": "UMANG adapter scaffold — wire to conversation API in production.",
    }
