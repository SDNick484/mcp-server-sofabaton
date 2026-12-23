# CLAUDE.md

## What this is

`mcp-server-sofabaton`: an MCP server for Sofabaton X1/X1S/X2 hubs. Every model works through
**sofabaton-x-server** (REST), which owns the hub session via the `sofabaton-x` library. An
**X2** can also be reached over **MQTT** (its own broker link), alone or alongside the server.
With no server, `find_remote` (which has no MQTT topic) goes **directly** over the hub's own TCP
protocol when `SOFABATON_HUB_IP` is set (`direct.py`).
Sibling of `mcp-server-onkyo`, `mcp-server-shieldtv` and `mcp-server-harmony`.

**This is a learning project.** The owner wants to understand how MCP servers are built, so
explain the reasoning behind non-obvious changes instead of only making them.

## Layout

- `src/sofabaton_mcp/config.py`: settings (`SOFABATON_URL`, `SOFABATON_HUB`, `SOFABATON_MQTT_*`,
  `SOFABATON_HUB_IP`, `SOFABATON_DIRECT_PORT`, `SOFABATON_DRY_RUN`, `SOFABATON_FEEDBACK`, `SOFABATON_STATE_DIR`), validated into `Settings.problems`; the button allow-list
  (`ButtonName`, `BUTTON_CODES`)
- `src/sofabaton_mcp/api.py`: REST transport; TypedDicts from the server's OpenAPI; `_request`
  allow-lists routes
- `src/sofabaton_mcp/protocol.py`: X2 MQTT topics and payloads (pure data, each tagged with its
  assumption id)
- `src/sofabaton_mcp/mqtt.py`: `MqttHub`, one broker connection: reconnect, request/reply,
  pushed state, presses ring, settle window, and `hub_seen` (has the hub itself said anything)
- `src/sofabaton_mcp/direct.py`: `DirectHub`, one short session on the hub's own TCP protocol
  (CALL_ME, connect-back, banner, the paired-remote list, `FIND_REMOTE_X2` to those remotes), for find_remote without a server. The banner also
  gives the model and the firmware number; the client keeps both, and status never dials the hub for them
- `src/sofabaton_mcp/client.py`: `SofabatonClient`: path choice per call (server in control mode,
  else MQTT), names -> ids per path, confirmation, capabilities/limitations, rate limits
- `src/sofabaton_mcp/server.py`: MCP tools (`MCPServer` from `mcp` 2.x). `sofabaton_send_feedback` is the one tool
  not registered at import: the lifespan adds it (and removes it at shutdown) only when `SOFABATON_FEEDBACK=on`
  and the state directory (`config.state_dir()`) is usable, so it is absent from `tools/list` otherwise. Tests of it set the env var before entering `Client`
- `src/sofabaton_mcp/assumptions.py`: every unverified protocol claim (id, source, confidence,
  status)
- `src/sofabaton_mcp/limits.py`: this server's rate-limit numbers and per-call caps (the mechanism,
  `TokenBucket` and `refusal`, is shared `ratelimit.py`)
