import asyncio
import json
import os
import time
import unittest
from unittest.mock import patch

import httpx

import main


def events(response):
    return [
        (lines[1].removeprefix("event: "), json.loads(lines[2].removeprefix("data: ")))
        for block in response.text.strip().split("\n\n")
        if (lines := block.splitlines())[0].startswith("id: ")
    ]


class ResearchAPITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, {"OPENROUTER_API_KEY": "", "OPENROUTER_MODEL": ""}))
        self.enterContext(patch.object(main, "jobs", {}))
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test")
        )

    async def start(self, topic):
        response = await self.client.post("/api/research", json={"topic": topic})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        return data["mode"], f"/api/research/{data['job_id']}/stream"

    def mock_provider(self, handler):
        os.environ["OPENROUTER_API_KEY"] = "test-key"
        client_type = httpx.AsyncClient
        self.enterContext(patch.object(
            main.httpx, "AsyncClient",
            side_effect=lambda **kwargs: client_type(transport=httpx.MockTransport(handler), **kwargs),
        ))

    async def test_health_docs_and_input(self):
        self.assertEqual((await self.client.get("/health")).json(), {"status": "ok"})
        self.assertEqual((await self.client.head("/health")).status_code, 200)
        self.assertEqual((await self.client.get("/")).headers["location"], "/docs")
        self.assertEqual((await self.client.head("/")).status_code, 307)
        self.assertEqual((await self.client.get("/docs")).status_code, 200)
        for topic, status in (("   ", 400), ("x" * 301, 422)):
            response = await self.client.post("/api/research", json={"topic": topic})
            self.assertEqual(response.status_code, status)
        self.assertFalse(main.jobs)

    async def test_demo_replay_for_two_readers_and_reconnect(self):
        mode, stream = await self.start("  Rainwater  harvesting ")
        self.assertEqual(mode, "demo")
        first, second = await asyncio.gather(self.client.get(stream), self.client.get(stream))
        self.assertEqual(first.text, second.text)
        items = events(first)
        self.assertEqual([data["status"] for name, data in items if name == "agent_update"], ["running", "done"] * 3)
        self.assertEqual(items[-1][0], "completed")
        self.assertIn("# Rainwater harvesting", items[-1][1]["report"])
        self.assertIn("Demo mode", items[-1][1]["report"])
        self.assertEqual(events(await self.client.get(stream, headers={"Last-Event-ID": "3"})), items[3:])
        self.assertEqual((await self.client.get(stream, headers={"Last-Event-ID": "7"})).status_code, 204)
        self.assertEqual((await self.client.get(stream, headers={"Last-Event-ID": "8"})).status_code, 400)

    async def test_live_pipeline_uses_outputs_from_each_stage(self):
        prompts = []
        def provider(request):
            body = json.loads(request.content)
            self.assertEqual(request.headers["Authorization"], "Bearer test-key")
            prompts.append(body["messages"][-1]["content"])
            answer = ["Research notes", "Analysis findings", "# Finished brief"][len(prompts) - 1]
            return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})

        self.mock_provider(provider)
        mode, stream = await self.start("Micromobility")
        self.assertEqual(mode, "live")
        result = events(await self.client.get(stream))
        self.assertEqual(result[-1], ("completed", {"report": "# Finished brief"}))
        self.assertIn("Research notes", prompts[1])
        self.assertIn("Analysis findings", prompts[2])

    async def test_provider_error_closes_stream_and_marks_stage(self):
        self.mock_provider(lambda request: httpx.Response(429, text="upstream internals"))
        _, stream = await self.start("Water")
        result = events(await self.client.get(stream))
        self.assertEqual(result[-2], ("agent_update", {"id": "researcher", "status": "failed"}))
        self.assertEqual(result[-1][0], "error_event")
        self.assertIn("rate limit", result[-1][1]["message"])
        self.assertNotIn("upstream internals", result[-1][1]["message"])

    async def test_expiry_and_capacity(self):
        main.jobs["old"] = main.Job(finished_at=time.monotonic() - main.REPORT_TTL - 1)
        self.assertEqual((await self.client.get("/api/research/old/stream")).status_code, 404)
        self.assertNotIn("old", main.jobs)
        main.jobs.update({str(n): main.Job() for n in range(main.MAX_ACTIVE)})
        response = await self.client.post("/api/research", json={"topic": "Another topic"})
        self.assertEqual(response.status_code, 429)

    async def test_cors_settings_normalization_and_regex(self):
        env = {
            "ALLOWED_ORIGINS": " https://example.com/ , http://localhost:5173 ",
            "ALLOWED_ORIGIN_REGEX": r"^https://ai-research-assistant.*\.onrender\.com$",
        }
        with patch.dict(os.environ, env):
            settings = main.build_cors_settings()
        self.assertEqual(settings["allow_origins"], ["https://example.com", "http://localhost:5173"])
        self.assertEqual(settings["allow_origin_regex"], r"^https://ai-research-assistant.*\.onrender\.com$")

        test_app = main.FastAPI()
        test_app.add_middleware(main.CORSMiddleware, **settings)
        test_app.add_api_route("/health", main.health, methods=["GET", "HEAD"])
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=test_app), base_url="http://test"
        ) as client:
            allowed = await client.get("/health", headers={"Origin": "https://ai-research-assistant-12ab.onrender.com"})
            self.assertEqual(allowed.headers.get("access-control-allow-origin"), "https://ai-research-assistant-12ab.onrender.com")
            blocked = await client.get("/health", headers={"Origin": "https://untrusted.example.com"})
            self.assertIsNone(blocked.headers.get("access-control-allow-origin"))
