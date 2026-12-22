"""Contract tests against sofabaton-x-server's own OpenAPI documents (0.2.4 and 0.4.0), each run in turn.

Two ways a document gets here, and the fixture's name does not say which:
  - 0.2.4: recorded from a running server (`curl .../api/v1/openapi.json`);
  - 0.4.0: taken from the upstream repository at tag sofabaton-x-server-v0.4.0
    (sofabaton-x-server/openapi.json, which upstream commits and regenerates), not from a running server.
Nothing between 0.2.4 and 0.4.0 removed or changed a path or a field we read; 0.4.0 adds routes (see
FREE_CONTROL below for the ones that need no token).

The fake server is hand-written, so tests passing against it prove only that
our client and our fake agree. These tests tie both to the real server's
published contract:

  1. every route ServerAPI calls exists there, with that method;
  2. every POST we're allowed to make is one of the free control routes (no
     token), never an edit, and the allow-list has nothing extra;
  3. every field our TypedDicts read is in the server's schema, and if the
     server can send null for it, our type says so;
  4. every payload the fake serves validates against the server's response
     schema (so the fake can't drift into shapes the real server never sends),
     and so do its problem bodies.

jsonschema comes with the `mcp` SDK; no new dependency. OpenAPI 3.1 schemas
are JSON Schema 2020-12, so they validate as they are.

To add a version after a server upgrade, either record it from a running server:
  curl -s http://<server>:8480/api/v1/openapi.json > tests/fixtures/sofabaton-x-server-<ver>.openapi.json
or take the committed document at that tag:
  gh api 'repos/m3tac0de/home-assistant-sofabaton-x1s/contents/sofabaton-x-server/openapi.json?ref=<tag>' \\
    -H 'Accept: application/vnd.github.raw' > tests/fixtures/sofabaton-x-server-<ver>.openapi.json
  (<tag> is sofabaton-x-server-v<ver>)
then list it in VERSIONS below (and in doctor.TESTED_SERVERS if it is a new minor version).
"""

from __future__ import annotations

import json
import re
import types
import typing
from pathlib import Path
from typing import Any, NotRequired, get_args, get_type_hints

import httpx
import jsonschema
import pytest

from sofabaton_mcp import api as api_mod
from sofabaton_mcp.api import ServerAPI, SofabatonError
from sofabaton_mcp.sim.fake_server import FakeServer

from .conftest import HUB, SHIELD, WATCH_SHIELD

pytestmark = pytest.mark.anyio

# The server versions whose documents we hold; every contract test below runs once per version.
VERSIONS = ("0.2.4", "0.4.0")
FIXTURES = Path(__file__).parent / "fixtures"
SPECS: dict[str, dict[str, Any]] = {
    v: json.loads((FIXTURES / f"sofabaton-x-server-{v}.openapi.json").read_text()) for v in VERSIONS
}
PREFIX = "/api/v1"


@pytest.fixture(params=VERSIONS)
def spec(request: pytest.FixtureRequest) -> dict[str, Any]:
    return SPECS[request.param]


# Our TypedDict -> the server's component schema.
TYPEDDICTS = {
    "RunningActivity": "RunningActivity",
    "HubStatus": "HubStatus",
    "HubStatusView": "HubStatusView",
    "HubConfig": "HubConfig",
    "HubView": "HubView",
    "HubInfo": "HubInfo",
    "Activity": "Activity",
    "Device": "Device",
    "Command": "Command",
    "Macro": "Macro",
    "Favorite": "Favorite",
    "Accepted": "Accepted",
    "Press": "PressView",
    "PressPage": "PressPage",
}

# The control routes the server lets anyone call (its description: "Reads and control calls are free").
FREE_CONTROL = {
    "/api/v1/hubs/{hub_id}/activities/{activity_id}/start",
    "/api/v1/hubs/{hub_id}/activities/{activity_id}/stop",
    "/api/v1/hubs/{hub_id}/send",
    "/api/v1/hubs/{hub_id}/find-remote",
}