- **Shared with the siblings; the source of truth is mcp-server-shared.** `src/sofabaton_mcp/remote.py`,
  `logsafe.py`, `feedback.py` (the report store and issue link behind `sofabaton_send_feedback`), `tasks.py` (`stop_task`, which `mqtt.py` and `client.py` use), `ratelimit.py`,
  `scripts/sync_shared.py`, and `tests/test_remote.py`, `test_authorization.py`, `test_logsafe.py`, `test_tasks.py`,
  `test_ratelimit.py`, `test_feedback.py` (rendered with this package's name);
  mcp-server-shared's `shared.toml` is the full list. Don't edit them here: change them in
  mcp-server-shared, then run `python scripts/sync_shared.py --update` here and commit the files
  together with `shared.lock`. `python scripts/sync_shared.py --check` (CI's `shared-drift` job) fails
  on any difference from the locked commit; a weekly scheduled run also fails once mcp-server-shared
  `main` has moved past it.
- `src/sofabaton_mcp/doctor.py`, `cli.py`: `serve`, `check`, `call`, `doctor`, `simulate`
- `src/sofabaton_mcp/sim/`: `FakeServer` (Starlette), `Broker` (MQTT 3.1.1), `FakeX2`, shared
  `FakeHubState`, fixtures. Used by tests *and* `simulate`. `FakeDirectHub` (answers CALL_ME by
  connecting back) is tests-only
- `deploy/alpine/`: OpenRC service, install script and the container
  smoke test CI runs; same layout as mcp-server-webos's and -harmony's. Every setting is in the
  env file, so `run.sh <subcommand>` runs doctor/check/call with the service's environment
- `deploy/app.toml`, `deploy/release/`: continuous deployment through ha-deploy's release mode (its
  `docs/contract.md` is the format). `build.sh` builds one release unprivileged into `$HADEPLOY_OUT`
  (a `--copies` venv and `run.sh`); `rehearse.sh` (the CI `release` job) runs a real adopt, deploy, and
  rollback. The init script uses `/opt/mcp-server-sofabaton/current` when it exists (there is no command
  on `PATH`). A release is built in one place and run from another, so nothing may start the server
  through `venv/bin/mcp-server-sofabaton`: use `python -m sofabaton_mcp`.
- `tests/`: `conftest.py` (fakes, `broker`/`state`/`x2` fixtures; `MQTT_TEST_BROKER` swaps in a
  real broker), `test_openapi_contract` (vs the 0.2.4 and 0.4.0 OpenAPI documents), `test_client`,
  `test_mqtt`, `test_tools` (in-process MCP `Client`), `test_safety`, `test_tooling`,
  `test_recorded` (replays `doctor --dump` captures), `test_assumptions`, `test_stdio`,
  `test_remote`, `test_tasks`, `test_api`, `test_config`, `test_feedback_tool` (the feedback tool's wiring), `test_direct` (real sockets on 127.0.0.1;
  `hub_tcp` fixture, `direct_to()`). Async tests use anyio's plugin.

## Rules for changes

- **Never hold a sofabaton-x-server token.** Reads and control are free on the server; edits,
  deletes, erase and restore need a token. `api._CONTROL_POSTS` is the second wall;
  `test_openapi_contract` pins it to exactly the four free control routes.
- **MQTT: only the topics in `protocol.py`.** Adding one means a PROTOCOL.md row, an
  assumption, a fake-X2 handler and a test.
- **Direct: only find-remote.** `direct.py` sends `CALL_ME`, `REQ_BANNER`, `X2_REMOTE_LIST` (payload `00`:
  a read of the stored paired list, never `01`, which polls the remotes) and `FIND_REMOTE_X2`, nothing else
  (`ALLOWED_OPCODES`; `test_direct` fails if that grows): the same protocol edits and erases the hub. It's used only with no server
  configured (the server holds the hub's one session), only for an X2 banner, one session at a
  time. The hub doesn't acknowledge the find frame, so don't report it as confirmed.
- **Ids never cross transports.** Resolve names on the path you'll use (`S-MQTT-IDS`); the tests
  give MQTT a different id space on purpose.
- **Tell the model what this hub can do.** New features must show up in `_capabilities()`
  (capability when available, limitation with the fix when not), and errors on a path that can't
  do something say why and what would enable it. MQTT features are X2-only; say so.
- **A connected broker is not a hub.** `_mqtt_ok()` (broker up, model not ruled out) decides whether a call
  may try MQTT; `_mqtt_proven()` (a hub was heard, or the server knows the model) decides whether to claim
  capabilities. `SofabatonClient.model` is None until something named or proved it; record a reported model
  only through `_set_model()`. `/healthz` stays 200 on a quiet hub (ha-deploy accepts releases on it) and
  must not send anything.
- **Don't invent protocol details.** Anything not confirmed on hardware is an `Assumption`, cited
  as `# ASSUMPTION <id>` where code depends on it, in PROTOCOL.md, README's table and
  HARDWARE_VALIDATION.md. `test_assumptions` enforces it. The fake X2 writes payloads out
  independently of `protocol.py`.
- No `POWER_ON`/`POWER_OFF` in `press_button`; activities go through `start_activity` /
  `power_off`, which confirm. Don't trust `accepted: true`.
- Over MQTT, presses wait out the settle window after an activity change (`S-MQTT-SETTLE`).
- Raise `SofabatonError` (a `ToolError`) for anything the model or user can act on.
- Log to **stderr only**, through `logsafe` (IPs and MACs redacted; URL passwords and other secrets
  always).
- Every tool has a `title`, explicit `ToolAnnotations`, and constrained args. `test_tools.py`
  enforces this. Nothing is destructive.
- Every tool has `@tier(...)` (from `remote.py`) directly under `@mcp.tool(...)`; the shared
  `test_authorization.py` fails one without. Tools are `read`, `power-off` or `everyday`; none is `costly`.
  `press_button` and `send_command` stay `everyday` since a named command can power a device on. The hub
  volume cap is separate from tiers. Tests call tools through the in-process `Client`, never the bare
  function (a tiered tool refuses a direct call).

## sofabaton-x-server facts (checked against 0.2.4, 2026-10, and 0.4.0, 2026-12; 0.4.0 also run with an X2)

- API under `/api/v1`; `/api/v1/openapi.json` is served but not listed in itself. Hub ids come from
  `GET /hubs`.
- `mode`: `control`, `observe` (the app holds the proxy; sends 409), `disconnected` (catalog reads
  and send/start/stop 503, since they look the id up first; find-remote 409). Read from
  `routes_hub_data.py`.
- Errors are RFC 9457 problem bodies with `detail` and `mode`. `HubConfig.name` and
  `HubView.hub_name` may be absent (`NotRequired`).
- `POST /send {entity_id, command_id}`; favorites go to the favorite's *device*.
- 0.4.0 (library 0.2.9): a hub that is connected but has not named its model on this connection answers the
  same reads 503 as an offline hub (type `hub_not_connected`, mode `disconnected`; only `detail` says "has not
  identified its model"). `api._problem_text` tells the model to retry in a moment, and nothing retries for it
  (the server already asks the hub again first). Read from 0.4.0's `problems.py` and the library's `aio.py`.
- 0.3.0 (library 0.2.8): an X2 linked to a Matter controller lists the hub's own Matter device (id 51,
  `device_class` `matter`). `sofabaton_list_devices` marks it with a `note`; no activity uses it. It is not hidden
  and sends to it are not special-cased (`S-REST-MATTER`).
- 0.4.0's token-free Harmony import POSTs (`/harmony/upload`, `/harmony/discover`, `.../harmony/convert`) are
  not control routes: `_CONTROL_POSTS` refuses them, and `test_openapi_contract` says so.

## X2 MQTT (see PROTOCOL.md for sources and confidence)

Hub publishes `<MAC>/up` (presses), `activity/<MAC>/activity_control_up` (every change, early;
255 = all off; drop retained) and list replies (which echo the requested id at the top level).
We publish `activity_control_down`, `keys_control`, `macro_keys_control`,
`favorites_keys_control` (device id in `activity_id`), `device/<MAC>/keys_control`, and the
`*_request` topics, one at a time 200 ms apart. MAC: uppercase bare hex. X1/X1S: no MQTT.

## Status

First real X2 run 2026-10-16 (MQTT only): login, lists and uppercase-MAC topics confirmed; the X2
never answers `device/<MAC>/keys_request`, so `protocol.DEVICE_KEYS_OVER_MQTT` is False and device
targets over MQTT are refused up front (`S-MQTT-DEVICE-KEYS`). The same day, control over MQTT from
Claude (start, power off, buttons, a macro, favorites, the settle window, `<MAC>/up`) was confirmed; a
burst of unanswered requests wedged the X2 until a power cycle (`S-MQTT-SERIAL` note). On 2026-10-27, find-remote
directly over the hub's TCP protocol (no server) worked on the same X2: connect-back in 0.13 s across
subnets, the remote beeped, no reply frame, MQTT unaffected (`S-DIRECT-*`). On 2026-12-22, from a laptop
on the hub's LAN: the sofabaton-x-server path against server 0.4.0 on the same X2 (`doctor`, a capture that
replays, start, buttons, a device command, find-remote, power off, and the observe-mode refusal with the app
open: `S-REST-API`, `S-REST-START`, and the observe half of `S-REST-MODES`), and directly, the paired-remote list
with one remote, the banner's firmware number against the app, and a direct session timing out while the server
held the hub (`S-DIRECT-PAIRED`, `S-DIRECT-FIRMWARE`, `S-DIRECT-LINGER`, `S-DIRECT-EXCLUSIVE`). Still
simulator-only: any 503 from the server, the Matter device, a second remote or a repeater in the paired list, MQTT
alongside the server, and the X1/X1S.
HARDWARE_VALIDATION.md is the checklist. Captures from
`doctor --dump` go in `tests/fixtures/recorded/`.

## Releases

Version lives only in `src/sofabaton_mcp/__init__.py` (`pyproject.toml` reads it). Bump it and add a
CHANGELOG.md section for every release: pip treats a same-version install as already satisfied. Pushing
tag `vX.Y.Z` runs `.github/workflows/release.yml` (PyPI trusted publishing, then a GitHub release).
CONTRIBUTING.md has the steps and the one-time PyPI setup.

## Commands

```sh
pip install -e ".[dev]" && pytest && ruff check . && ruff format --check . && mypy
mcp-server-sofabaton simulate            # fake hub; prints the export lines for another terminal
mcp-server-sofabaton doctor | check | call <tool> k=v | serve [--http]
python scripts/sync_shared.py --check [--latest]   # shared files vs mcp-server-shared
python scripts/sync_shared.py --update             # take mcp-server-shared main
```
