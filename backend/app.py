"""Local synthetic SSE showcase. No external model or cloud services are used."""
from __future__ import annotations
import asyncio
import json
import os
import re
import secrets
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

SOURCES = [{"id": "demo-1", "title": "Fictional hotel service guide", "excerpt": "Room-control changes require a confirmed guest request; staff review handles exceptions."}]
ORIGINS = {"http://127.0.0.1:8375", "http://localhost:8375"}


class Prompt(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    content: str = Field(min_length=1, max_length=2000)
    scenario: str = Field(pattern="^(normal|slow|failure)$", default="normal")


def create_app(database: str | Path | None = None, delay: float = 0.06) -> FastAPI:
    path = Path(database or Path(__file__).resolve().parent / "data" / "demo.sqlite")
    path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect():
        db = sqlite3.connect(path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
          CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY,csrf TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY,session TEXT NOT NULL,title TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS turns(id TEXT PRIMARY KEY,conversation TEXT NOT NULL,question TEXT NOT NULL,
            answer TEXT NOT NULL DEFAULT '',status TEXT NOT NULL,scenario TEXT NOT NULL,cancel INTEGER NOT NULL DEFAULT 0,
            created INTEGER NOT NULL DEFAULT (unixepoch()));
          CREATE UNIQUE INDEX IF NOT EXISTS one_running ON turns(conversation) WHERE status='running';
        """)

    def finish(turn: str, status: str):
        with connect() as db:
            db.execute("UPDATE turns SET status=? WHERE id=? AND status='running'", (status, turn))

    @asynccontextmanager
    async def lifespan(_):
        with connect() as db:
            db.execute("UPDATE turns SET status='interrupted' WHERE status='running'")
        yield

    app = FastAPI(title="AIO Chat SSE — synthetic showcase", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.middleware("http")
    async def local_browser_boundary(request: Request, call_next):
        if request.method == "POST" and request.headers.get("origin") not in ORIGINS:
            from starlette.responses import JSONResponse
            return JSONResponse({"detail": "Use the local demonstration interface"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def session(request: Request, write: bool = False) -> str:
        with connect() as db:
            row = db.execute("SELECT id,csrf FROM sessions WHERE id=?", (request.cookies.get("aio_sse_session", ""),)).fetchone()
        if row is None:
            raise HTTPException(401, "Start a local demo session")
        if write and not secrets.compare_digest(request.headers.get("x-demo-csrf", ""), row["csrf"]):
            raise HTTPException(403, "Invalid request token")
        return row["id"]

    def owner(request: Request, conversation: str, write: bool = False):
        sid = session(request, write)
        with connect() as db:
            row = db.execute("SELECT id FROM conversations WHERE id=? AND session=?", (conversation, sid)).fetchone()
        if row is None:
            raise HTTPException(404, "Conversation not found")
        return sid

    @app.get("/api/session")
    def start_session(request: Request, response: Response):
        with connect() as db:
            row = db.execute("SELECT id,csrf FROM sessions WHERE id=?", (request.cookies.get("aio_sse_session", ""),)).fetchone()
            if row is None:
                sid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                db.execute("INSERT INTO sessions VALUES (?,?)", (sid, csrf))
            else:
                sid, csrf = row["id"], row["csrf"]
        response.set_cookie("aio_sse_session", sid, httponly=True, samesite="strict", path="/", max_age=86400)
        return {"csrf": csrf, "provider": "scripted-local", "sources": SOURCES}

    @app.get("/api/conversations")
    def conversations(request: Request):
        sid = session(request)
        with connect() as db:
            return [dict(r) for r in db.execute("SELECT id,title FROM conversations WHERE session=? ORDER BY rowid DESC", (sid,))]

    @app.post("/api/conversations")
    def new_conversation(request: Request):
        sid = session(request, True)
        cid = str(uuid4())
        with connect() as db:
            if db.execute("SELECT count(*) FROM conversations WHERE session=?", (sid,)).fetchone()[0] >= 20:
                raise HTTPException(429, "Local demo limit: 20 conversations per session")
            db.execute("INSERT INTO conversations VALUES (?,?,?)", (cid, sid, "New conversation"))
        return {"id": cid, "title": "New conversation"}

    @app.get("/api/conversations/{cid}")
    def history(cid: str, request: Request):
        owner(request, cid)
        with connect() as db:
            return {"id": cid, "turns": [dict(r) for r in db.execute(
                "SELECT id,question,answer,status,scenario FROM turns WHERE conversation=? ORDER BY rowid", (cid,))]}

    @app.post("/api/conversations/{cid}/stop")
    def stop(cid: str, request: Request):
        owner(request, cid, True)
        with connect() as db:
            db.execute("UPDATE turns SET cancel=1 WHERE conversation=? AND status='running'", (cid,))
        return {"stop_requested": True}

    @app.post("/api/conversations/{cid}/stream")
    def stream(cid: str, prompt: Prompt, request: Request):
        owner(request, cid, True)
        content = prompt.content.strip()
        if not content:
            raise HTTPException(422, "Enter a question")
        tid = str(uuid4())
        with connect() as db:
            if db.execute("SELECT count(*) FROM turns WHERE conversation=?", (cid,)).fetchone()[0] >= 30:
                raise HTTPException(429, "Local demo limit: 30 turns per conversation")
            try:
                db.execute("INSERT INTO turns(id,conversation,question,status,scenario) VALUES (?,?,?,'running',?)", (tid, cid, content, prompt.scenario))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "A reply is already streaming") from None
            db.execute("UPDATE conversations SET title=? WHERE id=? AND title='New conversation'", (content[:42], cid))

        def event(name: str, payload: dict) -> str:
            return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

        async def generate():
            completed = False
            answer = (
                "This is a scripted SSE demonstration, not a live AI answer.\n\n"
                "For a hotel service request, I would first confirm the guest’s intended change, show the relevant room state, "
                "and ask a member of staff to review any exception. A proposed action should remain separate from the system that can execute it.\n\n"
                "The fictional service guide is displayed below as an example source reference. No search or retrieval model was called.\n\n"
                "You can watch each text chunk arrive, stop the stream, and reload this conversation to inspect the saved partial response. "
                "The status distinguishes completed, stopped, failed and interrupted replies."
            )
            try:
                yield event("user", {"id": tid, "question": content})
                yield event("citations", {"sources": SOURCES})
                for index, chunk in enumerate(re.findall(r"\S+\s*", answer)):
                    if await request.is_disconnected():
                        finish(tid, "stopped")
                        return
                    with connect() as db:
                        cancelled = db.execute("SELECT cancel FROM turns WHERE id=?", (tid,)).fetchone()[0]
                    if cancelled:
                        finish(tid, "stopped")
                        completed = True
                        yield event("done", {"id": tid, "status": "stopped"})
                        return
                    if prompt.scenario == "failure" and index == 18:
                        finish(tid, "failed")
                        completed = True
                        yield event("error", {"id": tid, "error": "Simulated provider failure; partial response saved."})
                        return
                    with connect() as db:
                        db.execute("UPDATE turns SET answer=answer||? WHERE id=?", (chunk, tid))
                    yield event("delta", {"text": chunk})
                    await asyncio.sleep(delay * (3 if prompt.scenario == "slow" else 1))
                finish(tid, "completed")
                completed = True
                yield event("done", {"id": tid, "status": "completed"})
            finally:
                if not completed:
                    finish(tid, "stopped")

        return StreamingResponse(generate(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    return app


app = create_app()