def template_for(spec: dict[str, Any], method: str, path: str) -> str:
    """The spec path template that a concrete request path matches, or fail."""
    full = PREFIX + path
    if (method, full) == ("GET", PREFIX + "/openapi.json"):
        return full  # the document itself (FastAPI serves it but doesn't list it); this file came from it
    for tpl, ops in spec["paths"].items():
        if method.lower() in ops and re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", tpl), full):
            return tpl
    raise AssertionError(f"{method} {full} is not in sofabaton-x-server {spec['info']['version']}'s API")


def validator(spec: dict[str, Any], schema: dict[str, Any]) -> jsonschema.Draft202012Validator:
    # Refs are "#/components/schemas/X": embed the components so they resolve.
    return jsonschema.Draft202012Validator({**schema, "components": spec["components"]})


def response_schema(spec: dict[str, Any], method: str, tpl: str, status: str = "200") -> dict[str, Any]:
    return spec["paths"][tpl][method.lower()]["responses"][status]["content"]["application/json"]["schema"]


async def exercise_everything(api: ServerAPI) -> None:
    """Call every ServerAPI method once."""
    await api.version()
    await api.auth_claimed()
    await api.hubs()
    await api.status(HUB)
    await api.info(HUB)
    await api.activities(HUB)
    await api.devices(HUB)
    await api.commands(HUB, SHIELD)
    await api.macros(HUB, WATCH_SHIELD)
    await api.favorites(HUB, WATCH_SHIELD)
    await api.running_activity(HUB)
    await api.presses(HUB, None, 10)
    await api.presses(HUB, 0, 10)
    await api.start_activity(HUB, WATCH_SHIELD)
    await api.stop_activity(HUB, WATCH_SHIELD)
    await api.send(HUB, SHIELD, 9)
    await api.find_remote(HUB)


def test_the_recorded_specs_are_the_versions_we_built_against():
    # Each fixture is the version its name says, and these are the versions this repo claims (S-REST-API,
    # CLAUDE.md, doctor.TESTED_SERVERS name the same two).
    assert {v: (d["info"]["title"], d["info"]["version"]) for v, d in SPECS.items()} == {
        "0.2.4": ("sofabaton-x-server", "0.2.4"),
        "0.4.0": ("sofabaton-x-server", "0.4.0"),
    }


# --- 1 and 2: routes ---------------------------------------------------------------------
async def test_every_route_we_call_exists_with_that_method(fake, spec):
    api = ServerAPI("http://sbx.test:8480", transport=fake.transport)
    await exercise_everything(api)
    await api.aclose()
    called = {(m, template_for(spec, m, p)) for m, p in fake.requests}
    # The ones we exercised, in the spec's own terms. A new ServerAPI method shows up here.
    assert {tpl for m, tpl in called if m == "POST"} == FREE_CONTROL


def _sample(tpl: str) -> str:
    """A concrete path for a template, e.g. .../activities/{activity_id}/start -> .../activities/101/start."""
    path = tpl.removeprefix(PREFIX).replace("{activity_id}", "101").replace("{device_id}", "2")
    return re.sub(r"\{[^}]+\}", HUB, path)


def test_control_allow_list_is_exactly_the_free_control_routes(spec):
    allowed = {
        tpl
        for tpl, ops in spec["paths"].items()
        if "post" in ops and any(p.fullmatch(_sample(tpl)) for p in api_mod._CONTROL_POSTS)
    }
    assert allowed == FREE_CONTROL


# 0.4.0 adds token-free POSTs for the Harmony import (and a token-free DELETE of its session). They edit nothing on
# the hub by themselves, but they are not control routes: this server has no use for them, so the wall refuses them.
HARMONY_IMPORT_POSTS = (
    "/harmony/upload",
    "/harmony/discover",
    "/hubs/a1b2c3/harmony/convert",
)


@pytest.mark.parametrize("path", HARMONY_IMPORT_POSTS)
async def test_the_harmony_import_routes_are_refused_before_any_request(path):
    def boom(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"request made: {request.url}")

    api = ServerAPI("http://sbx.test:8480", transport=httpx.MockTransport(boom))
    with pytest.raises(RuntimeError, match="not a control route"):
        await api._request("POST", path)
    with pytest.raises(RuntimeError, match="not a control route"):
        await api._request("DELETE", "/harmony/sessions/abc")  # type: ignore[arg-type]
    await api.aclose()


