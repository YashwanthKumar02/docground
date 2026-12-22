"""FastAPI service: /api/ask streams retrieval results, then the grounded answer, as server-sent events."""
import json
import re
from contextlib import asynccontextmanager
from pathlib import Path

import anthropic
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import answer, guard
from .ingest import CAN_SEE
from .retrieve import MODES, Retriever

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web" / "dist"
RESULTS = ROOT / "eval" / "results.json"
state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    state["retriever"] = Retriever()
    yield


app = FastAPI(title="DocGround", lifespan=lifespan)


class Ask(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    group: str = "public"
    mode: str = "hybrid_rerank"


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@app.get("/api/health")
def health():
    return {"ok": "retriever" in state}


@app.get("/api/meta")
def meta():
    return {
        "groups": {g: sorted(v) for g, v in CAN_SEE.items()},
        "modes": MODES,
        "llm": answer.llm_available() and guard.budget_left() > 0,
        "passcode_required": bool(guard.PASSCODE),
        "model": answer.MODEL,
        "chunks": len(state["retriever"].chunks) if "retriever" in state else 0,
    }


@app.get("/api/evals")
def evals():
    if not RESULTS.exists():
        raise HTTPException(404, "no eval results yet; run python -m eval.run")
    return json.loads(RESULTS.read_text(encoding="utf-8"))


@app.post("/api/ask")
def ask(body: Ask, request: Request):
    if not guard.passcode_ok(request.headers.get("x-demo-passcode")):
        raise HTTPException(401, "wrong or missing demo passcode")
    if body.group not in CAN_SEE or body.mode not in MODES:
        raise HTTPException(400, "unknown group or mode")
    if not guard.allow(guard.client_ip(request.headers, request.client and request.client.host)):
        raise HTTPException(429, f"rate limit: {guard.PER_IP_PER_HOUR} questions per hour")

    def events():
        found = state["retriever"].search(body.question, body.group, body.mode)
        hits = found["hits"]
        yield sse("retrieval", {"abstain": found["abstain"], "hits": [
            {"n": n, "title": h["title"], "section": h["section"], "url": h["url"], "group": h["group"],
             "score": h["score"], "snippet": re.sub(r"(?<!\n)\n(?!\n)", " ", h["body"])[:700]}  # unwrap source lines
            for n, h in enumerate(hits, 1)]})

        if found["abstain"]:
            yield sse("delta", {"text": answer.NOT_FOUND})
            yield sse("done", {"mode": "abstain", "citations": [], "cost_usd": 0.0,
                               "note": "Best reranker score was below the abstain threshold, so no model call was made."})
            return
        if not answer.llm_available() or guard.budget_left() <= 0:
            yield sse("done", {"mode": "extractive", "citations": [], "cost_usd": 0.0,
                               "note": "AI answers are paused (no credentials or today's demo budget is used up). "
                                       "The passages below are the retrieved evidence."})
            return

        result: dict = {}
        try:
            for text in answer.stream_answer(body.question, hits, result):
                yield sse("delta", {"text": text})
        except (anthropic.AuthenticationError, TypeError):    # TypeError: the SDK found no credentials at all
            answer.mark_no_credentials()
            yield sse("done", {"mode": "extractive", "citations": [], "cost_usd": 0.0,
                               "note": "AI answers are unavailable (no API credentials). Showing retrieved passages."})
            return
        except anthropic.APIError as e:
            yield sse("done", {"mode": "error", "citations": [], "cost_usd": 0.0,
                               "note": f"The model call failed ({type(e).__name__}). Showing retrieved passages."})
            return

        guard.record_spend(result["cost_usd"])
        note = {"refusal": "The model declined to answer this question.",
                "max_tokens": "The answer was cut off at the length limit."}.get(result["stop_reason"], "")
        yield sse("done", {"mode": "llm", "text": answer.strip_invalid(result["text"], len(hits)),
                           "citations": answer.citations(result["text"], len(hits)),
                           "cost_usd": round(result["cost_usd"], 5), "note": note})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


if WEB.exists():
    app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = (WEB / path).resolve()
        return FileResponse(f if f.is_file() and WEB in f.parents else WEB / "index.html")
