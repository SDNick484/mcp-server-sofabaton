# mcp-server-sofabaton

[![CI](https://github.com/SDNick484/mcp-server-sofabaton/actions/workflows/ci.yml/badge.svg)](https://github.com/SDNick484/mcp-server-sofabaton/actions/workflows/ci.yml)

An [MCP](https://modelcontextprotocol.io) server for **Sofabaton X1, X1S and X2** universal
remote hubs. It lets an MCP client such as Claude start and stop activities, press remote
buttons, send macros, favorites and device commands, find the remote, and read the presses of
buttons you've bound to it.

All three models work through [sofabaton-x-server](https://pypi.org/project/sofabaton-x-server/).
An **X2** can also be reached over **MQTT**, either on its own or alongside the server. That adds
live activity state, and keeps the hub controllable while the Sofabaton app is open. Every
response tells the model which model it's talking to and what that hub can and can't do.

> **Status: alpha, looking for testers.** Tested on one X2: over MQTT, directly, and through
> sofabaton-x-server 0.4.0 (see [Tested on](#tested-on)). No X1 or X1S has been tried, and a server
> older than 0.4.0 has run only without a hub. If you
> have a Sofabaton hub, a report of what does and doesn't work on yours is the most useful thing
> you can send: [open a hardware report](https://github.com/SDNick484/mcp-server-sofabaton/issues/new?template=hardware_report.yml).

Not affiliated with Sofabaton.

## Tested on

| | |
| --- | --- |
| Hub | One Sofabaton **X2**, one remote paired, on firmware 9 for everything below (updated to 10 on 2026-12-22, after the last run). Day to day over **MQTT only** (no sofabaton-x-server); sofabaton-x-server 0.4.0 was run against it for one session (2026-12-22) |
| Broker | Home Assistant's Mosquitto add-on |
| Server | Alpine Linux in a Proxmox LXC, Python 3.14, as the OpenRC service in `deploy/alpine/` |
| Client | Claude, over Streamable HTTP through a Cloudflare Tunnel with Cloudflare Access |
| Setup | 5 activities, 6 devices, 1 macro, 7 favorites (on the TV and on a Home Assistant Wifi Device) |

**Seen working on that X2 (2026-10-16):** listing activities, devices, buttons, macros and
favorites; starting an activity and powering it off, with the hub's confirmation; hard buttons
(`VOL_UP`); a macro; favorites on two different devices; holding presses until the power macro
has settled (about 5 s here, inside the 6 s window); and presses of a button bound to a Wifi
Device arriving on `<MAC>/up`.

**Seen not working, and handled:** the X2 never answers a request for a device's own command list
over MQTT, so device commands over MQTT are refused up front with what would enable them
(sofabaton-x-server). And a burst of a dozen or so unanswered requests left that X2 still
publishing state but answering nothing until it was power-cycled; nothing in the server sends
requests like that.

**Seen working on that X2 (2026-10-27):** finding the remote with no server, directly over the
hub's own protocol (`SOFABATON_HUB_IP`). The hub connected back in 0.13 s across subnets, the remote
beeped, and the X2's MQTT link carried on. The hub doesn't acknowledge it, so the beep is the only
confirmation.

**Seen working on that X2 (2026-12-22):** the sofabaton-x-server path, against server 0.4.0: `doctor`,
the names, a dry run, starting an activity and powering it off (each `done` in under 5 s), buttons, a
device command, and find-remote, all seen in the room. With the Sofabaton app open, the server went to
observe mode and commands were refused. Directly (no server), the X2 answered the paired-remote list, the
firmware number from its banner matched the app, and a direct session timed out without disturbing the
server and app that held the hub. Still not seen: a 503 from the server (the hub would have to be
unplugged), a second remote or a repeater in the paired list, an X1 or X1S.

**Not tested on hardware yet:** the X1 and X1S, sofabaton-x-server with any hub, an X2 on both
paths at once, more than one hub, brokers other than Mosquitto, and other firmware. Each detail
the code relies on is a named assumption with its source and status in
[PROTOCOL.md](https://github.com/SDNick484/mcp-server-sofabaton/blob/main/PROTOCOL.md); [HARDWARE_VALIDATION.md](https://github.com/SDNick484/mcp-server-sofabaton/blob/main/HARDWARE_VALIDATION.md) is the
checklist for confirming them on your hub.

## What works with which hub

|                                                  | X1 / X1S         | X2 + server     | X2 + server + MQTT          | X2, MQTT only    |
| ------------------------------------------------ | ---------------- | --------------- | --------------------------- | ---------------- |
| Activities, buttons, macros, favorites           | yes              | yes             | yes                         | yes              |
| A device's own commands                          | yes              | yes             | yes (not while the app is open) | no: the X2 doesn't list them over MQTT |
| Find the remote                                  | yes              | yes             | yes                         | yes, with `SOFABATON_HUB_IP` (not while the app is open; unconfirmed: listen for it) |
| Model and firmware                               | yes              | yes             | yes                         | the model once the hub answers; the firmware number after a `find_remote` with `SOFABATON_HUB_IP` |
| Presses of buttons bound to a Wifi Device        | yes (HTTP)       | yes             | yes                         | yes (MQTT)       |
| Live activity state (pushed by the hub)          | no               | no              | yes                         | yes              |
| Control while the Sofabaton app is open          | no               | no              | yes: falls back to MQTT     | yes              |
| Needs                                            | server           | server          | server + broker             | broker + the MAC |

**MQTT is X2-only.** The X1 and X1S have no MQTT; on those models, the server is the only way in
and everything in the first three rows works through it. `sofabaton_get_status` reports this as
`model`, `capabilities` and `limitations`, so the model can plan around it. For example, on an
X1S it says *"This is an X1S: live activity state, control while the Sofabaton app is open,
and MQTT presses need an X2."*

## How it reaches the hub

```
Claude ──► mcp-server-sofabaton ──┬──► sofabaton-x-server ──► hub (X1, X1S, X2)
          (picks a path per call) └──► MQTT broker ◄────────► hub (X2 only)
```

- **Through sofabaton-x-server (any model).** Sofabaton publishes no API. The
  [sofabaton-x](https://pypi.org/project/sofabaton-x/) library reverse-engineers it by
  sitting between the hub and the official app as a proxy, so one process owns the hub at a
  time. sofabaton-x-server is that process, with a REST API. Going through it means many
  clients can share the hub. It also means a model can only reach the control routes: editing,
  erasing and restoring the hub need a token this project never holds.
- **Over MQTT (X2).** The X2 keeps its own connection to the broker you set in the Sofabaton
  app (Me → Connect to Home Assistant). It answers list requests and takes commands on topics
  under its MAC, and it announces every activity change. This doesn't go through the proxy, so
  it keeps working while the app holds it.
- **Directly, for one thing (X2, no server).** Finding the remote has no MQTT topic, so with
  `SOFABATON_HUB_IP` set and no server, `sofabaton_find_remote` opens a short session on the hub's own
  protocol, reads the hub's list of paired remotes (read-only), sends the find frame to every remote on it (to
  remote 1 if the list names none), and hangs up. Nothing else goes that way.

With both configured, each call uses the server when it's in control mode and MQTT otherwise.
Names are resolved on whichever path is used, so ids never cross from one to the other.

## Install

```sh
python -m venv ~/.venvs/sofabaton && . ~/.venvs/sofabaton/bin/activate
pip install mcp-server-sofabaton
```

From source instead (for the newest code, or to run the tests):

```sh
git clone https://github.com/SDNick484/mcp-server-sofabaton.git && cd mcp-server-sofabaton
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]" && pytest
```

Requires Python 3.11+. MQTT support (`aiomqtt`, which brings `paho-mqtt`) is included; the
`[mqtt]` extra older instructions mention still works and adds nothing.

**Claim sofabaton-x-server.** Open its control panel and set up an admin account (Server
settings > Access). Until you do, it lets anyone on the LAN edit and erase hubs. `doctor` warns
while it's unclaimed.

## Configuration

Environment variables (an MCP client may not pass your shell's environment, so set them in the
client's config):

| Setting                         | Default                 | What it does                                                                    |
| ------------------------------- | ----------------------- | ------------------------------------------------------------------------------- |
| `SOFABATON_URL`                 | `http://localhost:8480` | sofabaton-x-server's address. `none` for MQTT only                              |
| `SOFABATON_HUB`                 | *(the only hub)*        | Hub id or name, when the server manages more than one                          |
| `SOFABATON_MQTT_URL`            | *(off)*                 | `mqtt://[user:pass@]host[:1883]` or `mqtts://...` (X2 only)                     |
| `SOFABATON_MQTT_USERNAME`       |                         | If not in the URL                                                              |
| `SOFABATON_MQTT_PASSWORD`       |                         | If not in the URL                                                              |
| `SOFABATON_MQTT_PASSWORD_FILE`  |                         | Read the password from a file (wins over the others)                           |
| `SOFABATON_MQTT_MAC`            | *(from the server)*     | The X2's MAC. Needed for MQTT only; with a server it's learned                |
| `SOFABATON_MQTT_SETTLE_S`       | `6`                     | After an activity change over MQTT, hold presses off this long                  |
| `SOFABATON_HUB_IP`              | *(off)*                 | MQTT only, X2: the hub's IPv4 address, so `find_remote` works without a server  |
| `SOFABATON_DIRECT_PORT`         | `8200`                  | TCP port the hub connects back to for that. Must be free and reachable from the hub |
| `SOFABATON_DRY_RUN`             | off                     | Read the hub, send nothing that changes anything (`serve --dry-run` too)        |
| `SOFABATON_VOLUME_UP_LIMIT`     | `20`                    | Volume-up presses allowed in any 5 minutes, 1-20                                |
| `SOFABATON_FEEDBACK`            | off                     | `on` adds the `sofabaton_send_feedback` tool (see [Feedback](#feedback-off-by-default)) |
| `SOFABATON_STATE_DIR`           | `$XDG_STATE_HOME/mcp-server-sofabaton` (`~/.local/state/...`); the service uses `/var/lib/mcp-server-sofabaton` | Where the server keeps files (today only `feedback.jsonl`). Created owner-only when first needed |
| `MCP_ALLOWED_SERVICE_TOKENS`    | *(none)*                | HTTP only: Cloudflare Access service-token client IDs (comma-separated, e.g. `token-1.access`) allowed in. A service token not listed gets 403 |
| `MCP_AUTOMATION_TIERS`          | `read,power-off`        | HTTP only: the tiers an admitted service token may use. May add `everyday`; `costly` is refused at startup |
| `SOFABATON_LOG_UNREDACTED`      | off                     | Don't mask IPs and MACs in logs (`--no-redact`); passwords and other secrets stay masked |

There is deliberately no sofabaton-x-server token setting. Bad values are reported by name at
startup and by `doctor`, rather than failing later.

Typical setups:

```sh
# X1 / X1S, or an X2 without MQTT
SOFABATON_URL=http://192.168.1.70:8480

# X2, both paths (recommended)
SOFABATON_URL=http://192.168.1.70:8480
SOFABATON_MQTT_URL=mqtt://sofabaton@192.168.1.10:1883
SOFABATON_MQTT_PASSWORD_FILE=/etc/mcp/sofabaton-mqtt.pw

# X2, MQTT only (no sofabaton-x-server)
SOFABATON_URL=none
SOFABATON_MQTT_URL=mqtt://sofabaton:secret@192.168.1.10:1883
SOFABATON_MQTT_MAC=02:AB:34:CD:56:EF
SOFABATON_HUB_IP=192.168.1.25        # optional: find_remote without a server
```

**Finding the remote without a server.** No MQTT topic makes the remote beep, but the hub's own
TCP protocol (the one the Sofabaton app speaks) does. With `SOFABATON_HUB_IP` set and no
`SOFABATON_URL`, `sofabaton_find_remote` sends the hub a `CALL_ME` on UDP 8102, the hub connects back to
this machine on TCP `SOFABATON_DIRECT_PORT`, and a read-only request for its paired remotes and one
find-remote frame, addressed to every remote on that list (remote 1 if it names none), go over that session,
nothing else. Three things follow from how the hub works. It serves one client at a time, so
this works only while the Sofabaton app is closed (otherwise the hub doesn't connect back and the
tool says so). The hub must be able to reach this machine on that port. And the hub doesn't
acknowledge the frame, so the result says *sent*, and the beep is the confirmation. `doctor`
checks the session without the find-remote frame, so it stays quiet, and says which remotes a find would address. `SOFABATON_HUB_IP` is
ignored when a server is configured: the server holds the hub's session and finds the remote itself.

## First contact

```sh
mcp-server-sofabaton doctor     # each layer, with a hint for whatever fails
mcp-server-sofabaton check      # the model, the path, capabilities, and the names the model will use
mcp-server-sofabaton call sofabaton_start_activity activity="Watch Shield"    # one tool, as the model calls it (or shorthand 'call start_activity')
```

`doctor` checks the server (reachable, version, claimed, hub session, mode, identity,
catalog) and MQTT (login, the X2 answering on its topics). If the X2 doesn't answer on the
uppercase-MAC topics, it tries lowercase and tells you. `doctor --listen 30` prints everything
the X2 publishes while you press keys on the remote. `doctor --dump DIR` saves a redacted
capture for `tests/fixtures/recorded/`.

## Use it with an MCP client

Local (stdio): Claude Code and Claude Desktop launch it themselves. With
[uv](https://docs.astral.sh/uv/) installed, `uvx` fetches and runs the published package, so there's no
venv to manage. In Claude Desktop's `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "sofabaton": {
      "command": "uvx",
      "args": ["mcp-server-sofabaton"],
      "env": {
        "SOFABATON_URL": "http://192.168.1.70:8480",
        "SOFABATON_MQTT_URL": "mqtt://sofabaton:secret@192.168.1.10:1883"
      }
    }
  }
}
```

Or point `command` at the venv you installed into (`~/.venvs/sofabaton/bin/mcp-server-sofabaton`; on
Windows, `...\Scripts\mcp-server-sofabaton.exe`). Claude Desktop doesn't see your shell's `PATH`, so if it
can't start `uvx`, give its full path (`which uvx`, or `where uvx` on Windows).

For Claude Code: `claude mcp add sofabaton -e SOFABATON_URL=http://192.168.1.70:8480 -- uvx mcp-server-sofabaton`.

Each client starts its own copy of the server, and each copy sends the X2 one MQTT request at a time. Two
copies at once (Claude Desktop and Claude Code, say) haven't been tried against a real X2, which once stopped
answering after a burst of requests ([Tested on](#tested-on)). If you use more than one client, the HTTP
service below gives them one shared copy.

> [!WARNING]
> **This server turns your devices on and off. Don't put it on a network you don't trust without
> authentication in front of it.** Without Cloudflare Access configured, the HTTP server serves
> only requests that start on this machine: it won't listen on anything but `127.0.0.1`, won't
> start with a `--public-host`, and answers 403 to any request a tunnel or proxy forwarded
> (`Cf-Connecting-IP`, `X-Forwarded-For`, ...). `--insecure-no-auth` turns those checks off for a
> trusted-LAN test. With a tunnel, set `CF_ACCESS_TEAM_DOMAIN` and `CF_ACCESS_AUD` so the server
> checks Access's signed assertion on every request itself.

As a service (Streamable HTTP), to share one instance between Claude Code, Claude Desktop and
the mobile app through a Cloudflare Tunnel with Cloudflare Access in front:

```sh
CF_ACCESS_TEAM_DOMAIN=<team>.cloudflareaccess.com CF_ACCESS_AUD=<aud tag> \
  mcp-server-sofabaton serve --http --public-host mcp.example.com    # 127.0.0.1:8714/sofabaton/mcp
```

Every request must carry a valid Access JWT (`Cf-Access-Jwt-Assertion`). The checks and the
flags are documented in `src/sofabaton_mcp/remote.py`. The Host-header (DNS-rebinding) checks stay on
even with `--bind 0.0.0.0`: for LAN clients, also pass `--public-host <this machine's LAN IP>`.

`GET /healthz` needs no JWT, so a local monitor (Uptime Kuma, a Proxmox hook) can poll it. It answers
200 `{"status": "ok", "hub": "Living Room X2", "via": "server", "hub_verified": true}` (or `"via": "mqtt"`)
while either path is up, and 503 `{"status": "degraded", "error": "health check failed"}` when it isn't.
Over MQTT, "up" means the broker is connected; `hub_verified` is false until the hub itself has been heard
there (the check never asks it, so on a fresh start that can take until the first tool call or button press).
The 503 body gives no reason, since it's unauthenticated; `sofabaton_get_status` or `doctor` say why.
`GET /sofabaton/mcp/healthz` answers the same (the one a tunnel that routes only `/sofabaton/mcp`
reaches), and both report `"commit"` and `"repo"` from `/opt/mcp-server-sofabaton/COMMIT`, which
`deploy/alpine/install.sh` writes.

### As an OpenRC service on Alpine (e.g. a Proxmox LXC)

`deploy/alpine/` installs it the same way as mcp-server-webos and -harmony, so all three can share
an LXC: a venv in `/opt/mcp-server-sofabaton`, a `mcp-sofabaton` system
user, every setting in `/etc/mcp-server-sofabaton/env`, and `supervise-daemon` restarting it if
it exits. Keep the broker password out of the env file: put it in
`/etc/mcp-server-sofabaton/mqtt-password` (`0640 root:mcp-sofabaton`) and set
`SOFABATON_MQTT_PASSWORD_FILE` to that path.

```sh
git clone https://github.com/SDNick484/mcp-server-sofabaton.git && cd mcp-server-sofabaton
sh deploy/alpine/install.sh                                # as root; re-run to upgrade
vim /etc/mcp-server-sofabaton/env                          # SOFABATON_URL and/or SOFABATON_MQTT_*, Access
su -s /bin/sh mcp-sofabaton -c '/opt/mcp-server-sofabaton/run.sh doctor'
rc-update add mcp-server-sofabaton default && rc-service mcp-server-sofabaton start
```

Because every setting is an environment variable, `run.sh` takes a subcommand and runs it with
exactly the service's environment: `run.sh doctor`, `run.sh check`, `run.sh call get_status`.
Logs are in `/var/log/mcp-server-sofabaton/server.log`. CI runs `deploy/alpine/smoke-test.sh` in a
stock `python:3.12-alpine` container: install, the test suite on musl, `run.sh doctor`, the
service under OpenRC, and an MCP call over HTTP reaching a simulated X2 on both paths.

#### Deployed on every merge (optional)

`deploy/app.toml` is the manifest for [ha-deploy](https://github.com/SDNick484/ha-deploy)'s release
mode, which deploys every merge to `main` whose checks passed and puts the previous release back if
the new one does not come up reporting its commit on `/healthz`. It builds each commit as an
unprivileged user with `deploy/release/build.sh` (a venv and `run.sh`, nothing else), installs it as
`/opt/mcp-server-sofabaton/releases/<sha>`, and points `/opt/mcp-server-sofabaton/current` at it. The
OpenRC script uses `current` when it exists and the plain install otherwise, so one host can move
from `install.sh` to release mode without a reinstall: the settings in
`/etc/mcp-server-sofabaton/env` are never touched, and `current/run.sh doctor` runs with them as
before. On the deploy host, once:

```sh
# as root, after `sh deploy/alpine/install.sh` has been run at some point (user, settings, service)
vim /etc/ha-deploy/projects.conf      # this server's line: mode=release repo=... user=mcp-sofabaton health=...
rc-service ha-deploy reload
su -s /bin/sh deploy -c 'git -C /srv/mcp/mcp-server-sofabaton pull --ff-only'
su -s /bin/sh deploy -c 'ha-deploy adopt mcp-sofabaton --sha "$(git -C /srv/mcp/mcp-server-sofabaton rev-parse HEAD)"'
rc-update add mcp-server-sofabaton default
```

The CI `release` job (`deploy/release/rehearse.sh`) runs that adoption with the real deployer in an
`alpine:3.24` container, then a deploy of a second commit, and a deploy of a commit that cannot start,
which must end with the previous release running again.

### In a container (optional)

`deploy/docker/Dockerfile` builds a non-root image (user 10001). The only state is `feedback.jsonl`, in the
`/data` volume (`SOFABATON_STATE_DIR`), and only with `SOFABATON_FEEDBACK=on`:

```sh
docker build -f deploy/docker/Dockerfile -t mcp-server-sofabaton .
docker run --rm -e SOFABATON_URL=http://192.0.2.10:8480 mcp-server-sofabaton doctor
docker run -d --name sofabaton -p 127.0.0.1:8714:8714 -v sofabaton-data:/data \
  -e MCP_HTTP_BIND=0.0.0.0 -e SOFABATON_URL=http://192.0.2.10:8480 \
  -e CF_ACCESS_TEAM_DOMAIN=<team>.cloudflareaccess.com -e CF_ACCESS_AUD=<aud tag> \
  mcp-server-sofabaton
```

Inside the container the server has to listen on `0.0.0.0`, which it refuses without the Access settings.
The container needs outbound TCP to sofabaton-x-server (`SOFABATON_URL`, and `localhost` there is the
container itself) and/or to the X2's MQTT broker (`SOFABATON_MQTT_URL`); there is no discovery. For the
broker password, mount a file and set `SOFABATON_MQTT_PASSWORD_FILE`. `find_remote` without a server
(`SOFABATON_HUB_IP`) has the hub connect back to the machine on `SOFABATON_DIRECT_PORT`, and the address it
is given would be the container's own, so that mode needs `--network host`. CI builds the image and checks
that it runs as non-root and that `serve --http` answers `/healthz` (`deploy/docker/smoke-test.sh`).

## Tools

| Tool                         | What it does                                                                                    |
| ---------------------------- | ----------------------------------------------------------------------------------------------- |
| `sofabaton_get_status`         | Start here: model, running activity, `via` (server or MQTT), `capabilities`, `limitations`, `transition` |
| `sofabaton_list_activities`    | Activities, marking the running one                                                             |
| `sofabaton_list_devices`       | Devices (brand and class over the server; names only over MQTT). The hub's own Matter device is marked |
| `sofabaton_list_commands`      | Named commands for an activity (macros, favorites) or a device (default: the running activity)  |
| `sofabaton_start_activity`     | Start an activity and wait for the hub to confirm; `unchanged` if it's already running          |
| `sofabaton_power_off`          | Power off the running activity and confirm                                                      |
| `sofabaton_press_button`       | A remote hard button (`VOL_UP`, `PAUSE`, `OK`, ...) 1-10 times, through the running activity    |
| `sofabaton_send_command`       | A macro, favorite or device command by name, 1-10 times                                         |
| `sofabaton_find_remote`        | Make the remote beep (the server, or on an X2 with `SOFABATON_HUB_IP` the hub directly)          |
| `sofabaton_get_recent_presses` | Presses of remote buttons bound to a Wifi Device: the remote as an input to the agent          |
| `sofabaton_send_feedback`      | **Off by default** (`SOFABATON_FEEDBACK=on`; not listed otherwise): save a report about a flaw in these tools, and return a prefilled issue link for the person to read and open |

Every tool has an authorization tier, which matters when something other than a person connects
(a scheduled job using a Cloudflare Access service token): `read` for the `get_`/`list_` tools,
`power-off` for `sofabaton_power_off`, and `everyday` for starting an activity, pressing a button,
sending a command, finding the remote and `sofabaton_send_feedback`. An admitted service token gets `read` and `power-off`
unless `MCP_AUTOMATION_TIERS` adds `everyday`, and a token whose client ID isn't in
`MCP_ALLOWED_SERVICE_TOKENS` is refused (403). `sofabaton_press_button` and `sofabaton_send_command`
are `everyday`, not `power-off`, because a named command can power a device on. People may use every tier.
**None is costly; no tool asks for confirmation.** (A costly tool, a chore to undo, would ask the person
to confirm in a prompt the model can't answer, and refuse where the app can't show one.)

Actions return `{outcome: done | unchanged | dry_run, detail, via, sent}`. `sent` lists the
exact requests or publishes, with the MAC shown as `<MAC>`. When something can't work on this
hub, the error says why and what would enable it.

### Feedback (off by default)

A model that works around a flaw in a tool (several calls because a list has no filter, a guess because
an error didn't say what to try) still gets the right answer, so nobody learns the flaw exists.
`sofabaton_send_feedback(kind, summary, tool, detail, source)` lets it say so. It is an experiment, so it
is not in `tools/list` unless you turn it on, and turning it off again is a restart, not a release.

- **On:** `SOFABATON_FEEDBACK=on`, then restart. For the OpenRC service, add it to
  `/etc/mcp-server-sofabaton/env` and `rc-service mcp-server-sofabaton restart`. **Off:** remove it (or set
  `off`) and restart. A value other than on or off, or a state directory the server can't write, is reported
  as a config problem (startup log, `doctor`) and leaves the tool off.
- **File:** `feedback.jsonl` in the state directory (`SOFABATON_STATE_DIR`), so
  `/var/lib/mcp-server-sofabaton/feedback.jsonl` for the service. The directory is created owner-only with
  the first report if it doesn't exist yet.
- **What it keeps:** one JSON line per report (kind, tool, summary, detail, who reported it,
  this package's version with the hub model when known, and how many times it was reported). The text is
  cut to length and run through the same redaction as the logs (addresses, MACs, credentials), and the
  file is capped and rate limited. Nothing is sent anywhere, and no tool reads it back: it is for you to read.
- **What the link does:** the result carries a prefilled "new issue" link for this repository. The model is told
  to offer it to you, not to open it. Nothing is filed unless you open the link and submit. Read the text
  first: activity and device names are your household's own words, and redaction only catches addresses
  and credentials.
- It has the `everyday` tier, so an automated caller (a service token) can't file by default.

### A session against the simulator

An X2 with both paths. Someone opens the Sofabaton app partway through, and the server
switches to MQTT. (Output from `simulate`, trimmed.)

```
> sofabaton_get_status
  {"model": "X2", "via": "server", "running_activity": null, "transition": null,
   "capabilities": ["catalog", "activities", "buttons", "commands", "presses", "find_remote",
                    "hub_info", "live_activity_state", "control_while_app_open"],
   "limitations": [], "firmware_version": 300, "firmware_unsupported": false,
   "firmware_outdated": false, ...}

> sofabaton_start_activity {"activity": "Watch Shield"}
  {"outcome": "done", "detail": "Start Watch Shield", "via": "server",
   "sent": ["POST /api/v1/hubs/a1b2c3/activities/101/start"]}

> sofabaton_press_button {"button": "VOL_UP", "repeat": 3}
  {"outcome": "done", "detail": "Press VOL_UP x3 on activity Watch Shield", "via": "server", ...}

# (someone opens the Sofabaton app: sofabaton-x-server goes to observe mode)

> sofabaton_start_activity {"activity": "Listen to Music"}
  {"outcome": "done", "via": "mqtt",
   "detail": "Start Listen to Music. The X2 announced it early; its power macro may run for a
              few more seconds (presses wait 6s).",
   "sent": ["publish activity/<MAC>/activity_control_down {\"data\": {\"activity_id\": 102, \"state\": \"on\"}}"]}

> sofabaton_send_command {"command": "Input HDMI 2", "target": "Onkyo Receiver"}
  ERROR: The X2 just changed activity and its power macro may still be running; a press now
  could interrupt it. Try again in 5s (SOFABATON_MQTT_SETTLE_S sets this window).

> sofabaton_get_status
  {"model": "X2", "via": "mqtt", "running_activity": "Listen to Music",
   "transition": "power macro may still be running (presses wait 5s more)",
   "capabilities": ["catalog", "activities", "buttons", "commands", "presses", "hub_info",
                    "live_activity_state", "control_while_app_open"],
   "limitations": ["The Sofabaton app holds sofabaton-x-server's proxy (observe mode): commands
                    go over MQTT meanwhile, and find_remote waits until the app is closed."], ...}
```

The same calls on an X1S go through the server, and `limitations` says the MQTT features need
an X2.

## The remote as an input

A "Wifi Device" on the hub is a virtual device whose commands do nothing but report the press.
On the X2 it can report to `<MAC>/up` on your broker, and on any model it can report over HTTP
to sofabaton-x-server. Bind one to a key (say, a long press of a color button) and
`sofabaton_get_recent_presses` sees it. A remote button can then mean "ask the assistant" or "run my
bedtime routine" to an agent that watches for it. Wifi Devices are set up in the Sofabaton app
or the server's control panel: that's editing the hub, which this server doesn't do.

## Safety design

- **No token, so no edits.** sofabaton-x-server lets anyone read and control, and requires a
  token for editing, deleting, erasing and restoring. This project never holds one.
- **A local route allow-list too.** The REST client can only make GETs and the four control
  POSTs (`send`, activity `start`/`stop`, `find-remote`). Anything else raises before a request
  leaves the process. `test_openapi_contract.py` checks that the allow-list matches exactly
  those routes in the server's published API.
- **MQTT topics are fixed.** Only the topics in `protocol.py` are ever published to, with
  payloads built from names resolved against the hub's own lists.
- **Names, not ids.** The model never supplies an id. Buttons are an enum. `POWER_ON` and
  `POWER_OFF` are left out, so starting and stopping always go through the tools that confirm.
- **Confirmation, not trust.** `accepted: true` means the hub took the frame. Starts and stops
  wait for the hub to report the change.
- **Don't interrupt a macro.** Over MQTT the X2 announces a change at the *start* of its power
  macro and never says when it's done, so presses wait out a settle window.
- **Rate limits and caps.** Per call: at most 10 repeats, 100-2000 ms apart. Across calls (a
  model in a loop): 20 presses in a burst, then 4 a second; 4 activity changes in a burst, then
  one per 15 s. A call over the limit is refused whole, never half-sent.
- **Volume up is capped: at most 20 presses in any 5 minutes**, counting the `VOL_UP` button and
  commands named like "Volume Up". A hub can't read the receiver's level, so every press is one step
  louder; the receiver's own server caps a level it is set to (`max_volume`), but not presses sent
  through the hub. Volume down and mute are never limited. `SOFABATON_VOLUME_UP_LIMIT` lowers the cap
  (1-20). A macro that presses volume up inside the hub isn't seen, so it isn't counted.
- **Dry run.** `serve --dry-run` (or `call --dry-run`) reads the hub and reports what it would
  send.
- **Logs are redacted**: IP addresses and MACs (unless `--no-redact`), and always secrets (passwords
  in URLs, JWTs, bearer tokens, keys). They go to stderr; stdout is the
  MCP transport.
- **Network topology masking**: Structured tool payloads returned over stdout (`sofabaton_get_status`)
  sanitize internal LAN IPv4 addresses, URLs, and broker endpoints (`x.x.x.<octet>`, `http://x.x.x.<octet>:<port>`),
  preventing LAN topology leakage to the LLM context while preserving loopback (`127.0.0.1`) and hostnames.
- **A tier on every tool.** Automated callers (service tokens) get only the tiers `MCP_AUTOMATION_TIERS`
  allows, `read` and `power-off` by default, and only if `MCP_ALLOWED_SERVICE_TOKENS` lists them. This is
  separate from the volume cap above, which limits everyone. See [Tools](#tools).
- Every tool has a title and explicit MCP annotations. Nothing is destructive.

## Troubleshooting

| Message                                                    | Meaning                                                                                    |
| ---------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| `Can't reach sofabaton-x-server at ...`                    | It isn't running, or `SOFABATON_URL` is wrong for the environment the client launched us in |
| `... close the app on every phone and tablet`              | The app holds the proxy (observe mode). On an X2, MQTT would keep it controllable          |
| `has no session with the hub right now`                    | The hub is off the network, or its IP changed. Check the server's control panel            |
| `didn't report it finished within 30s`                     | A long power macro, or a device didn't respond. Check `get_status` before retrying         |
| `no hub has answered on it yet` (a limitation, with `model` null) | The broker is fine, but nothing on it has the hub's MAC. Same causes as the next row, or the hub is an X1/X1S |
| `The X2 didn't answer the ... request over MQTT`           | The X2 isn't linked to this broker, or the MAC is wrong. Run `doctor`                      |
| `the MQTT broker at ... rejected the login`                | Wrong user or password in `SOFABATON_MQTT_URL`                                             |
| `power macro may still be running`                         | Expected for a few seconds after a change over MQTT                                        |
| `Rate limit: refusing to ...`                              | Many presses in a short time. Wait and retry if it was deliberate                          |
| `Volume-up limit: refusing to ...`                         | 20 volume-up presses in 5 minutes. Set a level with the receiver's or TV's own volume tool |

## Development

```sh
pip install -e ".[dev]"
pytest -q           # everything, no hardware: fakes for the server, the broker and the X2
ruff check . && ruff format --check . && mypy
```

The simulator runs the same fakes as real services, so you can point a client (or `doctor`)
at them:

```sh
mcp-server-sofabaton simulate                 # X2: fake server + broker + X2; type `help` at sim>
mcp-server-sofabaton simulate --model X1S     # server only
mcp-server-sofabaton simulate --no-server     # X2 over MQTT only
```

It prints the `export` lines for another terminal. At its `sim>` prompt you act as the
physical remote (`off`, `start <activity>`, `key <device> <key>`) or change the scene
(`app on` puts the server in observe mode).

The MQTT tests use an in-package broker by default. To run them against mosquitto, as CI does:

```sh
docker compose -f dev/compose.yaml up -d
MQTT_TEST_BROKER=mqtt://127.0.0.1:1883 pytest -q tests/test_mqtt.py tests/test_tools.py tests/test_tooling.py -rs
```

What the tests cover:

| File                       | Covers                                                                                                 |
| -------------------------- | ------------------------------------------------------------------------------------------------------ |
| `test_openapi_contract.py` | Our routes, types and the fake's payloads against the OpenAPI documents of sofabaton-x-server 0.2.4 (recorded) and 0.4.0 (from upstream's repository) |
| `test_client.py`           | The server path for every model, capabilities, confirmation                                            |
| `test_mqtt.py`             | The X2 over MQTT, alone and with the server, against a real broker over sockets                        |
| `test_tools.py`            | The MCP contract the model sees (schemas, annotations, structured results)                            |
| `test_safety.py`           | Dry run, rate limits, caps, config validation, redaction                                               |
| `test_tooling.py`          | `doctor`, `check`, `call` and `simulate`, including as real processes                                   |
| `test_recorded.py`         | Replays captures from a real hub (`doctor --dump`) through the real parsers                            |
| `test_assumptions.py`      | Every assumption appears here and in HARDWARE_VALIDATION.md                                           |

## Verification status

These are the protocol assumptions the code depends on. `hardware-verified` means seen on a real
hub; the rest are verified against the simulator only (details and sources in [PROTOCOL.md](https://github.com/SDNick484/mcp-server-sofabaton/blob/main/PROTOCOL.md)):

| Assumption             | Confidence | Status         |
| ---------------------- | ---------- | -------------- |
| `S-REST-API`           | high       | hardware-verified |
| `S-REST-MODES`         | medium     | simulator-only |
| `S-REST-START`         | low        | hardware-verified |
| `S-REST-MATTER`        | medium     | simulator-only |
| `S-X1-NO-MQTT`         | high       | simulator-only |
| `S-MQTT-UP`            | high       | hardware-verified |
| `S-MQTT-STATE`         | high       | hardware-verified |
| `S-MQTT-MAC-CASE`      | medium     | hardware-verified |
| `S-MQTT-CONTROL`       | medium     | hardware-verified |
| `S-MQTT-KEYS`          | medium     | hardware-verified |
| `S-MQTT-MACRO`         | medium     | hardware-verified |
| `S-MQTT-FAVORITE`      | low        | hardware-verified |
| `S-MQTT-DEVICE`        | high       | simulator-only |
| `S-MQTT-LISTS`         | medium     | hardware-verified |
| `S-MQTT-DEVICE-KEYS`   | high       | hardware-verified |
| `S-MQTT-IDS`           | low        | simulator-only |
| `S-MQTT-SERIAL`        | medium     | simulator-only |
| `S-MQTT-REPLY-TIMEOUT` | low        | hardware-verified |
| `S-MQTT-SETTLE`        | low        | hardware-verified |
| `S-DIRECT-CALL-ME`     | high       | hardware-verified |
| `S-DIRECT-BANNER`      | high       | hardware-verified |
| `S-DIRECT-FIRMWARE`    | medium     | hardware-verified |
| `S-DIRECT-FIND`        | high       | hardware-verified |
| `S-DIRECT-PAIRED`      | medium     | hardware-verified |
| `S-DIRECT-LINGER`      | low        | hardware-verified |
| `S-DIRECT-EXCLUSIVE`   | medium     | hardware-verified |

`test_assumptions.py` fails if this table and `assumptions.py` disagree.

## Roadmap

- Validate on hardware ([HARDWARE_VALIDATION.md](https://github.com/SDNick484/mcp-server-sofabaton/blob/main/HARDWARE_VALIDATION.md))
- Push instead of poll: surface activity changes and presses as MCP resource updates
- Publish to the MCP registry

## License

MIT. See [LICENSE](https://github.com/SDNick484/mcp-server-sofabaton/blob/main/LICENSE).
