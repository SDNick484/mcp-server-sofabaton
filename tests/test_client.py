"""SofabatonClient over sofabaton-x-server (any model): names, confirmation, capabilities."""

from __future__ import annotations

import pytest

from sofabaton_mcp.api import ServerAPI, SofabatonError
from sofabaton_mcp.client import SofabatonClient
from sofabaton_mcp.config import Settings
from sofabaton_mcp.sim.fake_server import FakeServer
from sofabaton_mcp.sim.hub_state import Executed, load_state

from .conftest import HUB, MUSIC, ONKYO, SHIELD, WATCH_SHIELD

pytestmark = pytest.mark.anyio


@pytest.fixture
async def make(fake):
    made: list[SofabatonClient] = []

    def build(hub: str | None = None, server: FakeServer | None = None, **settings) -> SofabatonClient:
        api = ServerAPI("http://sbx.test:8480", transport=(server or fake).transport)
        c = SofabatonClient(Settings(url="http://sbx.test:8480", hub=hub, **settings), api)
        made.append(c)
        return c

    yield build
    for c in made:
        await c.stop()


def sent(fake) -> list[tuple[str, str, int, int | None]]:
    return [(e.via, e.what, e.entity_id, e.command_id) for e in fake.state.executed]


# --- which hub -----------------------------------------------------------------
async def test_single_hub_needs_no_setting(make):
    assert await make().hub_id() == HUB


@pytest.mark.parametrize("wanted", [HUB, "Living Room", "living room x2"])
async def test_hub_by_id_or_name(make, wanted):
    assert await make(wanted).hub_id() == HUB


async def test_several_hubs_need_a_choice(make, fake):
    fake.hubs.append({**fake.hubs[0], "hub_id": "d4e5f6", "hub_name": "Den"})
    with pytest.raises(SofabatonError, match="set SOFABATON_HUB"):
        await make().hub_id()
    with pytest.raises(SofabatonError, match="No hub matches SOFABATON_HUB='Garage'"):
        await make("Garage").hub_id()


# --- status and capabilities, per model ------------------------------------------------
async def test_x2_without_mqtt_says_what_mqtt_would_add(make, fake):
    fake.running = WATCH_SHIELD
    st = await make().status()
    assert (st["model"], st["via"], st["running_activity"]) == ("X2", "server", "Watch Shield")
    assert {"activities", "buttons", "commands", "presses", "find_remote", "hub_info"} <= set(st["capabilities"])
    assert "live_activity_state" not in st["capabilities"]
    assert any("MQTT isn't set up" in lim for lim in st["limitations"])


@pytest.mark.parametrize("model", ["X1", "X1S"])
async def test_x1_family_is_fully_supported_over_rest_and_says_mqtt_is_x2_only(make, model):
    server = FakeServer(load_state(model=model), hub_id=HUB)
    c = make(server=server)
    st = await c.status()
    assert st["model"] == model and st["via"] == "server"
    assert {"activities", "buttons", "commands", "find_remote"} <= set(st["capabilities"])
    assert any(f"This is an {model}" in lim and "need an X2" in lim for lim in st["limitations"])
    # and it really works:
    outcome, name = await c.start_activity("Listen to Music")
    assert outcome.changed and name == "Listen to Music"


async def test_status_reports_the_firmware(make):
    st = await make().status()
    assert (st["firmware_version"], st["firmware_unsupported"], st["firmware_outdated"]) == (300, False, False)
    assert not any("firmware" in lim for lim in st["limitations"])


async def test_unsupported_firmware_is_a_warning_and_nothing_more(make, fake):
    """The floors mostly protect hub editing, which this server doesn't do: say so, but keep working."""
    supported = (await make().status())["capabilities"]
    fake.firmware_unsupported = True
    c = make()
    st = await c.status()
    assert st["firmware_unsupported"] is True and st["capabilities"] == supported
    assert any("firmware" in lim and "update it in the Sofabaton app" in lim for lim in st["limitations"])
    outcome, _ = await c.start_activity("Watch Shield")
    assert outcome.changed