def test_the_harmony_import_routes_exist_only_in_the_newer_document_and_need_no_token():
    old, new = SPECS["0.2.4"]["paths"], SPECS["0.4.0"]["paths"]
    templates = ("/api/v1/harmony/upload", "/api/v1/harmony/discover", "/api/v1/hubs/{hub_id}/harmony/convert")
    assert not set(templates) & set(old)
    for tpl in templates:
        # Token-free like the four control routes, so "needs no token" alone does not make a route one of ours.
        assert new[tpl]["post"]["security"] == []


@pytest.mark.parametrize(
    "path",
    [
        "/hubs/a1b2c3/erase",
        "/hubs/a1b2c3/restore",
        "/hubs/a1b2c3/activities",  # create
        "/hubs/a1b2c3/activities/101/rename",
        "/hubs/a1b2c3/learn",
        "/hubs/a1b2c3/play",  # raw IR
        "/hubs/a1b2c3/resync-remote",
        "/hubs/a1b2c3/send/../erase",
    ],
)
async def test_edit_routes_are_refused_before_any_request(path):
    def boom(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"request made: {request.url}")

    api = ServerAPI("http://sbx.test:8480", transport=httpx.MockTransport(boom))
    with pytest.raises(RuntimeError, match="not a control route"):
        await api._request("POST", path)
    await api.aclose()


# --- 3: our types vs the server's schemas -----------------------------------------------------
def _nullable(hint: Any) -> bool:
    origin = typing.get_origin(hint)
    return (origin is typing.Union or origin is types.UnionType) and type(None) in get_args(hint)


def _spec_nullable(prop: dict[str, Any]) -> bool:
    return any(alt.get("type") == "null" for alt in prop.get("anyOf", [])) or prop.get("type") == "null"


@pytest.mark.parametrize(("ours", "theirs"), sorted(TYPEDDICTS.items()))
def test_typeddict_fields_exist_and_nullability_matches(ours, theirs, spec):
    # include_extras keeps NotRequired[...] (the module uses `from __future__ import annotations`, so
    # __optional_keys__ can't see it); unwrap it for the nullability check.
    raw = get_type_hints(getattr(api_mod, ours), include_extras=True)
    optional = {n for n, h in raw.items() if typing.get_origin(h) is NotRequired}
    hints = {n: (get_args(h)[0] if n in optional else h) for n, h in raw.items()}
    schema = spec["components"]["schemas"][theirs]
    props = schema["properties"]
    missing = set(hints) - set(props)
    assert not missing, f"{ours} reads fields {theirs} doesn't have: {missing}"
    for name, hint in hints.items():
        if _spec_nullable(props[name]):
            assert _nullable(hint), f"{ours}.{name}: the server can send null, our type says it can't"
        if name not in schema.get("required", []) and "default" not in props[name]:
            # Not required and no default: the server may leave it out, so our type must be NotRequired
            # (which makes mypy insist on .get()).
            assert name in optional, f"{ours}.{name} may be absent from {theirs}; mark it NotRequired"


