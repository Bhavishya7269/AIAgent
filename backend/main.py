import asyncio
import json
import logging
import os
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).with_name(".env"))

def build_cors_settings() -> dict:
    """Build normalized CORS options from environment variables."""
    raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    allow_origins = [origin.strip().rstrip("/") for origin in raw_origins if origin.strip()]
    allow_origin_regex = os.getenv("ALLOWED_ORIGIN_REGEX", "").strip() or None
    return {
        "allow_origins": allow_origins,
        "allow_origin_regex": allow_origin_regex,
        "allow_methods": ["GET", "POST"],
        "allow_headers": ["*"],
    }


app = FastAPI(title="AI Research Assistant")
app.add_middleware(CORSMiddleware, **build_cors_settings())

REPORT_TTL = 600
MAX_ACTIVE = 8
MAX_JOBS = 100
logger = logging.getLogger(__name__)


@dataclass
class Job:
    events: list[str] = field(default_factory=list)
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    finished_at: float | None = None
    task: asyncio.Task | None = None

    def emit(self, event: str, data: dict) -> None:
        number = len(self.events) + 1
        self.events.append(f"id: {number}\nevent: {event}\ndata: {json.dumps(data)}\n\n")
        self.changed.set()
        self.changed = asyncio.Event()

    @contextmanager
    def stage(self, name: str):
        self.emit("agent_update", {"id": name, "status": "running"})
        try:
            yield
        except Exception:
            self.emit("agent_update", {"id": name, "status": "failed"})
            raise
        self.emit("agent_update", {"id": name, "status": "done"})


jobs: dict[str, Job] = {}


class ResearchRequest(BaseModel):
    topic: str = Field(max_length=300)


class ResearchError(Exception):
    """A failure that can be explained directly to the reader."""


async def ask_llm(client: httpx.AsyncClient, role: str, prompt: str) -> str:
    try:
        response = await client.post(
            "https://openrouter.ai/api/v1/chat/completions",
            json={
                "model": os.getenv("OPENROUTER_MODEL") or "openrouter/free",
                "messages": [
                    {"role": "system", "content": f"You are a {role}. Distinguish evidence from assumptions. Never invent sources or claim to have searched the web."},
                    {"role": "user", "content": prompt},
                ],
            },
        )
    except httpx.TimeoutException as exc:
        raise ResearchError("OpenRouter timed out. Try generating the report again.") from exc
    except httpx.RequestError as exc:
        raise ResearchError("The backend could not reach OpenRouter. Try again shortly.") from exc

    if response.is_error:
        messages = {
            401: "OpenRouter rejected the backend API key. Check OPENROUTER_API_KEY and restart the backend.",
            402: "OpenRouter requires more credit for this request. Check the configured model and account.",
            403: "OpenRouter refused this request. Check your model access or try a different topic.",
            429: "OpenRouter reached its rate limit. Wait a moment and try again.",
        }
        raise ResearchError(messages.get(response.status_code, f"OpenRouter returned HTTP {response.status_code}. Try again shortly."))
    try:
        answer = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ResearchError("OpenRouter returned an incomplete response. Try again.") from exc
    if not isinstance(answer, str) or not answer.strip():
        raise ResearchError("OpenRouter returned an empty response. Try again.")
    return answer.strip()


def demo_report(topic: str) -> str:
    return (
        f"# {topic}\n\n"
        "> Demo mode · Sample research outline\n\n"
        "## Research question\n\n"
        f"What would someone need to know to make a decision about {topic}?\n\n"
        "## Evidence to collect\n\n"
        "- Find a primary source that defines the topic and when its data was collected.\n"
        "- Compare two concrete examples. Record what each one measures and who it applies to.\n"
        "- Look for a case that challenges the initial explanation.\n\n"
        "## Next step\n\n"
        f"Choose one specific use case for {topic} and identify a measurable outcome."
    )


async def run_agents(job: Job, topic: str, api_key: str) -> None:
    try:
        if api_key:
            async with httpx.AsyncClient(
                timeout=60.0,
                headers={"Authorization": f"Bearer {api_key}", "X-Title": "AI Research Assistant"},
            ) as client:
                with job.stage("researcher"):
                    notes = await ask_llm(
                        client, "researcher",
                        f"Prepare concise background notes and open questions on this topic:\n{topic}",
                    )
                with job.stage("analyst"):
                    analysis = await ask_llm(
                        client, "analyst",
                        f"Assess the strength of these notes, tradeoffs and gaps for {topic}:\n{notes}",
                    )
                with job.stage("writer"):
                    report = await ask_llm(
                        client, "report writer",
                        f"Write a Markdown brief on {topic} with findings, uncertainties and next steps."
                        f"\nNotes:\n{notes}\nAnalysis:\n{analysis}",
                    )
        else:
            for stage in ("researcher", "analyst", "writer"):
                with job.stage(stage):
                    await asyncio.sleep(0.35)
            report = demo_report(topic)
        job.emit("completed", {"report": report})
    except Exception as exc:
        if not isinstance(exc, ResearchError):
            logger.exception("Research failed")
        job.emit("error_event", {"message": str(exc) if isinstance(exc, ResearchError) else "Research could not finish. Try again."})
    finally:
        job.finished_at = time.monotonic()
        job.task = None


def prune_jobs() -> None:
    cutoff = time.monotonic() - REPORT_TTL
    for job_id, job in list(jobs.items()):
        if job.finished_at is not None and job.finished_at <= cutoff:
            del jobs[job_id]


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
async def home():
    return RedirectResponse("/docs")


@app.api_route("/health", methods=["GET", "HEAD"])
async def health():
    return {"status": "ok"}


@app.post("/api/research")
async def start_research(req: ResearchRequest):
    topic = " ".join(req.topic.split())
    if not topic:
        raise HTTPException(400, "Enter a research topic.")
    prune_jobs()
    if sum(job.finished_at is None for job in jobs.values()) >= MAX_ACTIVE:
        raise HTTPException(429, "All research slots are busy. Try again shortly.")
    if len(jobs) >= MAX_JOBS:
        oldest = min((key for key in jobs if jobs[key].finished_at is not None), key=lambda key: jobs[key].finished_at)
        del jobs[oldest]

    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    job_id = str(uuid.uuid4())
    job = jobs[job_id] = Job()
    job.task = asyncio.create_task(run_agents(job, topic, api_key))
    return {"job_id": job_id, "mode": "live" if api_key else "demo"}


@app.get("/api/research/{job_id}/stream")
async def stream_research(job_id: str, last_event_id: int = Header(default=0, ge=0)):
    prune_jobs()
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "This research session has expired or does not exist.")
    if last_event_id > len(job.events):
        raise HTTPException(400, "Unknown event ID.")
    if job.finished_at is not None and last_event_id == len(job.events):
        return Response(status_code=204)

    async def event_stream():
        cursor = last_event_id
        while True:
            while cursor < len(job.events):
                yield job.events[cursor]
                cursor += 1
            if job.finished_at is not None:
                break
            try:
                await asyncio.wait_for(job.changed.wait(), timeout=15)
            except TimeoutError:
                yield ": keep-alive\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
    })


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        proxy_headers=True,
        forwarded_allow_ips="*",
    )
