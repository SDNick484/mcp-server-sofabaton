"""sofabaton_send_feedback: off unless SOFABATON_FEEDBACK=on, and what one call writes and returns.

The shared module's own behavior (caps, scrubbing rules, rate limit, the link's shape) is tested in
test_feedback.py. This file covers the wiring: the switch, the hub model, the link, the failure paths.
Nothing here touches the MQTT path.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from mcp import Client

from sofabaton_mcp import __version__, server
from sofabaton_mcp.api import ServerAPI
from sofabaton_mcp.remote import tier_of

pytestmark = pytest.mark.anyio

TOOL = "sofabaton_send_feedback"
ROOT = Path(__file__).resolve().parent.parent
REPO = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["urls"]["Homepage"]


@pytest.fixture
def feedback_file(env, fake, monkeypatch, tmp_path) -> Path:
    path = tmp_path / "feedback.jsonl"
    monkeypatch.setenv("SOFABATON_FEEDBACK", "on")
    monkeypatch.setenv("SOFABATON_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(server, "ServerAPI", lambda url: ServerAPI(url, transport=fake.transport))
    return path


@pytest.fixture
async def client(feedback_file):
    async with Client(server.mcp) as c:
        yield c


async def send(c: Client, **args) -> dict:
    result = await c.call_tool(TOOL, args)
    assert not result.is_error, result.content[0].text
    return result.structured_content


def lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def link_text(link: str) -> tuple[str, str]:
    query = parse_qs(urlsplit(link).query)
    return query["title"][0], query["body"][0]


# --- the switch ------------------------------------------------------------------------------
async def test_tool_is_registered_only_while_the_server_runs_with_the_switch(feedback_file):
    assert server.mcp._tool_manager.get_tool(TOOL) is None
    async with Client(server.mcp) as c:
        assert TOOL in {t.name for t in (await c.list_tools()).tools}
    assert server.mcp._tool_manager.get_tool(TOOL) is None


@pytest.mark.parametrize("value", [None, "", "   ", "off", "maybe"])
async def test_unset_off_or_bad_switch_leaves_the_tool_out(env, fake, monkeypatch, tmp_path, value):
    monkeypatch.setenv("SOFABATON_STATE_DIR", str(tmp_path))
    if value is not None:
        monkeypatch.setenv("SOFABATON_FEEDBACK", value)
    monkeypatch.setattr(server, "ServerAPI", lambda url: ServerAPI(url, transport=fake.transport))
    async with Client(server.mcp) as c:
        assert TOOL not in {t.name for t in (await c.list_tools()).tools}


async def test_unusable_state_directory_leaves_the_tool_out(env, fake, monkeypatch, tmp_path):
    (tmp_path / "feedback.jsonl").mkdir()  # the file's place is taken by a directory
    monkeypatch.setenv("SOFABATON_FEEDBACK", "on")
    monkeypatch.setenv("SOFABATON_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(server, "ServerAPI", lambda url: ServerAPI(url, transport=fake.transport))
    async with Client(server.mcp) as c:
        assert TOOL not in {t.name for t in (await c.list_tools()).tools}


async def test_a_missing_state_directory_is_created_on_the_first_report(env, fake, monkeypatch, tmp_path):
    state = tmp_path / "state"
    monkeypatch.setenv("SOFABATON_FEEDBACK", "on")
    monkeypatch.setenv("SOFABATON_STATE_DIR", str(state))
    monkeypatch.setattr(server, "ServerAPI", lambda url: ServerAPI(url, transport=fake.transport))
    async with Client(server.mcp) as c:
        assert not state.exists()  # starting the server creates nothing
        await send(c, kind="bug", summary="first report")
    assert len(lines(state / "feedback.jsonl")) == 1


async def test_the_tool_is_everyday_tier_and_never_reads_back(client):
    tool = server.mcp._tool_manager.get_tool(TOOL)
    assert tool is not None
    spec = tier_of(tool.fn)
    assert spec is not None and spec.tier == "everyday"
    assert not [t for t in (await client.list_tools()).tools if "feedback" in t.name and t.name != TOOL]


async def test_arguments_are_constrained(client):
    t = next(t for t in (await client.list_tools()).tools if t.name == TOOL)
    props = t.input_schema["properties"]
    assert props["kind"]["enum"] == ["bug", "improvement", "feature"]
    assert props["source"]["enum"] == ["agent", "user"]
    assert props["summary"]["maxLength"] == 200 and props["detail"]["maxLength"] == 2000
    assert t.input_schema["required"] == ["kind", "summary"]
    for bad in (
        {"kind": "rant", "summary": "x"},
        {"kind": "bug", "summary": ""},
        {"kind": "bug", "summary": "x", "tool": "a b"},
    ):
        assert (await client.call_tool(TOOL, bad)).is_error, bad


# --- one call ----------------------------------------------------------------------------------
async def test_a_call_writes_one_scrubbed_line_and_returns_a_link(client, feedback_file):
    out = await send(
        client,
        kind="improvement",
        summary="list_commands has no filter",
        tool="sofabaton_list_commands",
        detail='Hub at 192.0.2.7, remote MAC 02:AB:34:CD:56:EF, {"password": "hunter2hunter2"}, via mqtt://u:pw123@192.0.2.9:1883',
    )
    assert (out["saved"], out["status"], out["occurrences"]) == (True, "new", 1)
    (rec,) = lines(feedback_file)
    assert rec["kind"] == "improvement" and rec["tool"] == "sofabaton_list_commands" and rec["source"] == "agent"
    assert rec["server"] == "mcp-server-sofabaton"
    stored = json.dumps(rec)
    for secret in ("192.0.2.7", "192.0.2.9", "02:AB:34:CD:56:EF", "02AB34CD56EF", "hunter2", "pw123"):
        assert secret not in stored and secret not in out["link"], secret
    title, body = link_text(out["link"])
    assert out["link"].startswith(f"{REPO}/issues/new?")
    assert title.startswith("[improvement] sofabaton_list_commands: list_commands has no filter")
    assert "list_commands has no filter" in body
    # Told to offer the link, not open it, and to read it first.
    assert "do not open it" in out["hint"] and "read the whole text first" in out["hint"]


async def test_the_hub_model_and_version_ride_in_the_version_field(client, feedback_file):
    # The model is whatever the client has learned so far (here from get_status, which the server's
    # instructions say to call first); the feedback call itself never asks the hub.
    await client.call_tool("sofabaton_get_status", {})
    await send(client, kind="bug", summary="power_off said unchanged")
    (rec,) = lines(feedback_file)
    assert rec["version"] == f"{__version__} (hub X2)"


async def test_the_version_alone_when_the_model_is_not_known_yet(client, feedback_file):
    assert server.client().model is None  # nothing has reached the hub yet
    await send(client, kind="bug", summary="no model known")
    assert lines(feedback_file)[0]["version"] == __version__


async def test_a_repeat_counts_against_the_first(client, feedback_file):
    first = await send(client, kind="bug", summary="Start activity timed out", tool="sofabaton_start_activity")
    again = await send(client, kind="bug", summary="start activity TIMED OUT!", tool="sofabaton_start_activity")
    assert (first["status"], again["status"], again["occurrences"]) == ("new", "duplicate", 2)
    assert len(lines(feedback_file)) == 1 and lines(feedback_file)[0]["occurrences"] == 2
    assert "2 times" in link_text(again["link"])[1]


async def test_the_source_user_is_kept(client, feedback_file):
    await send(client, kind="feature", summary="Let me rename activities", source="user")
    assert lines(feedback_file)[0]["source"] == "user"


async def test_a_write_failure_is_reported_and_never_raises(client, feedback_file):
    feedback_file.mkdir()  # the path becomes a directory after startup: reading it fails
    out = await send(client, kind="bug", summary="cannot be saved")
    assert out["saved"] is False and out["status"] == "error"
    assert out["link"] is None and out["hint"] is None and out["occurrences"] is None


async def test_no_link_without_a_project_url(client, feedback_file, monkeypatch):
    monkeypatch.setattr(server, "_repo_url", lambda: None)
    out = await send(client, kind="bug", summary="saved but no link")
    assert out["saved"] is True and out["link"] is None and "No issue link" in out["message"]
    assert len(lines(feedback_file)) == 1


def test_the_repo_url_comes_from_the_package_metadata():
    assert server._repo_url() == REPO
