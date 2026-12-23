# Hardware validation (Sofabaton)

This is the checklist for a session with a real hub. Much of it has now run on one X2: steps 6 to 8
over MQTT (2026-10-16), the first rows of step 8a (2026-10-27), and steps 1 to 5 and the rest of 8a
(2026-12-22, against sofabaton-x-server 0.4.0). Steps 9 to 11, a 0.2.x server with a hub, and an
X1 or X1S have not been run. "Which step confirms what" at the end says what is still verified
against the simulator only. The steps are ordered so each one depends only
on the ones before it. Each step names the assumptions it confirms (ids from
`src/sofabaton_mcp/assumptions.py`; the evidence behind each is in [PROTOCOL.md](PROTOCOL.md)).

Plan on about 45 minutes for an X2 with MQTT. Steps 1 to 5 and 10 are all an X1 or X1S needs.

## Before you start

You'll need:
- sofabaton-x-server 0.2.x or 0.4.x running, with your hub added and **claimed** (an admin account set up)
- for the X2 steps: the MQTT broker the X2 is linked to (Sofabaton app: Me → Connect to Home
  Assistant), with a username and password if it needs them
- the TV and receiver in view, so you can see what each command does

Install on any machine on the LAN (the LXC is fine) and run the tests first:

```sh
git clone https://github.com/SDNick484/mcp-server-sofabaton.git && cd mcp-server-sofabaton
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest -q          # expect: all passed
export SOFABATON_URL=http://<server>:8480
```

**Recording a result.** When a step confirms an assumption, set its `status` to
`"hardware-verified"` in `assumptions.py`. When it contradicts one, set
`"hardware-contradicted"`, put what you saw in `note`, and keep the output. Commit both.
`doctor` stops listing an assumption once it's verified.

**Tool calls** use `mcp-server-sofabaton call <tool> key=value ...`. It runs the tool through
the same MCP layer the model uses, so the arguments are validated the same way. Add `--dry-run`
to see what would be sent without sending it. `call tools` lists the tools.

---

## 1. The server and the hub's identity

```sh
mcp-server-sofabaton doctor
```

Expected (your names, firmware and MAC will differ):

```
OK   config
OK   server    sofabaton-x-server 0.4.0 at http://x.x.x.70:8480
OK   hub       hub <id>: session up, mode control
OK   identity  X2 '<hub name>', firmware <n>, MAC xxxxxxxx<last 4>
OK   catalog   <n> activities, <n> devices over REST
...
All checks passed.
```

- A `WARN ... unclaimed` line means the server still has no admin account. Claim it before
  going on.
