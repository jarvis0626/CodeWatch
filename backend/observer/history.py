"""Finished and interrupted sessions, kept on this computer so closing the app does not lose them.

One row per session in a private SQLite file. The row holds the same snapshot the live view uses, so a
saved session opens in the ordinary dashboard and there is no second format to maintain.
"""

import json
import logging
import sqlite3
import threading
import zlib
from contextlib import closing
from pathlib import Path

logger = logging.getLogger("codewatch.history")
MAX_SESSIONS = 50
MAX_BYTES = 100_000_000


class HistoryError(RuntimeError):
    pass


def summary(snapshot: dict) -> dict:
    session = snapshot["session"]
    retained = [*snapshot["retainedEvents"], *snapshot["activityEvents"]]
    tests = {event["data"]["name"]: event["type"] for event in sorted(retained, key=lambda event: event["sequence"])
             if event["type"].startswith("test_")}
    reports = [event for event in retained if event["source"] == "agent"
               and event["type"] in {"agent_stage", "agent_message", "build_complete"}]
    last = max(reports, key=lambda event: event["sequence"], default=None)
    return {
        "runId": session["runId"], "projectName": session["projectName"], "projectPath": session["projectPath"],
        "connectedAt": session["connectedAt"], "lastActivityAt": session["lastActivityAt"],
        "filesTouched": session["filesTouched"], "prompts": len(snapshot["prompts"]["items"]),
        "testsPassed": sum(kind == "test_passed" for kind in tests.values()), "testsTotal": len(tests),
        "report": last["data"]["message"][:300] if last else None,
    }


class SessionHistory:
    def __init__(self, path: Path, *, max_sessions: int = MAX_SESSIONS, max_bytes: int = MAX_BYTES):
        self.path = Path(path)
        self.max_sessions = max_sessions
        self.max_bytes = max_bytes
        self.lock = threading.Lock()

    def _open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch(mode=0o600)
        db = sqlite3.connect(self.path, timeout=5)
        try:
            # Deleting must really remove the text, and give the space back.
            db.execute("PRAGMA auto_vacuum=FULL")
            db.execute("PRAGMA secure_delete=ON")
            db.executescript(
                "CREATE TABLE IF NOT EXISTS sessions (run_id TEXT PRIMARY KEY, started TEXT NOT NULL,"
                " revision INTEGER NOT NULL, summary TEXT NOT NULL, data BLOB NOT NULL);"
                "CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);")
        except sqlite3.Error:
            db.close()
            raise
        return db

    def _run(self, action):
        try:
            with self.lock, closing(self._open()) as db, db:
                return action(db)
        except (sqlite3.Error, OSError) as exc:
            logger.warning("Session history is unavailable: %s", exc)
            raise HistoryError(f"Saved sessions could not be read or written. Check {self.path}") from exc

    @staticmethod
    def _saving(db) -> bool:
        return db.execute("SELECT 1 FROM settings WHERE name='saving' AND value='off'").fetchone() is None

    def save(self, snapshot: dict, revision: int):
        """Write one session. An older snapshot that arrives late never replaces a newer one."""
        info = summary(snapshot)
        snapshot = {**snapshot, "session": {**snapshot["session"], "watching": False}}
        data = zlib.compress(json.dumps(snapshot, separators=(",", ":")).encode(), 6)

        def action(db):
            if not self._saving(db):
                return
            db.execute(
                "INSERT INTO sessions VALUES (?,?,?,?,?) ON CONFLICT(run_id) DO UPDATE SET revision=excluded.revision,"
                " summary=excluded.summary, data=excluded.data WHERE excluded.revision>=sessions.revision",
                (info["runId"], info["connectedAt"], revision, json.dumps(info), data))
            kept = 0
            for index, (run_id, size) in enumerate(db.execute(
                    "SELECT run_id, LENGTH(data) FROM sessions ORDER BY started DESC").fetchall()):
                kept += size
                if index and (index >= self.max_sessions or kept > self.max_bytes):
                    db.execute("DELETE FROM sessions WHERE run_id=?", (run_id,))
        self._run(action)

    def list(self) -> dict:
        return self._run(lambda db: {
            "saving": self._saving(db),
            "sessions": [json.loads(row[0]) for row in db.execute("SELECT summary FROM sessions ORDER BY started DESC")],
        })

    def get(self, run_id: str) -> bytes | None:
        row = self._run(lambda db: db.execute("SELECT data FROM sessions WHERE run_id=?", (run_id,)).fetchone())
        try:
            return zlib.decompress(row[0]) if row else None
        except zlib.error as exc:
            raise HistoryError("This saved session is damaged and cannot be opened. You can delete it.") from exc

    def delete(self, run_id: str) -> bool:
        return self._run(lambda db: db.execute("DELETE FROM sessions WHERE run_id=?", (run_id,)).rowcount > 0)

    def clear(self, keep: str | None = None):
        self._run(lambda db: db.execute("DELETE FROM sessions WHERE run_id IS NOT ?", (keep,)))

    def set_saving(self, saving: bool):
        self._run(lambda db: db.execute("INSERT OR REPLACE INTO settings VALUES ('saving',?)", ("on" if saving else "off",)))
