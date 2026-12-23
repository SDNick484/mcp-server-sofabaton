"""MCP tool definitions.

Same shape as the Harmony sibling, on purpose: activity-first, with buttons
and commands going through the running activity unless a device is named.

Models: the X1, X1S and X2 all work through sofabaton-x-server; the X2 can
also be reached over MQTT, alone or alongside the server (client.py picks the
path per call). So the model can plan around what a given hub can do,
sofabaton_get_status reports ``model``, ``capabilities`` and ``limitations``, and a tool
that can't run on this hub says why and what would enable it rather than
failing vaguely. The server instructions say the MQTT features are X2-only.

Docstrings are the model's documentation; signatures become JSON Schema.

Status: each path has run on a real X2 (MQTT, the direct find-remote, and sofabaton-x-server 0.4.0); what is
still simulator-only is listed in assumptions.py.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib import metadata
from typing import Annotated, Any, Literal, NotRequired

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field
from typing_extensions import TypedDict

from . import __version__
from .api import MATTER_DEVICE_CLASS, PressPage, ServerAPI, SofabatonError
from .client import Outcome, Path, SofabatonClient, Status
from .config import ButtonName, Settings, load_settings
from .feedback import DESCRIPTION as FEEDBACK_DESCRIPTION
from .feedback import MAX_DETAIL, MAX_SUMMARY, MAX_TOOL, FeedbackStore, issue_url
from .limits import MAX_DELAY_MS, MAX_REPEAT, MIN_DELAY_MS
from .logsafe import redact
from .remote import request_state_security, tier
from .tools import ACT, ACT_IDEMPOTENT, READ_ONLY, trim_tools

log = logging.getLogger(__name__)

_client: SofabatonClient | None = None


def client() -> SofabatonClient:
    assert _client is not None, "server lifespan has not started"
    return _client


async def health_check() -> dict[str, Any]:
    """`serve --http`'s /healthz (remote.py answers 200 with this, or 503 if it raises)."""
    if _client is None:
        raise SofabatonError("Server not started")
    return await _client.health_check()


@asynccontextmanager
async def lifespan(_server: MCPServer) -> AsyncIterator[None]:
    """Open the HTTP pool and the MQTT connection (whichever are configured) once; close them at shutdown.

    sofabaton-x-server holds the hub session itself, so there's no hub connection
    to keep here; the MQTT broker connection is ours to keep.
    """
    global _client
    settings = load_settings()
    api = ServerAPI(settings.url) if settings.url else None
    _client = SofabatonClient(settings, api)
    await _client.start()
    registered = _register_feedback(settings)
    try:
        yield
    finally:
        if registered:
            with contextlib.suppress(ToolError):
                mcp.remove_tool(FEEDBACK_TOOL)
        await _client.stop()
        _client = None


mcp = MCPServer(
    "sofabaton",
    version=__version__,  # serverInfo.version in initialize, so a bug report says which build answered
    instructions=(
        "Controls a Sofabaton universal remote hub (X1, X1S or X2). Call sofabaton_get_status first: it gives "
        "the hub's model, the running activity, and `capabilities` and `limitations` for this hub, so you know "
        "what will work. Prefer activities: sofabaton_start_activity powers the right devices; "
        "sofabaton_power_off turns the running activity off. A request to turn off a TV or any other device "
        "in the running activity means sofabaton_power_off, without asking first: never send one device its "
        "own power command, because the hub then counts a device it thinks is on as off or the reverse. "
        "sofabaton_press_button sends a remote button "
        "(VOL_UP, PAUSE, ...) through the running activity; sofabaton_send_command sends a named macro, "
        "favorite or device command. MQTT features (live activity state, control while the Sofabaton app is "
        "open) exist only on the X2; on an X1/X1S, close the Sofabaton app if commands are refused."
    ),
    lifespan=lifespan,
    request_state_security=request_state_security(),  # lets a costly tool ask for confirmation (none here)
)

