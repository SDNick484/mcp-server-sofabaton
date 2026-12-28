# Changelog

## [Unreleased]

### Fixed

- Shutdown is bounded: teardown as a whole now has a 10 s deadline. Before, a hung broker or hub could make the steps add up to about 18 s, past the service's 15 s stop window, and end in SIGKILL (#27).

### Changed

- The minimum `mcp` is now 2.4 (was 2.3), the release the tests run on, so an upgrade of an existing install moves to it.
- Hardware note, 2026-12-22: after the X2 was updated from firmware 9 to 10, `doctor` read 10 from the banner and still read the paired-remote list. The notes for `S-DIRECT-FIRMWARE` and `S-DIRECT-PAIRED` say so. Nothing else has been rerun on firmware 10.

## [0.6.0] - 2026-12-22

### Added

- `sofabaton_get_status` reports `firmware_version` and `firmware_unsupported` (null when unknown). When sofabaton-x-server says the firmware is unsupported, status adds a limitation and `doctor` a warning to update the hub in the Sofabaton app. Nothing is disabled or refused.
- Without a server, the firmware number comes from the banner of a direct session (`SOFABATON_HUB_IP`): `doctor` prints it, and status reports it as `firmware_version` after a successful `find_remote`. Status never opens a session to read it. Where the number sits in the banner is a new assumption, `S-DIRECT-FIRMWARE`, not yet checked on hardware.

### Changed