- A `WARN Built against sofabaton-x-server 0.2.x and 0.4.x` line means the version differs. Run
  `pytest tests/test_openapi_contract.py` against a fresh recording of its schema (see that
  file's docstring).

Then record what the server returns:

```sh
mcp-server-sofabaton doctor --dump captures/
cp captures/sofabaton.json tests/fixtures/recorded/home.json
pytest -q tests/test_recorded.py      # expect: passed (the replay of your hub's real payloads)
```

Read `home.json` before committing it. It has your hub, activity and device names. The MAC and
IP addresses are redacted.

Confirms: **S-REST-API** (the server half; if `test_recorded` passes).

**Observed 2026-12-22** (an X2 on firmware 9, sofabaton-x-server 0.4.0 started on a laptop on the hub's LAN for the run, no MQTT configured, the owner in the room):
- `doctor`: `OK server sofabaton-x-server 0.4.0`, `session up, mode control`, `X2 'X2 HUB', firmware 9`,
  `5 activities, 6 devices over REST`, no version warning, `All checks passed.`
- The running server's `/api/v1/openapi.json` was identical to `tests/fixtures/sofabaton-x-server-0.4.0.openapi.json`.
- `doctor --dump`, copied to `tests/fixtures/recorded/home.json`: `pytest -q tests/test_recorded.py`, 4 passed.
- **S-REST-API: verified.** Not run: a 0.2.x server with a hub attached.

## 2. The names the model will use

```sh
mcp-server-sofabaton check
```

Expected: `Hub: <name> (X2)`, `Commands go via: server`, then your activities and devices.
These are the exact names to use below. Note one activity that drives the TV (call it
`$ACT`), a device with a command you can see work, such as a receiver input (`$DEV`, `$CMD`),
and a macro and a favorite from `call list_commands target="$ACT"`.

```sh
ACT="Watch Shield"; DEV="Onkyo Receiver"; CMD="Input HDMI 2"     # yours here
```

**Observed 2026-12-22** (same run as step 1): `check` printed `Hub: X2 HUB (X2)`, `Commands go via: server`,
the running activity, 5 activities and 6 devices. `list_commands` on a device listed its 57 commands; on the
activity that was running (one with no macros or favorites) it listed none. No macro or favorite was
picked, so none was sent in step 4.

## 3. Dry run

```sh
mcp-server-sofabaton call --dry-run start_activity activity="$ACT"
```

Expected: `"outcome": "dry_run"`, and `sent` shows the exact `POST .../activities/<id>/start`
that would go out. Nothing happens on the TV.

**Observed 2026-12-22** (same run): `"outcome": "dry_run"`, `"via": "server"`, and `sent` showed the one
`POST .../activities/101/start`. Nothing happened in the room. Note that the hub id in that path is the
hub's MAC, written out in full: the server uses it as the id, and tool results don't redact it.

## 4. Start, press and stop through the server

```sh
time mcp-server-sofabaton call start_activity activity="$ACT"
```

Expected: the TV and devices power on; the call returns `"outcome": "done", "via": "server"`
only after the hub reports the activity running. Note the time: it must be under 30 s.

```sh
mcp-server-sofabaton call press_button button=VOL_UP repeat=2
mcp-server-sofabaton call send_command command="$CMD" target="$DEV"
mcp-server-sofabaton call find_remote          # the remote beeps
mcp-server-sofabaton call power_off
```

Expected: volume up twice, the input changes, the remote beeps, everything turns off. Each
returns `"outcome": "done"`.

Confirms: **S-REST-START** (if the time was under 30 s and `done` came after the TV was on).

**Observed 2026-12-22** (same run; another activity was running when it began). The owner watched each one:
- `start_activity`: `done`, `via: server`, after 4.8 s. The TV and receiver switched to the new activity.
- `press_button button=VOL_UP repeat=2`, 19 s after the start: `done`; the volume went up two steps.
- `send_command` with the receiver's `Mute`, twice, 7 s apart: `done` both times; it muted, then unmuted.
- `find_remote` through the server: `done`; the remote beeped.
- `power_off`: `done` after 4.7 s; everything turned off.
- **S-REST-START: verified.** Not timed: whether the devices were fully on at the moment `done` came back
  (they were by the volume press). Not run: a macro and a favorite through the server.

## 5. When the Sofabaton app is open (server only)

Open the Sofabaton app on a phone, so it connects to the hub through sofabaton-x-server's
proxy. Then, **without** MQTT configured:

```sh
mcp-server-sofabaton call get_status | grep -E '"mode"|limitations' -A2
mcp-server-sofabaton call press_button button=VOL_UP
```

Expected: `"mode": "observe"`. The limitations say commands are refused until the app is
closed, and on an X2 that MQTT would keep it controllable. The press fails with `... close the
app on every phone and tablet`.

Close the app and check that `doctor` shows `mode control` again.

Confirms: **S-REST-MODES** (the 409 in observe mode). If the press fails some other way,
capture `call get_status` and the error.

**Observed 2026-12-22** (same run; the Sofabaton app opened on a phone and connected through the server's proxy):
- `get_status`: `"mode": "observe"`, `app_connected: true`, capabilities reduced to `catalog`, `presses`,
  `hub_info`, and the two limitations as expected.
- `press_button button=VOL_UP`: refused with `... (observe mode), so commands are refused; close the app on
  every phone and tablet ...`. This server refuses it before asking, so no request reached the server.
- One `POST .../send` made by hand, to see the server's own answer: `409`, `type` `send_refused`, `detail`
  `the proxy does not own the hub right now`, `mode` `observe`.
- The owner read the hub's firmware in the app: 9 (with 10 offered as an update).
- App closed: `doctor` showed `mode control` again.
- **S-REST-MODES: still simulator-only, partly seen.** The observe-mode 409 for `send` holds. Not seen: the
  409 for start, stop and find-remote, any 503 (the hub would have to be unplugged), and the not-identified 503.

---

The steps below need an **X2**. For an X1 or X1S, skip to step 10.

## 6. MQTT: login, the MAC in topics, the list replies

```sh
export SOFABATON_MQTT_URL=mqtt://<user>:<password>@<broker>:1883
mcp-server-sofabaton doctor
```

Expected, in addition to step 1:

```
OK   mqtt      broker x.x.x.<n>:1883: logged in
OK   x2        answered over MQTT: <n> activities, running: nothing
```

What a failure means:
- `FAIL mqtt ... login rejected`: wrong user or password in `SOFABATON_MQTT_URL`.
- `FAIL x2 ... answered on the *lowercase*-MAC topics`: **S-MQTT-MAC-CASE is contradicted**.
  Record it. Every topic in `protocol.py` would then need the lowercase MAC.
- `FAIL x2 no reply to activity/<MAC>/list_request`: the X2 isn't linked to this broker, or
  it doesn't answer list requests. Run step 7 to see whether it publishes anything at all.
- `WARN The X2 didn't answer activity/<MAC>/macro_keys_request` (or another list): that list
  shape is unconfirmed. Note which one.
- `WARN The X2 answered device/<MAC>/keys_request`: good news. Your X2 lists a device's own
  commands, which the owner's doesn't (S-MQTT-DEVICE-KEYS). Report it with the dump.

Record the MQTT side too, and compare the ids:

```sh
mcp-server-sofabaton doctor --dump captures/
cp captures/sofabaton.json tests/fixtures/recorded/home.json
pytest -q tests/test_recorded.py
python -c "
import json; d = json.load(open('captures/sofabaton.json'))
rest = {a['name']: a['activity_id'] for a in d['server']['activities']}
mqtt = {n: i for i, n, _ in d['mqtt']['activities']}
print('REST:', rest); print('MQTT:', mqtt); print('same ids:', rest == mqtt)"
```

Confirms: **S-MQTT-MAC-CASE**, **S-MQTT-LISTS** (if `test_recorded` passes with no
warnings), **S-MQTT-REPLY-TIMEOUT** (doctor waits 5 s per reply), **S-MQTT-SERIAL** (doctor's
list requests go one after another, 200 ms apart). **S-MQTT-IDS**: write down `same ids`. The
code doesn't depend on the answer, but it tells us whether a later simplification is safe.

## 7. What the X2 publishes on its own

```sh
mcp-server-sofabaton doctor --listen 60
```

During the 60 seconds:
1. Start `$ACT` **from the physical remote**. Watch when the line appears compared to when the
   TV finishes powering on, and write down roughly how many seconds the macro took.
2. Press **OFF** on the remote.
3. If a key is bound to an MQTT Wifi Device, press it. (To set one up in the Sofabaton app:
   add a "Wifi Device" of type MQTT and bind it to a key.)

Expected, under `Heard on the broker:`:

```
activity/xxxxxxxx<last 4>/activity_control_up: b'{"activity_id":101,"state":"on"}'
activity/xxxxxxxx<last 4>/activity_control_up: b'{"activity_id":255,"state":"off"}'
xxxxxxxx<last 4>/up: b'{"device_id":<n>,"key_id":<n>}'
```

Lines marked `(retained)` are expected for `activity_control_up`; the server ignores them.

Confirms: **S-MQTT-STATE** (the shape, `255` for OFF, and that it arrives *early*: before the
TV finishes), **S-MQTT-UP**. Keep the whole output either way. Paste it into the
`note` of anything it contradicts.

## 8. Control over MQTT only (no server)

```sh
SBX_URL=$SOFABATON_URL; export SOFABATON_URL=none
export SOFABATON_MQTT_MAC=<the X2's MAC>           # from your router, or `doctor` in step 1 (last 4 shown)
mcp-server-sofabaton call get_status | grep -E '"via"|"model"'     # "mqtt", "X2"
```

Then, one at a time, watching the TV:

| Command                                                                                    | Expected                                                          | Confirms          |
| ------------------------------------------------------------------------------------------ | ----------------------------------------------------------------- | ----------------- |
| `mcp-server-sofabaton call start_activity activity="$ACT"`                                  | Everything powers on; `"via": "mqtt"`                             | S-MQTT-CONTROL    |
| (after the TV is fully on) `mcp-server-sofabaton call press_button button=VOL_UP repeat=2`  | Volume up twice                                                   | S-MQTT-KEYS       |
| `mcp-server-sofabaton call send_command command="<a macro from step 2>"`                    | The macro runs                                                    | S-MQTT-MACRO      |
| `mcp-server-sofabaton call send_command command="<a favorite from step 2>"`                 | The favorite opens (e.g. the app or channel)                      | S-MQTT-FAVORITE   |
| `mcp-server-sofabaton call send_command command="$CMD" target="$DEV"`                       | Refused at once: `doesn't list a device's own commands`          | S-MQTT-DEVICE-KEYS |
| `mcp-server-sofabaton call find_remote`                                                    | Refused: `find_remote needs sofabaton-x-server or SOFABATON_HUB_IP` (with it set: step 8a) | (expected) |
| `mcp-server-sofabaton call power_off`                                                      | Everything turns off                                              | S-MQTT-CONTROL    |

Each `call` is a separate process, and the settle window (presses held off for 6 s after an
activity change over MQTT) lives in the server's memory, so you won't see it refuse anything
here. The tests cover the guard itself. In step 11, with `SOFABATON_URL=none` (the window only
applies on the MQTT path), ask Claude to start an activity and turn
the volume up in one breath, and the second call should be refused with `power macro may still
be running ... Try again in Ns`.

**S-MQTT-SETTLE:** compare the macro time you noted in step 7 with 6 s. If the macro takes
longer, set `SOFABATON_MQTT_SETTLE_S` to it (plus a second) and write the number in the note.
If presses sent during the macro interrupted it, the guard is doing its job.

## 8a. Find the remote directly (X2, no server)

Still with `SOFABATON_URL=none`. The direct session needs the hub to itself, so stop
sofabaton-x-server if it runs anywhere (it also listens on TCP 8200) and close the Sofabaton
app on every phone and tablet.

```sh
export SOFABATON_HUB_IP=<the X2's IP>            # your router's client list
mcp-server-sofabaton doctor                      # expect: OK direct  X2 connected back in 0.xxs ... (firmware <n>); it would address remote 1, from the hub's paired list
mcp-server-sofabaton call find_remote -v         # the remote beeps; "via": "direct"; "sent" ends with the target and where it came from
```

`doctor` opens the session, reads the banner and the paired-remote list (a read-only request that
doesn't poll the remotes) but sends no find-remote frame, so the remote stays quiet. If it says the hub didn't connect back and the app is closed, check that the hub can
reach this machine on TCP 8200 (firewall; a container needs host networking). If something else
uses 8200, set `SOFABATON_DIRECT_PORT`.

| Check                                                                                         | Expected                                       | Confirms             |
| --------------------------------------------------------------------------------------------- | ---------------------------------------------- | -------------------- |
| `doctor`                                                                                      | `OK direct`, `X2`, a connect time under a second | S-DIRECT-CALL-ME, S-DIRECT-BANNER |
| `doctor`'s firmware number (below)                                                            | The same as the Sofabaton app shows            | S-DIRECT-FIRMWARE    |
| `call find_remote`                                                                            | The remote beeps; the result says it's unconfirmed | S-DIRECT-FIND, S-DIRECT-LINGER |
| `doctor`, then `call find_remote -v` (one remote paired)                                      | `doctor` says `would address remote N, from the hub's paired list`; `sent` ends `03 23 00 00 <bit>` with the same remote, and that remote beeps (a fallback line, `remote 1 only: the fixed fallback, ...`, instead means the list gave no remote: send back the output) | S-DIRECT-PAIRED |
| Optional, with a second remote paired: `doctor`, then `call find_remote -v`                   | `would address remotes 1, 2, from the hub's paired list`; `sent` ends `03 23 00 00 18` (or the bits of whichever slots they hold) and both remotes beep | S-DIRECT-PAIRED |
| `call get_status` right after                                                                 | `"mqtt": {"connected": true, ...}`             | S-DIRECT-FIND (the MQTT link survives) |
| Open the Sofabaton app, leave it open, then `call find_remote`                               | Refused after ~10 s: `didn't connect back ... close the Sofabaton app`, and the app keeps working | S-DIRECT-EXCLUSIVE |

**S-DIRECT-FIRMWARE:** the number's place in the banner comes from sofabaton-x's code, and a comment
there disagrees with it, so check it against the app:

1. With the Sofabaton app closed on every phone and tablet, run `mcp-server-sofabaton doctor` and note
   `n` in `OK   direct    X2 connected back in 0.xxs and sent its banner (firmware <n>)`.
2. Then open the app and find the hub's firmware version. Compare the two.
3. Record both numbers in the assumption's `note`: `hardware-verified` if they match (say how the app
   writes it, if it isn't a plain number), `hardware-contradicted` if they don't. Close the app again.

**S-DIRECT-PAIRED:** the paired-list request and its rows are from sofabaton-x's code. They have been seen on
one X2 with one remote, in slot 1 (2026-12-22); any other pairing is new. Pair state decides what to expect:

1. With the Sofabaton app closed, run `doctor` and read `would address ...`. If the remote is in slot 1 it
   says `remote 1`; a remote in another slot should say that slot's number, which the app's remote list shows.
2. Run `call find_remote -v`. The last `sent` line's three bytes should be `00 00 08` for remote 1, `00 00 10`
   for remote 2, and so on up to `00 00 80`. The remote that line names beeps. A repeater paired with the hub must
   not change the bytes.
3. If it says `the fixed fallback` although a remote is paired, or `cut short`, or the wrong remote beeps, record
   what `doctor` and `sent` said and the hub's firmware in the assumption's `note`; do not change the rows' layout
   in the code without a capture. `hardware-verified` once the right remote beeps (and, for the optional row, both do);
   `hardware-contradicted` if the list is answered but a remote in a slot other than 1 stays silent.

**S-DIRECT-LINGER:** `find_remote` hangs up 1 s after the frame (the probe that first worked
held on for about 4 s). If `call find_remote` reports success but the remote stays silent while
`find_remote_probe.py` from the same machine makes it beep, the 1 s is too short: note it.

**S-DIRECT-EXCLUSIVE:** what matters is that the app isn't kicked off. If the app loses its
connection, or the remote beeps anyway, record that in the note: it changes the error message
and the warning in the README.

**Observed 2026-12-22** (an X2 on firmware 9 with one remote paired, in slot 1; this repo's command line on a
laptop on the hub's LAN, `SOFABATON_URL=none`, the Sofabaton app closed, the owner in the room):
- `doctor`: `OK direct X2 connected back in 0.17s and sent its banner (firmware 9) ... it would address
  remote 1, from the hub's paired list`. Nothing beeped.
- `call find_remote -v`: connected back in 0.16 s; `sent` ended `TCP FIND_REMOTE_X2 (03 23 00 00 08): remote 1,
  from the hub's paired list`; the whole call took 2.5 s. The owner heard the remote beep, and has one remote.
- Firmware: the app showed 9, the same as `doctor`. **S-DIRECT-FIRMWARE: verified.**
- Later the same day the owner updated the hub to firmware 10 in the app. `doctor` then said `(firmware 10)` and
  again `it would address remote 1, from the hub's paired list`. Read only: no `find_remote` was sent on
  firmware 10, and nothing else in this checklist has been rerun on it.
- **S-DIRECT-PAIRED: verified, for one remote in slot 1.** The list was read and used. Slot 1's bit is also
  the fallback's, so the beep alone would not tell them apart; `sent` naming the paired list does. The rows
  were not logged from the wire. Not run: the optional row with a second remote; a repeater.
- **S-DIRECT-LINGER: verified** (the 1 s was enough, twice).
- **S-DIRECT-EXCLUSIVE: verified, with a proxy holding the hub.** Not done as the row says (the app alone):
  sofabaton-x-server held the hub's session and the app was connected through it. `call find_remote`, with
  `SOFABATON_DIRECT_PORT=8201` because the server had 8200 on the same machine, was refused after 10 s with
  `The hub didn't connect back within 10s ... close the Sofabaton app ...`. The server still reported the hub
  and the app connected, the owner saw the app keep working, and nothing beeped. With the server stopped, the
  same command on 8201 connected back in 0.12 s and sent the frame (the owner was not asked about that beep).

**S-MQTT-FAVORITE** is the least certain (one source, and a firmware quirk). If the favorite
goes to the wrong device or nothing happens, record what did happen.

## 9. The headline X2 feature: control while the app is open

```sh
export SOFABATON_URL=$SBX_URL          # server and MQTT together
```

Open the Sofabaton app on a phone, then:

```sh
mcp-server-sofabaton call get_status | grep -E '"via"|"mode"|limitations' -A2
mcp-server-sofabaton call start_activity activity="$ACT"
mcp-server-sofabaton call power_off
```

Expected: `"mode": "observe"`, `"via": "mqtt"`, a limitation saying commands go over MQTT
meanwhile, and the activity starts and stops with the app still open. Close the app.

This confirms nothing new, but it's the reason MQTT is worth setting up. If it fails here
after step 8 passed, capture `get_status`.

## 10. Wifi Device presses through the server (any model)

Bind a key to a Wifi Device that calls back to sofabaton-x-server (its control panel: the
hub's Wifi Devices page). Press it, then:

```sh
mcp-server-sofabaton call get_recent_presses
```

Expected: the press, with its label and `last_seq`. On an X2 over MQTT only, the same tool
reads the `<MAC>/up` presses from step 7 instead.

## 11. With Claude (optional)

Add the server to Claude Code (see the README) and ask: "What's on the living room TV? Turn it
up a little." The model should call `get_status` first and use `press_button`. If it does
something odd, the tool descriptions are what to fix.

---

## Which step confirms what

| Assumption             | Step   | Confidence before | Can an X2 owner confirm it?                      |
| ---------------------- | ------ | ----------------- | ------------------------------------------------ |
| `S-REST-API`           | 1      | high              | yes (verified 2026-12-22 on 0.4.0)               |
| `S-REST-MODES`         | 5      | medium            | yes (the 409: seen 2026-12-22 for send; the 503 needs the hub unplugged) |
| `S-REST-START`         | 4      | low               | yes (verified 2026-12-22: under 5 s)             |
| `S-REST-MATTER`        | none   | medium            | no: needs an X2 linked to a Matter controller. Stays simulator-only |
| `S-X1-NO-MQTT`         | none   | high              | no: needs an X1 or X1S. Stays simulator-only     |
| `S-MQTT-UP`            | 7      | high              | yes (seen 2026-10-16: a remote button press)     |
| `S-MQTT-STATE`         | 7      | high              | yes (seen 2026-10-16: on, and 255 for off)       |
| `S-MQTT-MAC-CASE`      | 6      | medium            | yes                                              |
| `S-MQTT-CONTROL`       | 8      | medium            | yes (seen 2026-10-16: start and power off)       |
| `S-MQTT-KEYS`          | 8      | medium            | yes (seen 2026-10-16: VOL_UP = 182)            |
| `S-MQTT-MACRO`         | 8      | medium            | yes (seen 2026-10-16: Big Volume Up)             |
| `S-MQTT-FAVORITE`      | 8      | low               | yes (seen 2026-10-16: Netflix and Disney)        |
| `S-MQTT-DEVICE`        | 8      | high              | yes                                              |
| `S-MQTT-LISTS`         | 6      | medium            | yes                                              |
| `S-MQTT-DEVICE-KEYS`   | 6, 8   | high              | yes (seen 2026-10-16: never answered)            |
| `S-MQTT-IDS`           | 6      | low               | yes (record the answer; nothing depends on it)  |
| `S-MQTT-SERIAL`        | 6      | medium            | partly: it shows serial requests work, not that parallel ones fail |
| `S-MQTT-REPLY-TIMEOUT` | 6      | low               | yes                                              |
| `S-MQTT-SETTLE`        | 7, 8   | low               | yes (seen 2026-10-16: ~5 s for Watch TV)         |
| `S-DIRECT-CALL-ME`     | 8a     | high              | yes (seen 2026-10-27: 0.13 s, across subnets)    |
| `S-DIRECT-BANNER`      | 8a     | high              | yes for the X2 (seen 2026-10-27: 0x1502)         |
| `S-DIRECT-FIRMWARE`    | 8a     | medium            | yes (verified 2026-12-22: 9, as in the app)      |
| `S-DIRECT-FIND`        | 8a     | high              | yes (seen 2026-10-27: beeped, no reply)          |
| `S-DIRECT-PAIRED`      | 8a     | medium            | yes (verified 2026-12-22 with one remote; a second is optional)       |
| `S-DIRECT-LINGER`      | 8a     | low               | yes (verified 2026-12-22)                        |
| `S-DIRECT-EXCLUSIVE`   | 8a     | medium            | yes (verified 2026-12-22, with a proxy holding the hub) |

## What to send back if something fails

- The full `doctor` output (it's redacted), and `doctor --json` if you can.
- `captures/sofabaton.json` from `--dump` (review it first; it has your names).
- For MQTT, the `--listen` output from step 7.
- The `call` command you ran and its full output.