# Explicit annotations everywhere from .tools (a tool without them is assumed
# destructive, non-idempotent and open-world).
_READ = READ_ONLY
_ACT = ACT
_ACT_IDEMPOTENT = ACT_IDEMPOTENT


class ActivityInfo(TypedDict):
    name: str
    running: bool


class DeviceInfo(TypedDict):
    name: str
    brand: str | None  # null over MQTT, which only gives names
    device_class: str | None
    note: NotRequired[str]  # only on the hub's own Matter device: what it is and that no activity uses it


class CommandInfo(TypedDict):
    label: str
    kind: Literal["macro", "favorite", "device"]
    via: str  # "activity" (a macro) or the device a favorite goes to


class CommandList(TypedDict):
    source: str  # "activity Watch Shield" or "device Onkyo Receiver"
    commands: list[CommandInfo]


class ActionResult(TypedDict):
    outcome: Literal["done", "unchanged", "dry_run"]
    detail: str
    via: Path  # "server" (sofabaton-x-server), "mqtt" (the X2's broker link) or "direct" (the hub's own TCP)
    sent: list[str]  # requests or publishes sent (or that would be, in dry-run); the MAC shows as <MAC>


def _result(o: Outcome, done: str, unchanged: str) -> ActionResult:
    if o.dry_run:
        return {"outcome": "dry_run", "detail": f"DRY RUN, nothing sent: would {done}", "via": o.via, "sent": o.sent}
    if o.changed:
        detail = done[0].upper() + done[1:] + (f". {o.note}" if o.note else "")
        return {"outcome": "done", "detail": detail, "via": o.via, "sent": o.sent}
    return {"outcome": "unchanged", "detail": unchanged, "via": o.via, "sent": []}


Target = Annotated[
    str | None,
    Field(description="An activity or device name. Omit to use the running activity."),
]
Repeat = Annotated[int, Field(ge=1, le=MAX_REPEAT, description=f"How many times to press it (1-{MAX_REPEAT}).")]
DelayMs = Annotated[
    int | None, Field(ge=MIN_DELAY_MS, le=MAX_DELAY_MS, description="Pause between repeats (default 300 ms).")
]


@mcp.tool(title="Get hub status", annotations=_READ)
@tier("read")
async def sofabaton_get_status() -> Status:
    """Start here. The hub's model, running activity, and what it can do right now.

    capabilities lists what works on this hub now: catalog (the sofabaton_list_* tools), activities, buttons, commands,
    presses, find_remote, hub_info, and on an X2 over MQTT live_activity_state and control_while_app_open.
    limitations says what doesn't work and how to enable it. via is how commands would be sent: "server"
    (sofabaton-x-server, any model) or "mqtt" (X2 only). transition is non-null while an X2's power macro
    may still be running. model is null until the hub has been reached: over MQTT alone, a connected broker with
    no hub answering gives model null, no MQTT capabilities, and a limitation saying what to check. The firmware
    fields are null when unknown; without sofabaton-x-server only the version is known, after a find_remote.
    """
    return await client().status()


@mcp.tool(title="List activities", annotations=_READ)
@tier("read")
async def sofabaton_list_activities() -> list[ActivityInfo]:
    """List the activities set up on the hub, marking the running one."""
    return [{"name": n, "running": on} for n, on in await client().activities()]


_MATTER_NOTE = "The hub's own Matter device (this X2 is linked to a Matter controller). No activity uses it."


def _device_info(name: str, brand: str | None, device_class: str | None) -> DeviceInfo:
    """One list_devices row. The Matter device is listed like any other and only marked (S-REST-MATTER)."""
    info: DeviceInfo = {"name": name, "brand": brand, "device_class": device_class}
    if (device_class or "").lower() == MATTER_DEVICE_CLASS:
        info["note"] = _MATTER_NOTE
    return info


@mcp.tool(title="List devices", annotations=_READ)
@tier("read")
async def sofabaton_list_devices() -> list[DeviceInfo]:
    """List the devices the hub controls.

    A device with device_class "matter" is the hub's own Matter device (an X2 linked to a Matter controller), not
    something an activity controls: no activity uses it, and it carries a note saying so.
    """
    return [_device_info(n, b, c) for n, b, c in await client().devices()]