async def test_a_server_that_leaves_the_firmware_verdicts_out(make, monkeypatch):
    """Both verdicts are optional in the server's schema, so a missing one is unknown, not a crash."""
    real = ServerAPI.info

    async def without(self, hub):
        info = await real(self, hub)
        return {k: v for k, v in info.items() if k not in ("firmware_unsupported", "firmware_outdated")}

    monkeypatch.setattr(ServerAPI, "info", without)
    st = await make().status()
    assert (st["firmware_version"], st["firmware_unsupported"], st["firmware_outdated"]) == (300, None, None)
    assert st["hub_name"] == "Living Room X2"


async def test_status_without_a_hub_session(make, fake):
    fake.hub_connected = False
    fake.mode = "disconnected"
    st = await make().status()
    assert st["via"] is None and st["running_activity"] is None and st["capabilities"] == []
    assert st["firmware_version"] is None and st["firmware_unsupported"] is None
    assert st["server"] is not None and st["server"]["hub_connected"] is False
    assert ("GET", f"/hubs/{HUB}/info") not in fake.requests


async def test_status_while_the_hub_has_not_named_its_model(make, fake):
    """0.4.0: connected, no model yet. Status is a pure state read, so it answers; nothing claims a model."""
    fake.not_identified = True
    st = await make().status()
    assert st["server"] is not None and st["server"]["hub_connected"] is True
    assert st["model"] is None and st["running_activity"] is None


@pytest.mark.parametrize("read", ["activities", "devices", "commands"])
async def test_a_read_in_the_not_identified_window_says_try_again_and_is_not_retried(make, fake, read):
    """Decision: no automatic retry. The server already asks the hub for its banner again, with several attempts, before
    it answers 503, so a second request straight away meets the same window and only doubles the wait."""
    fake.not_identified = True
    c = make()
    with pytest.raises(SofabatonError, match="try again in a few seconds"):
        await (c.commands("Shield") if read == "commands" else getattr(c, read)())
    reads = [path for _, path in fake.requests if path != "/hubs" and not path.endswith("/status")]
    assert len(reads) == 1  # one catalog request, not two


async def test_a_send_in_the_not_identified_window_sends_nothing(make, fake):
    fake.not_identified = True
    c = make()
    with pytest.raises(SofabatonError, match="hasn't named its model"):
        await c.start_activity("Watch Shield")
    assert fake.posts == [] and fake.state.executed == []


async def test_the_next_read_after_the_window_works(make, fake):
    fake.not_identified = True
    c = make()
    with pytest.raises(SofabatonError):
        await c.activities()
    fake.not_identified = False
    assert [n for n, _ in await c.activities()] == ["Watch Shield", "Listen to Music"]


async def test_the_matter_device_is_listed_and_accepted_as_a_target_like_any_other(make):
    """It is only marked (in the tool layer): the client lists it, lists its commands, and does not special-case it."""
    c = make(server=FakeServer(load_state("x2_matter"), hub_id=HUB))
    assert ("Hub Matter Device", None, "matter") in await c.devices()
    assert await c.commands("Hub Matter Device") == ("device Hub Matter Device", [])


async def test_unreachable_server_is_a_limitation_not_a_crash(make, fake):
    fake.unreachable = True
    st = await make().status()
    assert st["server"] is not None and st["server"]["reachable"] is False
    assert any("Can't reach sofabaton-x-server" in lim for lim in st["limitations"])


# --- activities --------------------------------------------------------------------------
async def test_start_waits_for_the_macro(make, fake):
    """S-REST-START: confirmed by GET /activity, not by `accepted`."""
    fake.settle_reads = 3  # the server still reports the old state for three reads
    c = make()
    outcome, _ = await c.start_activity("watch shield")
    assert outcome.changed and outcome.via == "server" and fake.running == WATCH_SHIELD


async def test_start_of_the_running_activity_sends_nothing(make, fake):
    fake.running = WATCH_SHIELD
    outcome, _ = await make().start_activity("Watch Shield")
    assert not outcome.changed and fake.posts == []


async def test_accepted_but_never_running_is_an_error(make, fake):
    # "accepted" means the hub took the frame, not that the activity came up.
    fake.settle_reads = None
    with pytest.raises(SofabatonError, match="didn't report it finished"):
        await make().start_activity("Listen to Music")


