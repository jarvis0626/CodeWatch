"""Local project and producer API. Watching never executes the target repository."""

import asyncio
import json
from pathlib import Path
import sys

import anyio
from fastapi import APIRouter, HTTPException, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from backend.integrations.config import ReportingMode, reporting_instructions
from backend.observer import reports
from backend.observer.history import HistoryError
from backend.observer.manager import WatchManager
from backend.observer.requests import (
    AgentRequest,
    CommandRequest,
    CompleteRequest,
    HistoryPreference,
    ListenPreference,
    ProgressRequest,
    PromptReplyRequest,
    PromptRequest,
    PromptWaitRequest,
    RelationshipRequest,
    StopRequest,
    TestRequest,
    WatchRequest,
)


class ReportingPreference(BaseModel):
    mode: ReportingMode


def make_router(
    manager: WatchManager, origins: list[str], server_url: str, *, discovery_path: str | None = None
) -> APIRouter:
    router = APIRouter()
    preference_path = Path(discovery_path).parent / "reporting-mode.json" if discovery_path else None
    mode: ReportingMode = "light"
    listen_path = Path(discovery_path).parent / "listening.json" if discovery_path else None
    listen_minutes = 10
    if listen_path and listen_path.exists():
        try:
            listen_minutes = ListenPreference.model_validate_json(listen_path.read_text(encoding="utf-8")).minutes
        except (OSError, ValueError):
            pass
    if preference_path and preference_path.exists():
        try:
            saved = json.loads(preference_path.read_text(encoding="utf-8"))
            mode = ReportingPreference.model_validate(saved).mode
        except (OSError, ValueError):
            pass

    def save_preference(path: Path | None, body: BaseModel, failure: str):
        if not path:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(body.model_dump_json(), encoding="utf-8")
            temporary.replace(path)
        except OSError as exc:
            raise HTTPException(500, failure) from exc

    def guidance():
        return {"mode": mode, "instructions": reporting_instructions(mode)}

    @router.get("/api/reporting")
    async def reporting():
        return {"mode": mode}

    @router.post("/api/reporting")
    async def set_reporting(body: ReportingPreference):
        nonlocal mode
        save_preference(preference_path, body, "Could not save reporting mode; please retry")
        mode = body.mode
        return {"mode": mode}

    @router.get("/api/session")
    async def session():
        return {"session": manager.current.info() if manager.current else None, "reporting": guidance()}

    @router.get("/api/notifications")
    async def notifications():
        """Small local feed for native alerts, independent of a hidden renderer."""
        current = manager.current
        if not current:
            return {"session": None, "sequence": 0, "events": []}
        events = {event["eventId"]: event for event in
                  [*current.activity_history, *current.stage_history, *current.retained.values()]
                  if event["source"] == "agent" and event["type"] in {"agent_stage", "build_complete"}}
        return {
            "session": {"runId": current.run_id, "projectName": current.root.name,
                        "watching": current.watching},
            "sequence": current.factory.sequence,
            "events": sorted(events.values(), key=lambda event: event["sequence"]),
        }

    @router.post("/api/watch")
    async def watch(body: WatchRequest):
        try:
            info = await manager.start(body.path, body.agentName)
            waiting = len(manager.current.prompts.queued()) if manager.current else 0
            return {**info, "reporting": guidance(), "promptsWaiting": waiting}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post("/api/watch/stop")
    async def stop(body: StopRequest):
        try:
            return await manager.stop(body.runId)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    async def from_history(action, *args):
        if not manager.history:
            raise HTTPException(404, "This server does not save sessions.")
        try:
            return await asyncio.to_thread(action, *args)
        except HistoryError as exc:
            raise HTTPException(500, str(exc)) from exc

    def watched_run() -> str | None:
        return manager.current.run_id if manager.current and manager.current.watching else None

    @router.get("/api/history")
    async def saved_sessions():
        """Earlier sessions, newest first. The one being watched is on the dashboard already."""
        if not manager.history:
            return {"available": False, "saving": False, "sessions": []}
        found = await from_history(manager.history.list)
        return {"available": True, "saving": found["saving"],
                "sessions": [item for item in found["sessions"] if item["runId"] != watched_run()]}

    @router.get("/api/history/{run_id}")
    async def saved_session(run_id: str):
        data = await from_history(manager.history.get if manager.history else None, run_id)
        if data is None:
            raise HTTPException(404, "This session is no longer saved.")
        return Response(data, media_type="application/json")

    @router.post("/api/history/saving")
    async def set_saving(body: HistoryPreference):
        await from_history(manager.history.set_saving if manager.history else None, body.saving)
        return {"saving": body.saving}

    @router.post("/api/history/clear")
    async def clear_history():
        await from_history(manager.history.clear if manager.history else None, watched_run())
        return {"cleared": True}

    @router.post("/api/history/{run_id}/delete")
    async def delete_session(run_id: str):
        if run_id == watched_run():
            raise HTTPException(409, "Stop watching this project before deleting its session.")
        if not await from_history(manager.history.delete if manager.history else None, run_id):
            raise HTTPException(404, "This session is no longer saved.")
        return {"deleted": True}

    @router.get("/api/integrations")
    async def integrations():
        from backend.integrations.config import integration_config

        return integration_config(
            server_url, sys.executable, str(Path(__file__).resolve().parents[1] / "mcp_server.py"),
            discovery_path=discovery_path, reporting_mode=mode,
        )

    def attached(run_id):
        try:
            return reports.active_session(manager, run_id)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    def prompt_change(run_id, change):
        prompts = attached(run_id).prompts
        try:
            return change(prompts)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.get("/api/prompts")
    async def prompts():
        """The app's settings and conversation. Prompt text is never part of the phone view."""
        state = manager.current.prompts.state() if manager.current else None
        return {"listenMinutes": listen_minutes, "prompts": state}

    @router.post("/api/prompts")
    async def send_prompt(body: PromptRequest):
        return prompt_change(body.runId, lambda queue: queue.add(body.text))

    @router.post("/api/prompts/listening")
    async def set_listening(body: ListenPreference):
        nonlocal listen_minutes
        save_preference(listen_path, body, "Could not save the listening time; please retry")
        listen_minutes = body.minutes
        if manager.current:
            manager.current.prompts.signal()  # a waiting agent stops at once when this is turned off
        return {"listenMinutes": listen_minutes}

    @router.post("/api/prompts/{prompt_id}/cancel")
    async def cancel_prompt(prompt_id: str, body: StopRequest):
        return prompt_change(body.runId, lambda queue: queue.cancel(prompt_id))

    @router.post("/api/agent/prompts/wait")
    async def wait_for_prompt(body: PromptWaitRequest):
        current = attached(body.runId)
        ready = await current.prompts.wait(body.agentName, body.seconds, lambda: listen_minutes if current.watching else 0)
        attached(body.runId)  # the project may have changed while waiting
        return {"ready": ready, "keepListening": current.prompts.keep_listening(listen_minutes), "reporting": guidance()}

    @router.post("/api/agent/prompts/claim")
    async def claim_prompts(body: AgentRequest):
        return {"prompts": attached(body.runId).prompts.claim(body.agentName)}

    @router.post("/api/agent/prompts/reply")
    async def reply_to_prompt(body: PromptReplyRequest):
        prompt_change(body.runId, lambda queue: queue.reply(body.promptId, body.message))
        return {"accepted": True, "reporting": guidance(), "listenMinutes": listen_minutes,
                "promptsWaiting": len(attached(body.runId).prompts.queued())}

    def report(body, handler):
        current = attached(body.runId)
        sequence = current.factory.sequence
        try:
            handler(current, body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        current.prompts.active()
        if handler is reports.complete:
            current.prompts.finish(body.message)
        manager.publish({"kind": "session", "session": current.info()})
        return {
            "accepted": True,
            "promptsWaiting": len(current.prompts.queued()),
            "listenMinutes": listen_minutes,
            "reporting": guidance(),
            "runId": current.run_id,
            "eventIds": [event["eventId"] for event in current.history if event["sequence"] > sequence],
        }

    @router.post("/api/agent/progress")
    async def progress(body: ProgressRequest):
        return report(body, reports.progress)

    @router.post("/api/agent/relationship")
    async def relationship(body: RelationshipRequest):
        return report(body, reports.relationship)

    @router.post("/api/agent/test")
    async def test_result(body: TestRequest):
        return report(body, reports.test_result)

    @router.post("/api/agent/command")
    async def command_result(body: CommandRequest):
        return report(body, reports.command_result)

    @router.post("/api/agent/complete")
    async def complete(body: CompleteRequest):
        return report(body, reports.complete)

    @router.websocket("/ws/live")
    async def live(websocket: WebSocket):
        origin = websocket.headers.get("origin")
        if origin and origin not in origins:
            await websocket.close(code=1008, reason="Origin not allowed")
            return
        await websocket.accept()
        queue = manager.subscribe()

        async def send_frames():
            try:
                while True:
                    try:
                        frame = await asyncio.wait_for(queue.get(), timeout=10)
                    except asyncio.TimeoutError:
                        frame = {"kind": "heartbeat"}
                    await websocket.send_json(frame)
            except (WebSocketDisconnect, OSError, RuntimeError):
                pass
            finally:
                group.cancel_scope.cancel()

        async def receive_frames():
            try:
                while True:
                    frame = await websocket.receive()
                    if frame["type"] == "websocket.disconnect":
                        return
            finally:
                group.cancel_scope.cancel()

        try:
            async with anyio.create_task_group() as group:
                group.start_soon(send_frames)
                group.start_soon(receive_frames)
        finally:
            manager.subscribers.discard(queue)

    return router