@mcp.tool(title="List commands", annotations=_READ)
@tier("read")
async def sofabaton_list_commands(target: Target = None) -> CommandList:
    """List the named commands sofabaton_send_command accepts for an activity or device (default: the running activity).

    For an activity these are its macros and favorites; for a device, its own command list. The remote's hard
    buttons are separate: use sofabaton_press_button for those.
    """
    source, options = await client().commands(target)
    return {"source": source, "commands": [{"label": o.label, "kind": o.kind, "via": o.via} for o in options]}


@mcp.tool(title="Start an activity", annotations=_ACT_IDEMPOTENT)
@tier("everyday")
async def sofabaton_start_activity(
    activity: Annotated[str, Field(description="Activity name from sofabaton_list_activities, e.g. 'Watch Shield'.")],
) -> ActionResult:
    """Start an activity and wait until the hub confirms it (its power-on macro can take a while).

    Starting the activity that is already running does nothing (outcome 'unchanged').
    """
    outcome, name = await client().start_activity(activity)
    return _result(outcome, f"start {name}", f"{name} was already running")


@mcp.tool(title="Turn the running activity off", annotations=_ACT_IDEMPOTENT)
@tier("power-off")
async def sofabaton_power_off() -> ActionResult:
    """Power off the running activity and wait until the hub confirms."""
    outcome, name = await client().power_off()
    return _result(outcome, f"power off {name}", "Nothing was running")


@mcp.tool(title="Press a remote button", annotations=_ACT)
@tier("everyday")
async def sofabaton_press_button(
    button: ButtonName, target: Target = None, repeat: Repeat = 1, delay_ms: DelayMs = None
) -> ActionResult:
    """Press one of the remote's hard buttons, e.g. VOL_UP with repeat=3, or PAUSE.

    Sent to the running activity by default, which routes it to the device it binds that button to. Rapid
    repeated calls are rate-limited.
    """
    outcome, where = await client().press(button, target, repeat, delay_ms)
    return _result(outcome, f"press {button} x{repeat} on {where}", "")


@mcp.tool(title="Send a named command", annotations=_ACT)
@tier("everyday")
async def sofabaton_send_command(
    command: Annotated[
        str, Field(description="A label from sofabaton_list_commands, e.g. 'Netflix' or 'Input HDMI 2'.")
    ],
    target: Target = None,
    repeat: Repeat = 1,
    delay_ms: DelayMs = None,
) -> ActionResult:
    """Send a named command: an activity macro or favorite, or a device command.

    Names come from sofabaton_list_commands.

    Not for turning off a device in the running activity: use sofabaton_power_off, which ends the activity the hub
    is tracking.
    """
    outcome, label, where = await client().send_command(command, target, repeat, delay_ms)
    return _result(outcome, f"send {label} x{repeat} via {where}", "")


@mcp.tool(title="Find the remote", annotations=_ACT)
@tier("everyday")
async def sofabaton_find_remote() -> ActionResult:
    """Make the physical remote beep so it can be found. Through sofabaton-x-server (any model), or on an X2
    without a server, directly over the hub's own protocol (SOFABATON_HUB_IP), which works only while the Sofabaton
    app is closed. The direct path has no confirmation: ask the user whether they hear it.
    """
    return _result(await client().find_remote(), "make the remote beep", "")


@mcp.tool(title="Get recent button presses", annotations=_READ)
@tier("read")
async def sofabaton_get_recent_presses(
    after_seq: Annotated[
        int | None, Field(ge=0, description="Only presses newer than this seq (from a previous call's last_seq).")
    ] = None,
    limit: Annotated[int, Field(ge=1, le=50)] = 10,
) -> PressPage:
    """Recent presses of remote keys bound to a Wifi Device on the hub (newest first, or oldest first with
    after_seq). Lets a button on the remote ask for something. Comes from sofabaton-x-server's log (any model),
    or on an X2 over MQTT. If instance_id changes, the log restarted and older seqs are gone.
    """
    return await client().presses(after_seq, limit)


