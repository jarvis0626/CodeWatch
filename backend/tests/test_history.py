"""Saved sessions survive a restart, stay bounded, and can really be deleted."""

import asyncio
import shutil
import sqlite3
import time

from fastapi.testclient import TestClient
import pytest

from backend.main import create_app
from backend.observer.history import HistoryError, SessionHistory
from backend.observer.manager import WatchManager
from backend.observer.session import ProjectSession
from backend.phone import phone_snapshot


def app(tmp_path):
    return TestClient(create_app(watch_interval=0.02, history_path=str(tmp_path / "data" / "history.db")))


def project(tmp_path, name="shop"):
    root = tmp_path / name
    root.mkdir()
    (root / "app.py").write_text("value = 1\n")
    return root


def work(client, root, prompt="Add a cart"):
    run = client.post("/api/watch", json={"path": str(root)}).json()["runId"]
    agent = {"runId": run, "agentName": "Codex"}
    client.post("/api/prompts", json={"runId": run, "text": prompt})
    client.post("/api/agent/prompts/claim", json=agent)
    client.post("/api/agent/test", json={**agent, "name": "cart", "status": "passed"}).raise_for_status()
    client.post("/api/agent/complete", json={**agent, "message": "Cart added"}).raise_for_status()
    return run


def test_session_survives_a_restart(tmp_path):
    root = project(tmp_path)
    with app(tmp_path) as client:
        run = work(client, root)
        assert client.get("/api/history").json() == {"available": True, "saving": True, "sessions": []}
    with app(tmp_path) as client:
        [saved] = client.get("/api/history").json()["sessions"]
        assert (saved["runId"], saved["projectName"], saved["report"]) == (run, "shop", "Cart added")
        assert (saved["prompts"], saved["testsPassed"], saved["testsTotal"]) == (1, 1, 1)
        frame = client.get(f"/api/history/{run}").json()
        assert frame["kind"] == "snapshot" and frame["session"]["watching"] is False
        assert frame["prompts"]["items"][0]["reply"] == "Cart added"
        assert any(node["path"] == "app.py" for node in frame["graph"]["nodes"] if node.get("path"))
        assert client.get("/api/session").json()["session"] is None, "a saved session is not reconnected by itself"


def test_a_crash_loses_only_the_last_seconds(tmp_path):
    root, path = project(tmp_path), tmp_path / "history.db"
    with TestClient(create_app(watch_interval=0.02, history_path=str(path))) as client:
        client.app.state.watch_manager.save_interval = 0.05
        run = work(client, root)
        deadline = time.monotonic() + 5
        while not (found := SessionHistory(path).list()["sessions"]) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert [item["runId"] for item in found] == [run], "saved while still watching"


def test_looking_at_a_folder_is_not_saved(tmp_path):
    with app(tmp_path) as client:
        client.post("/api/watch", json={"path": str(project(tmp_path))}).raise_for_status()
    assert SessionHistory(tmp_path / "data" / "history.db").list()["sessions"] == []


def test_delete_clear_and_turn_off(tmp_path):
    first, second, third = (project(tmp_path, name) for name in ("one", "two", "three"))
    with app(tmp_path) as client:
        old = work(client, first, prompt="a very private sentence")
        kept = work(client, second)
        live = work(client, third)
        assert [item["runId"] for item in client.get("/api/history").json()["sessions"]] == [kept, old]
        assert client.post(f"/api/history/{live}/delete", json={}).status_code == 409
        assert client.post(f"/api/history/{old}/delete", json={}).json() == {"deleted": True}
        assert client.get(f"/api/history/{old}").status_code == 404
        assert client.post(f"/api/history/{old}/delete", json={}).status_code == 404
        client.post("/api/history/clear", json={}).raise_for_status()
        assert client.get("/api/history").json()["sessions"] == []
        client.post("/api/history/saving", json={"saving": False}).raise_for_status()
        work(client, project(tmp_path, "four"))
    with app(tmp_path) as client:
        found = client.get("/api/history").json()
        assert found["saving"] is False, "the choice survives a restart"
        assert found["sessions"] == []


def test_deleted_rows_leave_nothing_behind(tmp_path):
    history = SessionHistory(tmp_path / "history.db")
    history.save(example(tmp_path), 1)
    size = history.path.stat().st_size
    marker = sqlite3.connect(history.path).execute("SELECT data FROM sessions").fetchone()[0][20:60]
    assert marker in history.path.read_bytes()
    history.clear()
    assert marker not in history.path.read_bytes() and history.path.stat().st_size <= size


def example(tmp_path, run="watch_1", started="2026-01-01T00:00:00+00:00"):
    session = ProjectSession(tmp_path, "Codex", lambda frame: None)
    session.run_id, session.connected_at = run, started
    session.emit("agent_message", event_source="agent", message="hello")
    return session.snapshot()


def test_bounded_and_newest_wins(tmp_path):
    history = SessionHistory(tmp_path / "history.db", max_sessions=3)
    for day in range(1, 6):
        history.save(example(tmp_path, f"watch_{day}", f"2026-01-0{day}T00:00:00+00:00"), 1)
    assert [item["runId"] for item in history.list()["sessions"]] == ["watch_5", "watch_4", "watch_3"]
    newer = example(tmp_path, "watch_5")
    newer["session"]["filesTouched"] = 9
    history.save(newer, 7)
    history.save(example(tmp_path, "watch_5"), 6)
    assert history.list()["sessions"][0]["filesTouched"] == 9, "a late older save is ignored"
    tiny = SessionHistory(tmp_path / "history.db", max_bytes=1)
    tiny.save(example(tmp_path, "watch_9", "2026-02-01T00:00:00+00:00"), 1)
    assert [item["runId"] for item in tiny.list()["sessions"]] == ["watch_9"], "the newest is always kept"


def test_a_damaged_file_never_stops_watching(tmp_path):
    path = tmp_path / "data" / "history.db"
    path.parent.mkdir()
    path.write_bytes(b"this is not a database" * 100)
    with app(tmp_path) as client:
        run = work(client, project(tmp_path))
        assert client.get("/api/history").status_code == 500
        assert client.post("/api/watch/stop", json={"runId": run}).json()["watching"] is False
    with pytest.raises(HistoryError):
        SessionHistory(path).list()


def test_without_a_history_file(tmp_path):
    with TestClient(create_app()) as client:
        assert client.get("/api/history").json()["available"] is False
        assert client.get("/api/history/x").status_code == 404


def test_phone_view_has_no_prompts(tmp_path):
    session = ProjectSession(tmp_path, "Codex", lambda frame: None)
    session.prompts.add("private")
    assert "private" not in str(phone_snapshot(session))


@pytest.mark.parametrize("ending", ["stop", "folder removed"])
def test_a_waiting_agent_is_released_when_watching_ends(tmp_path, ending):
    root = project(tmp_path)

    async def scenario():
        manager = WatchManager(0.02)
        info = await manager.start(str(root), "Codex")
        session = manager.current
        waiting = asyncio.create_task(session.prompts.wait("Codex", 10, lambda: 10 if session.watching else 0))
        await asyncio.sleep(0.05)
        if ending == "stop":
            await manager.stop(info["runId"])
        else:
            shutil.rmtree(root)
        assert await asyncio.wait_for(waiting, 2) is False
        await manager.close()

    asyncio.run(scenario())
