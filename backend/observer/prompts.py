"""Prompts the user types in the app, handed to the coding agent when it asks for them.

MCP clients call servers, never the reverse, so a prompt waits here until the agent's next
CodeWatch call or until its codewatch_wait_for_prompt call picks it up. Looking for a prompt and
taking it are separate steps: a wait that the client abandons can never swallow a prompt.
"""

import asyncio
from collections import deque
from time import monotonic
from uuid import uuid4

from backend.observer.session import utc_now

MAX_QUEUED = 20
MAX_KEPT = 100
# An agent that just stopped waiting is usually about to wait again; do not flicker in between.
LISTENING_GRACE = 20


class PromptQueue:
    def __init__(self, changed, clock=monotonic):
        self.changed = changed
        self.clock = clock
        self.prompts: deque[dict] = deque()
        self.waiting = 0
        self.last_wait: float | None = None
        self.idle_since: float | None = None
        self.agent_name: str | None = None
        self.wake = asyncio.Event()

    def state(self) -> dict:
        recent = self.last_wait is not None and self.clock() - self.last_wait < LISTENING_GRACE
        return {"items": [dict(prompt) for prompt in self.prompts], "listening": bool(self.waiting) or recent, "agentName": self.agent_name}

    def queued(self) -> list[dict]:
        return [prompt for prompt in self.prompts if prompt["status"] == "queued"]

    def add(self, text: str) -> dict:
        if len(self.queued()) >= MAX_QUEUED:
            raise ValueError(f"{MAX_QUEUED} prompts are already waiting. Cancel one or let your agent catch up.")
        prompt = {"id": f"prompt_{uuid4().hex[:12]}", "text": text, "status": "queued", "createdAt": utc_now(),
                  "deliveredAt": None, "finishedAt": None, "agentName": None, "reply": None}
        self.prompts.append(prompt)
        while len(self.prompts) > MAX_KEPT:
            oldest = next(item for item in self.prompts if item["status"] != "queued")
            self.prompts.remove(oldest)
        self.signal()
        return prompt

    def find(self, prompt_id: str) -> dict:
        for prompt in self.prompts:
            if prompt["id"] == prompt_id:
                return prompt
        raise ValueError("This prompt is not part of the current session.")

    def cancel(self, prompt_id: str) -> dict:
        prompt = self.find(prompt_id)
        if prompt["status"] != "queued":
            raise ValueError("Your agent already has this prompt. Send another one to change direction.")
        prompt.update(status="cancelled", finishedAt=utc_now())
        self.changed()
        return prompt

    def claim(self, agent_name: str) -> list[dict]:
        """Give every waiting prompt to one agent, oldest first."""
        claimed = self.queued()
        for prompt in claimed:
            prompt.update(status="delivered", deliveredAt=utc_now(), agentName=agent_name)
        if claimed:
            self.agent_name = agent_name
            self.idle_since = self.last_wait = None
            self.changed()
        return [{"id": prompt["id"], "text": prompt["text"]} for prompt in claimed]

    def reply(self, prompt_id: str, message: str) -> dict:
        prompt = self.find(prompt_id)
        if prompt["status"] not in {"delivered", "done"}:
            raise ValueError("Only a prompt you received can be answered.")
        prompt.update(status="done", finishedAt=utc_now(), reply=message)
        self.changed()
        return prompt

    def finish(self, message: str):
        """The agent reported its task complete, which answers everything it had been given."""
        for prompt in self.prompts:
            if prompt["status"] == "delivered":
                prompt.update(status="done", finishedAt=utc_now(), reply=message)
        self.changed()

    def active(self):
        """Any report means the agent is working, so its listening time starts afresh afterwards."""
        self.idle_since = self.last_wait = None

    def keep_listening(self, minutes: int) -> bool:
        started = self.idle_since if self.idle_since is not None else self.clock()
        return minutes > 0 and self.clock() - started < minutes * 60

    def signal(self):
        self.wake.set()
        self.wake = asyncio.Event()
        self.changed()

    async def wait(self, agent_name: str, seconds: float, minutes) -> bool:
        """Return as soon as a prompt is waiting. `minutes` is read again after each wake-up."""
        if self.idle_since is None:
            self.idle_since = self.clock()
        was_listening = self.state()["listening"]
        self.agent_name = agent_name
        self.waiting += 1
        if not was_listening:
            self.changed()
        try:
            deadline = self.clock() + seconds
            while not self.queued() and self.keep_listening(minutes()):
                remaining = deadline - self.clock()
                if remaining <= 0:
                    break
                try:
                    await asyncio.wait_for(self.wake.wait(), remaining)
                except asyncio.TimeoutError:
                    break
            return bool(self.queued())
        finally:
            self.waiting -= 1
            self.last_wait = self.clock() if self.keep_listening(minutes()) else None
            if not self.state()["listening"]:
                self.changed()