- The server instructions and `sofabaton_send_command`'s description now say that turning off a TV or another device in the running activity means `sofabaton_power_off`, not that device's own power command and not a question first. This is the rule mcp-server-harmony took after mcp-server-shared's routing eval showed a model doing either in about two trials of five.
- Hardware run, 2026-12-22, on an X2 (firmware 9, one remote paired): the sofabaton-x-server path ran on a real hub for the first time, against server 0.4.0. `S-REST-API` and `S-REST-START` are now hardware-verified, and so are `S-DIRECT-FIRMWARE`, `S-DIRECT-PAIRED`, `S-DIRECT-LINGER`, and `S-DIRECT-EXCLUSIVE` for the direct find-remote. `S-REST-MODES` stays simulator-only: the observe-mode refusal was seen, a 503 was not. Not tried: a second remote or a repeater in the paired list, the Matter device, an X1 or X1S. `tests/fixtures/recorded/home.json` is the first capture from a real server.
- CI's `wheel-smoke` job no longer runs on macOS: its hosted runners are so often unavailable that the job sits queued and holds up the PR. It now runs on Linux and Windows only.
- **Behaviour change in MQTT-only setups:** `model` in `sofabaton_get_status` is null until the hub answers, instead of always "X2". A connected broker no longer counts as a hub: until a live message arrives on one of the hub's topics, the MQTT capabilities are left out and a limitation says what to check (the MAC, the hub's MQTT link, that it's an X2). With an X2 there, the first status call already reports it, since that call's own activity list request gets the answer. Tool calls are never held back meanwhile, and once a hub has been heard it counts for the life of the process. The fallback `hub_name` has no "X2 " prefix while the model is unknown.
- `/healthz` has a new boolean, `hub_verified`: whether the hub itself has been heard on the path in `via`. It still answers 200 whenever the broker is connected, and still asks the hub nothing.
- A `find_remote` refused because the hub's banner names an X1 or X1S now keeps that model, so later status calls report it (unless an X2 is answering over MQTT, in which case `SOFABATON_HUB_IP` belongs to some other hub).
- The server path is now checked against sofabaton-x-server 0.4.0 as well as 0.2.4: the contract tests run against both OpenAPI documents (0.4.0's is the one upstream commits at its release tag, not recorded from a running server), and `doctor` no longer warns about a 0.4.x server. 0.4.0 changes no route or field we read. Its Harmony import routes need no token but are not control routes, and a test shows the allow-list refuses them.
- A 503 from a hub that is connected but has not named its model yet (sofabaton-x-server 0.4.0, right after it connects) now says so and tells the model to try again in a few seconds, instead of "check that the hub is powered and online". The server's problem body is the same as for an offline hub except for its `detail`, so the two are told apart by that text. Reads and sends are not retried automatically: the server already asks the hub again before it answers 503.
- `sofabaton_list_devices` marks the hub's own Matter device (`device_class` `matter`, listed by sofabaton-x-server 0.3.0 for an X2 linked to a Matter controller) with a `note` field saying no activity uses it. It is still listed and still accepted as a target. This is a new assumption, `S-REST-MATTER`, not yet seen on a hub.
- The dev dependency `sofabaton-x` is now `>=0.2.9,<0.3`.

### Security

- The minimum PyJWT is now 2.15.0 (was 2.10). Older versions can raise a `RecursionError` before checking the signature in `PyJWKClient.get_signing_key_from_jwt`, which the Cloudflare Access check calls for every request to `serve --http` ([GHSA-42vr-xj54-vc7v](https://github.com/advisories/GHSA-42vr-xj54-vc7v)). CI installs the newest PyJWT, so its audit could not see the old floor.

### Fixed

- `sofabaton_find_remote` without a server (`SOFABATON_HUB_IP`) now makes every remote paired with the X2 beep, not only remote 1. It reads the hub's paired-device list first (`X2_REMOTE_LIST`, payload `00`, a read-only request that doesn't poll the remotes) and addresses the remotes in it; with no remote on the list, no answer within 2 s, or an unreadable row, it sends `00 00 08` (remote 1) as before, so the list can never make the call fail. The result's `sent` and `doctor` say which remotes were addressed and why. The opcode allow-list in `direct.py` is now explicit and tested. New assumption `S-DIRECT-PAIRED` (simulator-only); the request and its rows have not been seen on a real X2. HARDWARE_VALIDATION.md step 8a.
- An X1 or X1S configured with both `SOFABATON_URL` and `SOFABATON_MQTT_MAC` no longer claims `live_activity_state` and `control_while_app_open` for a moment after startup. The hub's model now rules MQTT out as soon as any call learns it, and errors say the hub is an X1S instead of blaming the broker connection.

## [0.5.0] - 2026-12-04

### Added

- Continuous deployment with [ha-deploy](https://github.com/SDNick484/ha-deploy)'s release mode: `deploy/app.toml` (the manifest), `deploy/release/build.sh` (an unprivileged build of one release), and a CI `release` job (`deploy/release/rehearse.sh`) that runs a real adopt, deploy, and rollback in an Alpine container. `python -m sofabaton_mcp` now runs the command line.
- CI `audit` job: pip-audit scans the runtime dependencies for known vulnerabilities on every push, PR, and weekly run.
- `deploy/docker/`: an optional non-root container (`Dockerfile`, `.dockerignore`), and a CI `docker` job that builds it and checks it serves (`smoke-test.sh`).
- `sofabaton_send_feedback`, **off by default**: set `SOFABATON_FEEDBACK=on` and restart, and a model can report a flaw in these tools (a bad value, or a state directory the server can't write, is a config problem and the tool stays off). The report is scrubbed with `logsafe.redact`, kept in `feedback.jsonl` in the new `SOFABATON_STATE_DIR` (default `$XDG_STATE_HOME/mcp-server-sofabaton`; the OpenRC service's `run.sh` sets `/var/lib/mcp-server-sofabaton`) (capped, rate limited, nothing sent anywhere), and the result carries a prefilled issue link for the person to read and open. `everyday` tier. Registered at startup only when the switch is set, so `tools/list` is unchanged otherwise. Uses the new shared `feedback.py` (mcp-server-shared f106e69).
- `GET /sofabaton/mcp/healthz`, the health check under the MCP path (the only one a tunnel routing `/sofabaton/mcp` reaches), and both health routes report the installed `commit` and `repo` from `/opt/mcp-server-sofabaton/COMMIT`, which `deploy/alpine/install.sh` now writes (pinning the default source to `main`'s current commit first). `remote.py` and the new `deploy/alpine/commit.sh` synced from mcp-server-shared a48209b; the install needs `git`, which it already installs.
- Every tool now has an authorization tier (`read`, `power-off`, `everyday` or `costly`), declared with `@tier` from the synced `remote.py`: the five read tools are `read`, `sofabaton_power_off` is `power-off`, and `sofabaton_start_activity`, `sofabaton_press_button`, `sofabaton_send_command` and `sofabaton_find_remote` are `everyday`. None is costly; no tool asks for confirmation. (A costly tool would ask the person to confirm in a prompt, and refuse where the app can't show it; `request_state_security` is passed to `MCPServer` so that works if one is ever added.) A new shared test fails any tool without a tier.
- Volume up is capped: at most 20 presses in any 5 minutes, counting the `VOL_UP` button (`sofabaton_press_button`) and commands named like "Volume Up" (`sofabaton_send_command`), across calls. A hub sends blind IR and can't read the level, so the receiver's own `max_volume` never saw these presses. Over the limit, the call is refused whole and points to the receiver's or TV's own volume tool. Volume down and mute are never limited. `SOFABATON_VOLUME_UP_LIMIT` lowers the cap (1-20). Uses the shared `WindowLimit` (shared `ratelimit.py` synced).
- `initialize` reports the package version as `serverInfo.version` (it was empty), so a bug report says which build answered.
- `scripts/smoke_stdio.py`: launches an installed server over stdio as an MCP client does and checks the first exchange. CI's new `wheel-smoke` job runs it against the built wheel on Linux, macOS and Windows; the release workflow runs it before publishing.

### Changed

- The Alpine service starts the server with `python -m sofabaton_mcp` from the venv beside `run.sh`, and its init script uses `/opt/mcp-server-sofabaton/current` when it exists (release mode). A plain `install.sh` install behaves as before.
- `tools/list` is smaller: input schemas no longer carry generated titles, optional arguments are plain types, and descriptions lose their `<use_case>`/`<important_notes>` wrappers and hard line wraps (`trim_tools`, in the shared `tools.py`, mcp-server-shared 6f34e07). Instructions plus the 10 tools' definitions go from 6,408 to 5,477 characters. Accepted arguments are unchanged.
- **Behaviour change for automated callers:** a Cloudflare Access service token now gets 403 unless its client ID is in the new `MCP_ALLOWED_SERVICE_TOKENS` (comma-separated), and an admitted token gets only the tiers in the new `MCP_AUTOMATION_TIERS` (default `read,power-off`; `everyday` may be added, `costly` never). People's logins are unaffected. Pulled in with the shared `remote.py` (mcp-server-shared f4719e3).

### Documentation

- README: a Claude Desktop config using `uvx`, and a note that each client runs its own copy of the server (two copies against one X2 are untested; the HTTP service shares one).

## [0.4.0] - 2026-11-10

### Breaking Changes

- **Tool Namespacing:** All 10 MCP tools are now prefixed with `sofabaton_` (`sofabaton_get_status`, `sofabaton_list_activities`, `sofabaton_list_devices`, `sofabaton_list_commands`, `sofabaton_start_activity`, `sofabaton_power_off`, `sofabaton_press_button`, `sofabaton_send_command`, `sofabaton_find_remote`, `sofabaton_get_recent_presses`) to avoid naming collisions in MCP clients when run alongside sibling smart home servers.
- **CLI Shorthand:** The `call` CLI subcommand accepts both prefixed (`sofabaton_get_status`) and legacy/shorthand names (`get_status`, `status`).

### Security

- **Network Topology Masking:** Internal LAN endpoints in `sofabaton_get_status` payloads are sanitized: `server["url"]` via `mask_url` and `mqtt["broker"]` via `mask_host_port` (e.g. `http://192.0.2.50:8480` -> `http://x.x.x.50:8480`, `192.0.2.100:1883` -> `x.x.x.100:1883`) to prevent leaking internal network topology to LLM context over stdout while preserving loopback and hostnames.

## [0.3.0] - 2026-10-27

### Added

- `find_remote` without sofabaton-x-server (X2, MQTT-only setups): with `SOFABATON_HUB_IP` set, it opens a
  short session on the hub's own TCP protocol (`CALL_ME` on UDP 8102, the hub connects back on
  `SOFABATON_DIRECT_PORT`, default 8200), checks the banner says X2, sends the one find-remote frame and hangs
  up. The hub doesn't acknowledge it, so the result says the beep is the only confirmation. Works only while
  the Sofabaton app is closed; otherwise it times out with that advice. Seen working on an X2 on 2026-10-27.
  `get_status` lists `find_remote` and a matching limitation; `doctor` checks the session without the
  find-remote frame, so it stays quiet. New assumptions `S-DIRECT-CALL-ME`, `S-DIRECT-BANNER`,
  `S-DIRECT-FIND` (hardware-verified), `S-DIRECT-LINGER` and `S-DIRECT-EXCLUSIVE`; HARDWARE_VALIDATION.md
  step 8a. `SOFABATON_HUB_IP` is ignored, with a config problem, when a server is configured.
- `serve --http`: `/healthz` reports whether the hub is reachable (200 with the hub name and path, `server`
  or `mqtt`) or not (503), instead of always 200 while the process is up. It reads the current state only:
  it never waits for MQTT or triggers a reconnect. The container smoke test checks it.
- `doctor --json` carries the shared registry summary under `assumptions` (every count, and every
  unverified, contradicted and hardware-verified assumption in full), the same block as the sibling servers.

### Fixed

- MQTT: stopping while the broker connection was still being made left that connection open (aiomqtt
  doesn't undo a connect that is cancelled, and `async with` never calls `__aexit__` for it). The process
  exiting closed it, but anything that waited for the broker's connections hung; Python 3.12+'s
  `Server.wait_closed()` does, which hung the test broker's shutdown about one run in thirty. `MqttHub`
  now lets an interrupted connect finish (`abandon_timeout`, 5 s) and disconnects it, and `stop()` waits
  for that.
- MQTT: a connection that dropped while idle is brought back before a command is sent, instead of the call
  failing until the next retry (up to a minute later). `MqttHub.ensure_connected()` wakes the reconnect loop
  and waits up to 2 s; a rejected login still fails at once and isn't retried.
- MQTT: a failed publish now says so ("MQTT publish failed (...)"), drops the connection and reconnects
  immediately, so it can't leave the hub marked disconnected over a connection that is actually up.
- A repeated press or command that fails part-way says how many went out ("Sent 2 of 5 presses before
  disconnect: ..."), so a retry doesn't resend the ones the hub already got. A failure on the first press is
  reported unchanged.

### Changed

- Synced the shared files to mcp-server-shared `b405485` (`remote.py`, `logsafe.py`, `tasks.py`,
  `ratelimit.py`, their tests and `scripts/sync_shared.py`), which also adds the shared `registry.py`.
- The assumption record and its queries (`Assumption`, `unverified`, `contradicted`) now come from the
  shared `registry.py`; `assumptions.py` keeps only the Sofabaton list. `unverified()` means "not yet seen
  on hardware" (`simulator-only`), so a contradicted assumption is no longer counted as unconfirmed.
  `doctor` lists contradicted assumptions in full, ahead of the unconfirmed ones (none today), and its
  `--json` report gains `contradicted_assumptions`.
- Rate limits use the shared `TokenBucket` and `refusal` (`ratelimit.py`) instead of a private copy.
  A refused call now says "try again in 1s" rather than "0s" when less than a second is left, and
  "it's more than the limit allows at once" when a call can never fit.

## [0.2.1] - 2026-10-17

### Changed

- MQTT support is included: `aiomqtt` is a regular dependency, so `pip install
  mcp-server-sofabaton` is all an X2 needs. The `[mqtt]` extra still resolves (to nothing), so
  existing install commands keep working.

## [0.2.0] - 2026-10-16

The first release on PyPI, and the first tested on a real hub.

### Seen working on hardware

On one X2 over MQTT (no sofabaton-x-server): login, the activity and device lists, an activity's
buttons, macros and favorites; `start_activity` and `power_off`, confirmed by the hub;
`press_button`; a macro and favorites through `send_command`; the settle window after an
activity change; and Wifi Device presses on `<MAC>/up`. Details in README's "Tested on" and in
`assumptions.py`.

### Changed

- Over MQTT, `list_commands` and `send_command` with a *device* as the target are refused at once,
  saying why and what would enable them: the X2 never answers `device/<MAC>/keys_request`. An
  activity's own buttons, macros and favorites are unaffected. `get_status` lists this under
  `limitations`.
- `doctor` expects that silence instead of warning about it, and `doctor --dump` records every MQTT
  message it saw (MAC masked).
- The Alpine install script now always installs the code it was given, even at the same version
  number, so re-running it upgrades.
- Without Cloudflare Access, `serve --http` refuses a `--public-host` and answers 403 to requests
  a tunnel or proxy forwarded, so a tunnel without Access can't reach it (mcp-server-shared #4).
  `--insecure-no-auth` turns this off, as before.

### Added

- `deploy/alpine/`: an OpenRC service with the `[mqtt]` extra, every setting in one env file, the
  broker password in its own file, and `run.sh doctor|check|call` with the service's environment.
- Issue templates, including a hardware report for testers.

### Fixed

- On Python 3.11, stopping the MQTT connection could hang (a cancellation lost inside
  `asyncio.wait_for`, fixed in CPython 3.12). Tasks are now stopped by `tasks.stop_task`, shared with
  the sibling servers.

## [0.1.0]

Installable from git only. Built against a simulator: sofabaton-x-server's REST API (recorded from
0.2.4) and an X2 over MQTT, with every protocol detail recorded as an assumption.
