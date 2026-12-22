"""The transport layer: the route allow-list and error translation."""

from __future__ import annotations

import httpx
import pytest

from sofabaton_mcp.api import ServerAPI, SofabatonError, _problem_text

from .conftest import HUB

pytestmark = pytest.mark.anyio


@pytest.fixture
async def api(fake):
    a = ServerAPI("http://sbx.test:8480", transport=fake.transport)
    yield a
    await a.aclose()


@pytest.mark.parametrize(
    "method,path",
    [
        ("POST", f"/hubs/{HUB}/snapshot/refresh"),
        ("POST", f"/hubs/{HUB}/devices"),
        ("POST", f"/hubs/{HUB}/activities/101/rename"),
        ("POST", f"/hubs/{HUB}/send/../erase"),
    ],
)
async def test_non_control_posts_never_leave_the_process(api, fake, method, path):
    # Writes need a token we don't hold anyway; this is the second wall.
    with pytest.raises(RuntimeError, match="not a control route"):
        await api._request(method, path)
    assert fake.requests == []


async def test_control_posts_are_allowed(api, fake):
    await api.send(HUB, 101, 182)
    await api.start_activity(HUB, 101)
    await api.stop_activity(HUB, 101)
    await api.find_remote(HUB)
    assert [p for p, _ in fake.posts] == [
        f"/hubs/{HUB}/send",
        f"/hubs/{HUB}/activities/101/start",
        f"/hubs/{HUB}/activities/101/stop",
        f"/hubs/{HUB}/find-remote",
    ]


async def test_unreachable_server_says_where_it_looked(api, fake):
    fake.unreachable = True
    with pytest.raises(SofabatonError, match=r"Can't reach sofabaton-x-server at http://sbx.test:8480"):
        await api.hubs()


async def test_observe_mode_tells_you_to_close_the_app(api, fake):
    fake.mode = "observe"
    with pytest.raises(SofabatonError, match="close the app on every phone and tablet"):
        await api.send(HUB, 101, 182)


async def test_no_hub_session_says_so(api, fake):
    fake.hub_connected = False
    fake.mode = "disconnected"
    with pytest.raises(SofabatonError, match="no session with the hub"):
        await api.activities(HUB)


async def test_a_hub_that_has_not_named_its_model_is_not_reported_as_offline(api, fake):
    """sofabaton-x-server 0.4.0 answers a connected hub with no model yet like an offline one (503, mode
    'disconnected'); only the detail differs. The model must be told to retry, not to go check the hub's power."""
    fake.not_identified = True
    for call in (lambda: api.activities(HUB), lambda: api.devices(HUB), lambda: api.send(HUB, 101, 182)):
        with pytest.raises(SofabatonError) as err:
            await call()
        msg = str(err.value)
        assert "hasn't named its model" in msg and "try again in a few seconds" in msg
        assert "no session with the hub" not in msg and "cannot run" not in msg  # not the library's internal wording


async def test_the_offline_message_is_true_for_a_hub_that_only_just_connected(api, fake):
    """If upstream rewords the not-identified detail we fall back to this sentence, so it must hold for both."""
    fake.hub_connected = False
    fake.mode = "disconnected"
    with pytest.raises(SofabatonError) as err:
        await api.activities(HUB)
    assert "check that the hub is powered and online" in str(err.value) and "try again in a moment" in str(err.value)


async def test_a_reworded_not_identified_detail_gets_the_offline_sentence(api, fake, monkeypatch):
    def reworded(self, what):
        return self.problem(503, "hub_not_connected", "the hub is warming up", "disconnected")

    monkeypatch.setattr(type(fake), "_not_identified", reworded)
    fake.not_identified = True
    with pytest.raises(SofabatonError, match="the hub is warming up.*no session with the hub.*try again in a moment"):
        await api.devices(HUB)


async def test_a_503_without_a_body_is_still_an_error(api):
    resp = httpx.Response(503, content=b"not json")
    assert "(503)" in _problem_text(resp)


async def test_other_problems_carry_the_servers_detail(api, fake):
    with pytest.raises(SofabatonError, match=r"\(404\): hub_not_found"):
        await api.status("nope")
