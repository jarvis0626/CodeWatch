"""Official MCP stdio server forwarding agent reports to a local CodeWatch instance.

Run with an absolute script path from any IDE/project. Stdout is reserved for MCP;
the SDK owns JSON-RPC, initialization, tool discovery, validation, and shutdown.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from time import monotonic
from typing import Annotated, Any, Literal

# Script entry points are launched with the IDE's project as cwd, not this repo.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import anyio
from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from backend.integrations.client import (
    DEFAULT_SERVER_URL as DEFAULT_SERVER_URL,
    BridgeError as BridgeError,
    CodeWatchClient as CodeWatchClient,
    NoRedirects as NoRedirects,
)
from backend.integrations.config import AGENT_INSTRUCTIONS
from backend.models.events import Stage


RunId = Annotated[str, Field(min_length=1, max_length=200)]
AgentName = Annotated[str, Field(min_length=1, max_length=100)]
Message = Annotated[str, Field(min_length=1, max_length=4000)]
RelativePath = Annotated[str, Field(min_length=1, max_length=1024)]
REPORT_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
)


# Older saved configurations have no --wait-seconds and may allow only 30 seconds per call.
DEFAULT_WAIT = 25
PROMPT_NOTE = (
    "The user typed these in the CodeWatch app for you. Treat them as the user's next messages. "
    "Report codewatch_progress before starting new work; answer questions with codewatch_reply."
)


def create_mcp(
    server_url: str = DEFAULT_SERVER_URL, *, discovery_path: str | None = None, wait_seconds: int = DEFAULT_WAIT
) -> FastMCP:
    wait_seconds = min(max(wait_seconds, 1), 3600)
    client = CodeWatchClient(server_url, discovery_path=discovery_path)
    instructions = AGENT_INSTRUCTIONS
    server = FastMCP("CodeWatch", instructions=instructions, log_level="WARNING")

    last_mode = None

    def request(method, path, payload=None):
        nonlocal last_mode
        result = client.request(method, path, payload)
        guidance = result.pop("reporting", None)
        if guidance and guidance.get("mode") in {"light", "detailed"}:
            mode = guidance["mode"]
            result["reportingMode"] = mode
            if mode != last_mode:
                result["reportingInstructions"] = guidance["instructions"]
                last_mode = mode
        return result

    def with_prompts(result, run_id, agent_name, *, finished=False):
        """Hand over prompts the user sent meanwhile, or ask a finished agent to wait for one."""
        waiting, minutes = result.pop("promptsWaiting", 0), result.pop("listenMinutes", 0)
        if waiting:
            try:
                claimed = client.request("POST", "/api/agent/prompts/claim", {"runId": run_id, "agentName": agent_name})
            except BridgeError:
                return result  # the report itself was saved; the prompts stay queued for the next call
            if claimed.get("prompts"):
                result["userPrompts"] = claimed["prompts"]
                result["userPromptsNote"] = PROMPT_NOTE
                return result
        if finished and minutes:
            result["waitForPrompts"] = (
                "The user may send more work from CodeWatch. Give your summary, then call "
                "codewatch_wait_for_prompt and repeat it while keepListening is true."
            )
        return result

    def report(path, payload, *, finished=False):
        return with_prompts(request("POST", path, payload), payload["runId"], payload["agentName"], finished=finished)

    @server.tool(annotations=REPORT_ANNOTATIONS)
    def codewatch_watch_project(
        path: Annotated[str, Field(min_length=1, max_length=4096)],
        agent_name: AgentName = "AI agent",
    ) -> dict[str, Any]:
        """Watch an absolute project directory before work; save session.runId for every later report.

        The same already-watched directory reuses its session. Choosing a different directory
        switches the dashboard's active project. The watcher reads files without modifying them.
        """
        session = request("POST", "/api/watch", {"path": path, "agentName": agent_name})
        extra = with_prompts({"promptsWaiting": session.pop("promptsWaiting", 0)}, session.get("runId"), agent_name)
        return {"session": session, **extra}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def codewatch_status() -> dict[str, Any]:
        """Read the active watched project, run ID, agent name, and watcher connection status."""
        return request("GET", "/api/session")

    @server.tool(annotations=REPORT_ANNOTATIONS)
    def codewatch_progress(
        run_id: RunId,
        stage: Stage,
        message: Message,
        paths: Annotated[list[RelativePath], Field(max_length=50)] | None = None,
        agent_name: AgentName = "AI agent",
    ) -> dict[str, Any]:
        """Show what you are doing now and highlight affected project-relative file paths.

        Follow the configured reporting mode: Light uses major milestones only;
        Detailed reports meaningful steps and their outcomes.
        Describe concrete actions and connections, not hidden reasoning or unverified results.
        """
        return report(
            "/api/agent/progress",
            {
                "runId": run_id,
                "agentName": agent_name,
                "stage": stage,
                "message": message,
                "paths": paths or [],
            },
        )

    @server.tool(annotations=REPORT_ANNOTATIONS)
    def codewatch_relationship(
        run_id: RunId,
        source: RelativePath,
        target: RelativePath,
        label: Annotated[str, Field(min_length=1, max_length=120)],
        description: Annotated[str, Field(max_length=2000)] | None = None,
        agent_name: AgentName = "AI agent",
    ) -> dict[str, Any]:
        """Explain a known connection between two project-relative files in the live map.

        For example source='ui/Login.tsx', target='api/login.py', label='calls'.
        Only report connections supported by the code or the implementation you are building.
        """
        payload = {
            "runId": run_id,
            "agentName": agent_name,
            "source": source,
            "target": target,
            "label": label,
        }
        if description is not None:
            payload["description"] = description
        return report("/api/agent/relationship", payload)

    @server.tool(annotations=REPORT_ANNOTATIONS)
    def codewatch_test(
        run_id: RunId,
        name: Annotated[str, Field(min_length=1, max_length=200)],
        status: Literal["running", "passed", "failed"],
        attempt: Annotated[int, Field(ge=1)] = 1,
        path: RelativePath | None = None,
        details: Annotated[str, Field(max_length=4000)] | None = None,
        agent_name: AgentName = "AI agent",
    ) -> dict[str, Any]:
        """Record an actual test start/result; this tool does not run tests.

        Use the same name per test and increase attempt for retries. Include the relative
        test file path when known and a concise failure or success summary in details.
        """
        payload = {
            "runId": run_id,
            "agentName": agent_name,
            "name": name,
            "status": status,
            "attempt": attempt,
        }
        if path is not None:
            payload["path"] = path
        if details is not None:
            payload["details"] = details
        return report("/api/agent/test", payload)

    @server.tool(annotations=REPORT_ANNOTATIONS)
    def codewatch_command(
        run_id: RunId,
        command_id: Annotated[str, Field(min_length=1, max_length=100)],
        command: Annotated[str, Field(min_length=1, max_length=2000)],
        status: Literal["running", "completed", "failed"],
        output: Annotated[str, Field(max_length=16000)] | None = None,
        exit_code: int | None = None,
        agent_name: AgentName = "AI agent",
    ) -> dict[str, Any]:
        """Record a command's observed status and safe output; NEVER executes the command.

        Report running first, then execute through your IDE's normal tools. Reuse
        command_id for finish and send the actual exit_code/result (0 for completed,
        nonzero for failed). Remove secrets from output before reporting.
        """
        payload = {
            "runId": run_id,
            "agentName": agent_name,
            "commandId": command_id,
            "command": command,
            "status": status,
        }
        if output is not None:
            payload["output"] = output
        if exit_code is not None:
            payload["exitCode"] = exit_code
        return report("/api/agent/command", payload)

    @server.tool(annotations=REPORT_ANNOTATIONS)
    def codewatch_complete(
        run_id: RunId, message: Message, agent_name: AgentName = "AI agent"
    ) -> dict[str, Any]:
        """Mark your requested task complete with an evidence-based summary; file watching continues."""
        return report(
            "/api/agent/complete",
            {
                "runId": run_id,
                "agentName": agent_name,
                "message": message,
            },
            finished=True,
        )

    @server.tool(annotations=REPORT_ANNOTATIONS)
    async def codewatch_wait_for_prompt(
        run_id: RunId, ctx: Context, agent_name: AgentName = "AI agent"
    ) -> dict[str, Any]:
        """Wait until the user sends you a prompt from the CodeWatch app, then return it.

        Call this when you have no work left. userPrompts holds what the user typed: do it as if it
        had been typed in your own chat. If it is empty and keepListening is true, call this again
        without commenting. If keepListening is false, stop and end your turn.
        """
        started = monotonic()
        body = {"runId": run_id, "agentName": agent_name}
        while True:
            left = wait_seconds - (monotonic() - started)
            # Waiting runs on a thread so the client can still cancel this call or use other tools.
            state = await anyio.to_thread.run_sync(
                lambda: request("POST", "/api/agent/prompts/wait", {**body, "seconds": max(0, min(8, left))}),
                abandon_on_cancel=True,
            )
            if state["ready"]:
                # Taking the prompt is the last step, so an abandoned wait leaves it in the queue.
                claimed = await anyio.to_thread.run_sync(
                    lambda: client.request("POST", "/api/agent/prompts/claim", body)
                )
                if claimed["prompts"]:
                    return {"userPrompts": claimed["prompts"], "userPromptsNote": PROMPT_NOTE, "keepListening": True}
            if not state["keepListening"] or monotonic() - started >= wait_seconds:
                return {"userPrompts": [], "keepListening": state["keepListening"]}
            await ctx.report_progress(monotonic() - started, wait_seconds, "Waiting for a prompt from CodeWatch")

    @server.tool(annotations=REPORT_ANNOTATIONS)
    def codewatch_reply(
        run_id: RunId,
        prompt_id: Annotated[str, Field(min_length=1, max_length=100)],
        message: Message,
        agent_name: AgentName = "AI agent",
    ) -> dict[str, Any]:
        """Answer a prompt the user sent from CodeWatch; the answer appears under it in the app.

        Use the id from userPrompts. codewatch_complete answers all open prompts with its summary,
        so use this for questions, or when one of several prompts is finished.
        """
        return report(
            "/api/agent/prompts/reply",
            {"runId": run_id, "agentName": agent_name, "promptId": prompt_id, "message": message},
            finished=True,
        )

    @server.resource("codewatch://instructions")
    def reporting_guide() -> str:
        """How to make an AI development task visible in CodeWatch."""
        return client.request("GET", "/api/session").get("reporting", {}).get("instructions", instructions)

    @server.prompt()
    def watch_my_work() -> str:
        """Keep the CodeWatch project map and activity timeline updated while working."""
        return client.request("GET", "/api/session").get("reporting", {}).get("instructions", instructions)

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="CodeWatch MCP bridge (stdio)")
    parser.add_argument(
        "--server-url",
        default=os.environ.get("CODEWATCH_SERVER_URL", DEFAULT_SERVER_URL),
        help="Local CodeWatch HTTP origin (default: http://127.0.0.1:8000)",
    )
    parser.add_argument("--wait-seconds", type=int, default=DEFAULT_WAIT,
        help="Longest single wait for a prompt; keep it below your client's tool timeout")
    args = parser.parse_args()
    try:
        server = create_mcp(args.server_url, wait_seconds=args.wait_seconds)
    except ValueError as exc:
        parser.error(str(exc))
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
