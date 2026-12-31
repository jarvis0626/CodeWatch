"""Prompts typed in the app reach the agent over real MCP, once, and only while they should."""

import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import socket
import sys
from time import monotonic

import httpx
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CancelledNotification, CancelledNotificationParams, ClientNotification
import pytest
import uvicorn

from backend.main import create_app
from backend.observer.prompts import MAX_QUEUED, PromptQueue
from backend.phone import phone_snapshot

BRIDGE = Path(__file__).resolve().parents[1] / "mcp_server.py"


@asynccontextmanager
async def app_and_agent(project, wait_seconds=20):
    """The real app on a real port, with a real MCP subprocess attached to the project."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{listener.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(create_app(server_url=url), log_level="error"))
    running = asyncio.create_task(server.serve(sockets=[listener]))
    while not server.started:
        await asyncio.sleep(0.02)
    params = StdioServerParameters(
        command=sys.executable, args=[str(BRIDGE), "--server-url", url, "--wait-seconds", str(wait_seconds)])
    try:
        async with httpx.AsyncClient(base_url=url, timeout=20) as app, stdio_client(params) as streams:
            async with ClientSession(*streams) as agent:
                await agent.initialize()

                async def call(name, **arguments):
                    result = await agent.call_tool(name, arguments)
                    assert not result.isError, result.content
                    return result.structuredContent

                run = (await call("codewatch_watch_project", path=str(project)))["session"]["runId"]
                call.session = agent
                yield app, call, run
    finally:
        server.should_exit = True
        await running


async def send(app, run, text):
    response = await app.post("/api/prompts", json={"runId": run, "text": text})
    assert response.status_code == 200, response.text
    return response.json()["id"]


async def items(app):
    return (await app.get("/api/prompts")).json()["prompts"]["items"]


async def listening(app, expected):
    for _ in range(100):
        if (await app.get("/api/prompts")).json()["prompts"]["listening"] is expected:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"listening never became {expected}")


def test_waiting_agent_gets_the_prompt_at_once_and_its_summary_comes_back(tmp_path):
    async def story():
        async with app_and_agent(tmp_path) as (app, call, run):
            waiting = asyncio.create_task(call("codewatch_wait_for_prompt", run_id=run, agent_name="Codex"))
            await listening(app, True)
            sent = monotonic()
            ident = await send(app, run, "Add a dark theme")
            received = await waiting
            assert monotonic() - sent < 2
            assert received["userPrompts"] == [{"id": ident, "text": "Add a dark theme"}]
            assert (await items(app))[0]["status"] == "delivered"
            await call("codewatch_progress", run_id=run, stage="IMPLEMENTING", message="Adding a dark theme")
            done = await call("codewatch_complete", run_id=run, message="Dark theme added")
            assert "waitForPrompts" in done
            assert [(p["status"], p["reply"]) for p in await items(app)] == [("done", "Dark theme added")]
    asyncio.run(story())


def test_busy_agent_gets_the_prompt_with_its_next_report_exactly_once(tmp_path):
    async def story():
        async with app_and_agent(tmp_path) as (app, call, run):
            await send(app, run, "First")
            ident = await send(app, run, "Why SQLite?")
            step = await call("codewatch_progress", run_id=run, stage="TESTING", message="Running tests")
            assert [p["text"] for p in step["userPrompts"]] == ["First", "Why SQLite?"]
            again = await call("codewatch_progress", run_id=run, stage="TESTING", message="Still running")
            assert "userPrompts" not in again
            await call("codewatch_reply", run_id=run, prompt_id=ident, message="Nothing to install")
            assert [(p["status"], p["reply"]) for p in await items(app)] == [
                ("delivered", None), ("done", "Nothing to install")]
    asyncio.run(story())


def test_prompt_sent_while_finishing_is_delivered_with_the_completion(tmp_path):
    async def story():
        async with app_and_agent(tmp_path) as (app, call, run):
            await send(app, run, "One more thing")
            done = await call("codewatch_complete", run_id=run, message="Done")
            assert done["userPrompts"][0]["text"] == "One more thing"
            assert (await items(app))[0]["status"] == "delivered"  # not answered by the older summary
    asyncio.run(story())


def test_abandoned_wait_does_not_lose_the_prompt(tmp_path):
    async def story():
        async with app_and_agent(tmp_path) as (app, call, run):
            abandoned = asyncio.create_task(call("codewatch_wait_for_prompt", run_id=run))
            await listening(app, True)
            # What a client sends when its own time limit ends the call.
            await call.session.send_notification(ClientNotification(CancelledNotification(
                method="notifications/cancelled",
                params=CancelledNotificationParams(requestId=call.session._request_id - 1))))
            await asyncio.gather(abandoned, return_exceptions=True)
            await asyncio.sleep(0.5)
            await send(app, run, "Still here?")
            await asyncio.sleep(0.5)
            status = (await items(app))[0]["status"]
            if status == "queued":
                assert (await call("codewatch_wait_for_prompt", run_id=run))["userPrompts"][0]["text"] == "Still here?"
            return status
    assert asyncio.run(story()) == "queued"


def test_turning_listening_off_releases_the_agent(tmp_path):
    async def story():
        async with app_and_agent(tmp_path) as (app, call, run):
            waiting = asyncio.create_task(call("codewatch_wait_for_prompt", run_id=run))
            await listening(app, True)
            await app.post("/api/prompts/listening", json={"minutes": 0})
            assert await asyncio.wait_for(waiting, 3) == {"userPrompts": [], "keepListening": False}
            await listening(app, False)
            assert "waitForPrompts" not in await call("codewatch_complete", run_id=run, message="Done")
    asyncio.run(story())


def test_a_quiet_wait_ends_before_the_client_timeout_and_asks_to_be_repeated(tmp_path):
    async def story():
        async with app_and_agent(tmp_path, wait_seconds=1) as (_, call, run):
            started = monotonic()
            assert await call("codewatch_wait_for_prompt", run_id=run) == {"userPrompts": [], "keepListening": True}
            assert 0.9 < monotonic() - started < 3
    asyncio.run(story())


def test_idle_agent_stops_after_the_chosen_time_and_work_restarts_it():
    now = [0.0]
    queue = PromptQueue(lambda: None, clock=lambda: now[0])

    async def story():
        assert not await queue.wait("a", 0, lambda: 10)
        now[0] = 599
        assert queue.keep_listening(10)
        now[0] = 601
        assert not queue.keep_listening(10)
        queue.active()
        assert queue.keep_listening(10)
    asyncio.run(story())


def test_cancel_only_before_delivery_and_queue_is_bounded():
    queue = PromptQueue(lambda: None)
    first = queue.add("x")
    queue.cancel(first["id"])
    assert queue.claim("a") == []
    second = queue.add("y")
    queue.claim("a")
    with pytest.raises(ValueError, match="already has"):
        queue.cancel(second["id"])
    for _ in range(MAX_QUEUED):
        queue.add("z")
    with pytest.raises(ValueError, match="already waiting"):
        queue.add("z")


def test_prompts_need_the_app_a_current_project_and_stay_off_the_phone(tmp_path):
    with TestClient(create_app()) as app:
        run = app.post("/api/watch", json={"path": str(tmp_path)}).json()["runId"]
        body = {"runId": run, "text": "private prompt text"}
        assert app.post("/api/prompts", json=body, headers={"Origin": "https://evil.example"}).status_code == 403
        assert app.post("/api/prompts", json={**body, "runId": "old"}).status_code == 409
        assert app.post("/api/prompts", json={**body, "text": "   "}).status_code == 422
        assert app.post("/api/prompts", json=body).status_code == 200
        assert "private prompt text" not in json.dumps(phone_snapshot(app.app.state.watch_manager.current))
        with app.websocket_connect("/ws/live") as live:
            assert live.receive_json()["prompts"]["items"][0]["text"] == "private prompt text"


def test_desktop_mode_requires_the_app_credential_and_remembers_listening(tmp_path):
    options = {"server_url": "http://127.0.0.1:9", "desktop_token": "t" * 40,
               "discovery_path": str(tmp_path / "desktop.json")}
    headers = {"Host": "127.0.0.1:9", "Authorization": "Bearer " + "t" * 40}
    with TestClient(create_app(**options), base_url="http://127.0.0.1:9") as app:
        assert app.get("/api/prompts").status_code == 403
        app.post("/api/prompts/listening", json={"minutes": 120}, headers=headers)
    with TestClient(create_app(**options), base_url="http://127.0.0.1:9") as app:
        assert app.get("/api/prompts", headers=headers).json()["listenMinutes"] == 120