# --- 4: the fake's payloads vs the server's response schemas ----------------------------------
class Recorder(httpx.AsyncBaseTransport):
    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self.inner = inner
        self.seen: list[tuple[str, str, int, Any]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        resp = await self.inner.handle_async_request(request)
        body = await resp.aread()
        self.seen.append((request.method, request.url.path, resp.status_code, json.loads(body) if body else None))
        return httpx.Response(resp.status_code, headers=resp.headers, content=body)


async def test_every_fake_payload_validates_against_the_real_schema(fake, spec):
    fake.running = WATCH_SHIELD
    fake.presses = [
        {
            "seq": 1,
            "hub_id": HUB,
            "device_id": 3,
            "command_id": 1,
            "slot": 1,
            "label": "Ask Claude",
            "press_type": "short",
            "resolution": "resolved",
            "transport": "mqtt",
            "source": "192.0.2.40",
            "received_at": "2026-10-07T20:00:00Z",
        }
    ]
    rec = Recorder(fake.transport)
    api = ServerAPI("http://sbx.test:8480", transport=rec)
    await exercise_everything(api)
    await api.aclose()
    checked = 0
    for method, path, status, body in rec.seen:
        tpl = template_for(spec, method, path.removeprefix(PREFIX))
        if tpl == "/api/v1/openapi.json":
            continue
        errors = list(validator(spec, response_schema(spec, method, tpl, str(status))).iter_errors(body))
        assert not errors, f"{method} {tpl}: {errors[0].message} at {list(errors[0].absolute_path)}"
        checked += 1
    assert checked >= 15


@pytest.mark.parametrize(
    ("mode", "call", "status", "body_mode"),
    [
        # Mirrors sofabaton-x-server 0.2.4's routes_hub_data.py: send/start/stop read the catalog to check the id
        # first (503 with no hub session; 404 for an unknown id), then the proxy refuses (409) unless it owns the hub.
        ("observe", "send", "409", "observe"),
        ("disconnected", "send", "503", "disconnected"),
        ("disconnected", "start", "503", "disconnected"),
        ("disconnected", "find_remote", "409", "disconnected"),
        ("control", "send_unknown", "404", "control"),
    ],
)
async def test_fake_problem_bodies_validate(fake, spec, mode, call, status, body_mode):
    fake.mode = mode
    fake.hub_connected = mode != "disconnected"
    rec = Recorder(fake.transport)
    api = ServerAPI("http://sbx.test:8480", transport=rec)
    calls = {
        "send": lambda: api.send(HUB, SHIELD, 9),
        "send_unknown": lambda: api.send(HUB, 999, 9),
        "start": lambda: api.start_activity(HUB, WATCH_SHIELD),
        "find_remote": lambda: api.find_remote(HUB),
    }
    with pytest.raises(SofabatonError):
        await calls[call]()
    await api.aclose()
    method, path, got, body = rec.seen[-1]
    assert str(got) == status
    schema = response_schema(spec, method, template_for(spec, method, path.removeprefix(PREFIX)), status)
    assert not list(validator(spec, schema).iter_errors(body))
    assert body["mode"] == body_mode


@pytest.mark.parametrize("call", ["activities", "devices", "send", "start"])
async def test_the_not_identified_503_validates_and_differs_from_the_offline_one_only_in_its_detail(fake, spec, call):
    """sofabaton-x-server 0.4.0 (problems.py, library 0.2.9): a connected hub that has not named its model answers
    503 with the same type, title and mode as an offline hub; the detail is the only difference (S-REST-MODES).
    (The fake writes its titles as the type, for both cases, so only the fake's own fields are compared here.)"""
    calls = {
        "activities": lambda api: api.activities(HUB),
        "devices": lambda api: api.devices(HUB),
        "send": lambda api: api.send(HUB, SHIELD, 9),
        "start": lambda api: api.start_activity(HUB, WATCH_SHIELD),
    }
    seen = []
    for state in ("offline", "not_identified"):
        fake.hub_connected = state != "offline"
        fake.not_identified = state == "not_identified"
        fake.mode = "disconnected" if state == "offline" else "control"
        rec = Recorder(fake.transport)
        api = ServerAPI("http://sbx.test:8480", transport=rec)
        with pytest.raises(SofabatonError):
            await calls[call](api)
        await api.aclose()
        method, path, got, body = rec.seen[-1]
        schema = response_schema(spec, method, template_for(spec, method, path.removeprefix(PREFIX)), "503")
        assert got == 503 and not list(validator(spec, schema).iter_errors(body))
        seen.append(body)
    offline, unidentified = seen
    without_detail = [{k: v for k, v in body.items() if k != "detail"} for body in seen]
    assert without_detail[0] == without_detail[1]
    assert (unidentified["type"], unidentified["status"], unidentified["mode"]) == (
        "hub_not_connected",
        503,
        "disconnected",
    )
    assert "has not identified its model" in unidentified["detail"] and offline["detail"] != unidentified["detail"]


async def test_fake_server_reports_a_fake_version():
    # So nobody mistakes the simulator for the real thing in doctor output.
    api = ServerAPI("http://sbx.test:8480", transport=FakeServer().transport)
    assert (await api.version()).endswith("-fake")
    await api.aclose()