async def test_power_off(make, fake):
    c = make()
    outcome, name = await c.power_off()
    assert (outcome.changed, name) == (False, None) and fake.posts == []
    fake.running = MUSIC
    outcome, name = await c.power_off()
    assert outcome.changed and name == "Listen to Music"
    assert fake.posts == [(f"/hubs/{HUB}/activities/{MUSIC}/stop", None)]


async def test_observe_mode_on_an_x2_without_mqtt_suggests_mqtt(make, fake):
    fake.mode = "observe"
    st = await make().status()
    # Reads still work; nothing that sends does.
    assert st["capabilities"] == ["catalog", "presses", "hub_info"]
    assert any("commands are refused until it's closed" in lim for lim in st["limitations"])
    with pytest.raises(
        SofabatonError, match="close the app.*setting up MQTT .SOFABATON_MQTT_URL. would keep it controllable"
    ):
        await make().start_activity("Watch Shield")


# --- targets and commands --------------------------------------------------------------------
async def test_commands_for_an_activity_are_macros_and_favorites(make):
    source, opts = await make().commands("Watch Shield")
    assert source == "activity Watch Shield"
    # The unlabeled macro is skipped; the favorite goes to its own device.
    assert [(o.label, o.kind, o.entity_id, o.key_id, o.via) for o in opts] == [
        ("Movie Mode", "macro", WATCH_SHIELD, 40, "activity"),
        ("Netflix", "favorite", SHIELD, 9, "Shield"),
    ]


async def test_send_command_and_press_over_rest(make, fake):
    fake.running = WATCH_SHIELD
    c = make()
    outcome, label, where = await c.send_command("netflix", None)
    assert (label, where, outcome.via) == ("Netflix", "activity Watch Shield", "server")
    await c.press("VOL_UP", None, repeat=2)
    await c.send_command("Input HDMI 2", "onkyo receiver")
    assert fake.sends() == [(SHIELD, 9), (WATCH_SHIELD, 182), (WATCH_SHIELD, 182), (ONKYO, 7)]


def _fail_send_from(monkeypatch, n: int, message: str) -> None:
    """Make ServerAPI.send raise from its n-th call on (1-based); earlier calls go through."""
    real, calls = ServerAPI.send, 0

    async def flaky(self, hub, entity_id, command_id):
        nonlocal calls
        calls += 1
        if calls >= n:
            raise SofabatonError(message)
        return await real(self, hub, entity_id, command_id)

    monkeypatch.setattr(ServerAPI, "send", flaky)


async def test_a_burst_that_fails_midway_says_how_many_presses_went_out(make, fake, monkeypatch):
    """The hub got 2 of the 4, so the caller must not resend all 4 (the volume would overshoot)."""
    fake.running = WATCH_SHIELD
    _fail_send_from(monkeypatch, 3, "connection reset")
    with pytest.raises(SofabatonError, match=r"Sent 2 of 4 presses before disconnect: connection reset"):
        await make().press("VOL_UP", None, repeat=4)
    assert fake.sends() == [(WATCH_SHIELD, 182), (WATCH_SHIELD, 182)]


async def test_a_burst_that_fails_on_the_first_press_keeps_the_original_error(make, fake, monkeypatch):
    """Nothing was sent, so there's no count to report: the error is passed on untouched."""
    fake.running = WATCH_SHIELD
    _fail_send_from(monkeypatch, 1, "connection reset")
    with pytest.raises(SofabatonError) as err:
        await make().press("VOL_UP", None, repeat=4)
    assert str(err.value) == "connection reset" and err.value.__cause__ is None
    assert fake.sends() == []


async def test_unknown_command_and_button_send_nothing(make, fake):
    c = make()
    with pytest.raises(SofabatonError, match="has no 'Erase'"):
        await c.send_command("Erase", "Onkyo Receiver")
    with pytest.raises(SofabatonError, match="not allowed"):
        await c.press("POWER_OFF", "Onkyo Receiver")
    assert fake.sends() == []


async def test_find_remote_over_rest(make, fake):
    outcome = await make().find_remote()
    assert outcome.changed and fake.state.executed == [Executed("rest", "find_remote", 0)]