# --- Feedback (off by default) ---------------------------------------------------------------------
#
# Unlike the tools above, this one is registered when the server starts, and only if
# SOFABATON_FEEDBACK=on (and the state directory is usable): off must leave it out of tools/list, and the
# switch is read at startup, not at import, so turning it off again takes a restart and no release.

FEEDBACK_TOOL = "sofabaton_send_feedback"


class FeedbackResult(TypedDict):
    saved: bool
    status: Literal["new", "duplicate", "rejected", "refused", "error"]
    message: str
    occurrences: int | None  # how many times this report has been made; null when nothing was saved
    link: str | None  # a prefilled "new issue" link for the person to read and open; null when nothing was saved
    hint: str | None  # what to do with the link


def _repo_url() -> str | None:
    """This repository's address from the package's project URLs (pyproject's Homepage), if installed."""
    try:
        urls = metadata.metadata("mcp-server-sofabaton").get_all("Project-URL") or []
    except metadata.PackageNotFoundError:
        return None
    for entry in urls:
        label, _, url = str(entry).partition(",")
        if label.strip().lower() == "homepage":
            return url.strip()
    return None


def _register_feedback(settings: Settings) -> bool:
    """Register sofabaton_send_feedback if the switch is set; True when it was."""
    if settings.feedback_file is None:
        return False
    store = FeedbackStore(settings.feedback_file, scrub=redact)

    async def sofabaton_send_feedback(
        kind: Annotated[Literal["bug", "improvement", "feature"], Field(description="What sort of report this is.")],
        summary: Annotated[
            str, Field(min_length=1, max_length=MAX_SUMMARY, description="One short sentence saying what went wrong.")
        ],
        tool: Annotated[
            str | None,
            Field(max_length=MAX_TOOL, pattern=r"^[A-Za-z0-9_]+$", description="The tool this is about, if one."),
        ] = None,
        detail: Annotated[
            str | None,
            Field(
                max_length=MAX_DETAIL,
                description="What you tried, what happened, and what would have helped. No passwords or addresses.",
            ),
        ] = None,
        source: Annotated[
            Literal["agent", "user"], Field(description="'user' if the person asked you to send this feedback.")
        ] = "agent",
    ) -> FeedbackResult:
        # The hub model rides in `version` ("0.4.0 (hub X2)"): the record has no field for it, and what
        # works differs by model. client().model is what was learned already; this never asks the hub.
        model = client().model
        version = __version__ if model is None else f"{__version__} (hub {model})"
        result = store.record(
            kind, summary, tool=tool, detail=detail, source=source, server="mcp-server-sofabaton", version=version
        )
        out: FeedbackResult = {
            "saved": bool(result["saved"]),
            "status": result["status"],
            "message": result["message"],
            "occurrences": result.get("occurrences"),
            "link": None,
            "hint": None,
        }
        if not out["saved"]:
            return out
        repo = _repo_url()
        try:
            if repo is not None:
                out["link"] = issue_url(repo, result["record"])
        except ValueError:
            log.warning("The package's Homepage URL can't be used for a feedback link")
        if out["link"] is None:
            out["message"] += " No issue link is available."
        else:
            out["hint"] = (
                "Offer this link to the person; do not open it yourself. Tell them to read the whole text first: "
                "it can include activity or device names from their household, and it becomes public only if they "
                "submit it."
            )
        return out

    mcp.add_tool(
        tier("everyday")(sofabaton_send_feedback),
        name=FEEDBACK_TOOL,
        title="Send feedback about this server",
        description=FEEDBACK_DESCRIPTION,
        annotations=_ACT,
    )
    trim_tools(mcp)  # trim_tools is idempotent: this one gets the same treatment as the rest
    return True


# Every always-on tool is registered by now: shorten what tools/list sends (see tools.py).
trim_tools(mcp)
