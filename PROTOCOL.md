# What this server assumes about Sofabaton hubs, and where each claim comes from

Sofabaton publishes no API documentation. Everything below comes from other people's client
code, their bench notes, or our own observation of sofabaton-x-server. Most of it **hasn't been
checked against a hub by this project yet**; the first real X2 run (2026-10-16, MQTT only) confirmed
the claims marked "(seen)" below and the `hardware-verified` ones in `assumptions.py`, and
disproved one: the X2 doesn't answer device key-list requests. Each claim has an assumption id
(`src/sofabaton_mcp/assumptions.py`), a confidence level and a source. The code cites the id
where it depends on the claim, `doctor` lists the unconfirmed ones, and
[HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md) has the step that confirms each one.

## Sources

| Tag | Source                                                                                                                                                                                  | What it is                                                                                                                       |
| --- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| [S] | [sofabaton-x-server](https://pypi.org/project/sofabaton-x-server/) 0.2.4 and 0.4.0 | 0.2.4 was run here with no hub attached; its OpenAPI document is in `tests/fixtures/`, and some behavior was read from its source. 0.4.0 (2026-12-18) was read from the repository at tag `sofabaton-x-server-v0.4.0` (its committed `openapi.json`, `problems.py`, `routes_hub_data.py`, `CHANGELOG.md`), not run |
| [M] | [m3tac0de/home-assistant-sofabaton-x1s](https://github.com/m3tac0de/home-assistant-sofabaton-x1s), `docs/protocol/live-hub-testing.md` (checked at c33d4dc, 2026-10-05)               | The sofabaton-x author's bench notes against real X1S and X2 hubs. **Measured**                                                 |
| [Y] | [yomonpet/ha-sofabaton-hub](https://github.com/yomonpet/ha-sofabaton-hub) (e57ffcb, 2026-08-20)                                                                                         | A Home Assistant integration for the X2 over MQTT. [M] calls it the official one; that isn't confirmed on sofabaton.com        |
| [L] | [sofabaton-x](https://pypi.org/project/sofabaton-x/) 0.2.5 source (`x1_proxy.py`, `transport_bridge.py`, `protocol_const.py`)                                                       | The library behind [S] and [M]: how it frames, sends `CALL_ME` and finds the remote                                             |
| [H] | [RepairGuyDK/com.repairguydk.sofabatonx2](https://github.com/RepairGuyDK/com.repairguydk.sofabatonx2) (c328b6b, 2026-08-30)                                                              | A Homey app for the X2 over MQTT                                                                                                 |

**Confidence:**
- **high**: measured on a real hub by [M], or recorded from the real server [S].
- **medium**: one or two independent client implementations agree, but nobody published a
  measurement.
- **low**: our own choice or guess. The simulator implements it; nothing confirms it.

## Which model can do what

| Feature                                        | X1 / X1S (server)        | X2 (server)     | X2 (server + MQTT)   | X2 (MQTT only)   |
| ---------------------------------------------- | ------------------------ | --------------- | -------------------- | ---------------- |
| List activities, devices, commands             | yes                      | yes             | yes                  | yes              |
| Start / power off an activity, with confirmation | yes                    | yes             | yes                  | yes              |
| Remote buttons, macros, favorites                | yes                  | yes             | yes                  | yes ¹            |
| A device's own commands                          | yes                  | yes             | yes (not while the app is open) | no ³ |
| Find the remote                                | yes                      | yes             | yes (not while the app is open) | with `SOFABATON_HUB_IP` ² |
| Model, firmware, MAC                           | yes                      | yes             | yes                  | model once it answers; firmware number with `SOFABATON_HUB_IP`, after a `find_remote` (`S-DIRECT-FIRMWARE`) |
| Wifi Device presses (`get_recent_presses`)     | yes (HTTP callback)      | yes             | yes                  | yes (`<MAC>/up`) |
| Live activity state (pushed early in the macro) | no                      | no              | yes                  | yes              |
| Control while the Sofabaton app is open        | no                       | no              | yes (falls back to MQTT) | yes          |

¹ Over MQTT, hard buttons go through an activity (`activity/<MAC>/keys_control`).
² None of the topics in the sources makes the remote beep. With `SOFABATON_HUB_IP`, it goes over
the hub's own TCP protocol instead (below), while the app is closed.
³ The X2 doesn't answer `device/<MAC>/keys_request` (`S-MQTT-DEVICE-KEYS`, seen on hardware), so there
are no key ids to send with `device/<MAC>/keys_control`. An activity's own commands still work.

`S-X1-NO-MQTT` (high): only the X2 has MQTT. sofabaton-x-server reaches all three models over the
proxy protocol, which is why the X1 and X1S are fully supported through it.

The same claim read the other way is how an MQTT-only setup knows its model: MQTT never names it, but
a live message on one of the hub's own topics (they all carry its MAC) can only come from an X2. Being
connected to the broker proves nothing, since a broker accepts us with a wrong MAC or no hub at all.
A model reported by sofabaton-x-server or by the hub's own banner always wins over this inference.

## sofabaton-x-server (any model)

| Id             | Claim                                                                                                                                                                                                                                                                       | Source                                                                                     | Confidence |
| -------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ | ---------- |
| `S-REST-API`   | Versions 0.2.4 and 0.4.0 serve the routes and fields we use under `/api/v1` (0.3.0 and 0.4.0 only add fields and routes) | [S] OpenAPI recorded from a running 0.2.4, and the one committed upstream at the 0.4.0 tag (identical to what a running 0.4.0 with an X2 attached served on 2026-12-22, when every route we use was also seen working); `test_openapi_contract.py` checks every route and field against both | high |
| `S-REST-MODES` | `observe` (the app holds the proxy) refuses commands with 409. With no hub session, catalog reads and `send`/`start`/`stop` get 503 (`send` and `start`/`stop` look the id up first, and `find-remote` gets 409). Bodies are RFC 9457 problems with `mode`. From 0.4.0, a hub that is connected but has not named its model on this connection answers the same reads 503 too: status 503, `type` `hub_not_connected`, `title` "Hub is not connected", `mode` `disconnected`, all as for an offline hub; only `detail` differs (`cannot run '<what>': the hub has not identified its model on this connection, so nothing is sent to it (a guessed model corrupts reads and writes); check that it is powered and reachable, then retry`). We tell the two apart by that text alone, so it is prose, not a contract | [S] 503 observed on 0.2.4; the per-route mapping was read from its `routes_hub_data.py`; the not-identified body was read from 0.4.0 `problems.py` lines 194-195 (`problem_for`, `HubNotConnectedError` to 503) with the `detail` from [L] 0.2.9 `aio.py` `_ensure_hub_identified` (raises `HubNotIdentifiedError`, a `HubNotConnectedError`); the observe-mode 409 for `send` was seen on 0.4.0 with an X2 on 2026-12-22 (`type` `send_refused`, `mode` `observe`); no 503 with a hub attached, and the not-identified 503, not observed | medium |
| `S-REST-START` | A start/stop is confirmed when `GET /activity` shows it, within 30 s                                                                                                                                                                                                      | [S] route semantics; 30 s is our timeout. Seen on 0.4.0 with an X2 on 2026-12-22: a start and a power-off each confirmed in under 5 s | low        |
| `S-REST-MATTER` | On an X2 that a Matter controller has linked, 0.3.0 and later list the hub's own Matter device (id 51) with `device_class` `matter`. No activity can use it. We list it, marked, and send to it like any device | [S] 0.3.0 changelog; [L] 0.2.9 `protocol_const.py` (`DEVICE_CLASS_MATTER`, `MATTER_DEVICE_ID`) and `activity_sync.py`; not seen on a hub | medium |

## X2 MQTT

The X2 keeps a client connection to the broker set in the Sofabaton app (Me → Connect to Home
Assistant). `<MAC>` is the hub's MAC as 12 hex digits with no separators.

### What the hub publishes (we subscribe)

| Topic                                 | Payload                                       | Meaning                                                                       | Id               | Confidence |
| ------------------------------------- | --------------------------------------------- | ----------------------------------------------------------------------------- | ---------------- | ---------- |
| `<MAC>/up`                            | `{"device_id": 3, "key_id": 1}`               | A key bound to an MQTT Wifi Device was pressed. QoS 0, never retained        | `S-MQTT-UP`      | high [M] (seen) |
| `activity/<MAC>/activity_control_up`  | `{"activity_id": 101, "state": "on"}`         | Every activity change, including ours, *early* in the power macro. `255` means all off (seen: also after we stop one) | `S-MQTT-STATE` | high [M][Y] (seen) |
| `activity/<MAC>/list`                 | `{"data": [{"activity_id", "activity_name", "state"}]}` | Reply to `list_request`                                            | `S-MQTT-LISTS`   | medium [Y][H] |
| `activity/<MAC>/keys_list`            | `{"data": [{"key_id", "key_name"}]}`          | Reply to `keys_request`                                                       | `S-MQTT-LISTS`   | medium     |
| `activity/<MAC>/macro_keys_list`      | `{"data": [{"key_id", "key_name"}]}`          | Reply to `macro_keys_request`                                                 | `S-MQTT-LISTS`   | medium     |
| `activity/<MAC>/favorites_keys_list`  | `{"data": [{"key_id", "key_name", "device_id"}]}` | Reply to `favorites_keys_request`                                         | `S-MQTT-LISTS`   | medium     |
| `device/<MAC>/list`                   | `{"data": [{"device_id", "device_name"}]}`    | Reply to `device/<MAC>/list_request`                                          | `S-MQTT-LISTS`   | medium     |
| `device/<MAC>/keys_list`              | (never sent: the X2 doesn't answer)           | Would be the reply to `device/<MAC>/keys_request`                             | `S-MQTT-DEVICE-KEYS` | high (seen) |

Retained messages are dropped. A retained `activity_control_up` describes some past moment, not
now (the same rule sofabaton-x applies).

### What we publish

| Topic                                     | Payload                                              | Does                                       | Id                | Confidence   |
| ----------------------------------------- | ---------------------------------------------------- | ------------------------------------------ | ----------------- | ------------ |
| `activity/<MAC>/activity_control_down`    | `{"data": {"activity_id": 101, "state": "on"}}`      | Start (`on`) or stop (`off`) an activity   | `S-MQTT-CONTROL`  | medium [Y] (seen) |
| `activity/<MAC>/keys_control`             | `{"data": {"activity_id": 101, "key_id": 182}}`      | A hard button through an activity (`key_id` = the ButtonName code; VOL_UP = 182) | `S-MQTT-KEYS` | medium [Y] (seen) |
| `activity/<MAC>/macro_keys_control`       | `{"data": {"activity_id": 101, "key_id": 40}}`       | Run a macro                                | `S-MQTT-MACRO`    | medium [Y] (seen) |
| `activity/<MAC>/favorites_keys_control`   | `{"data": {"activity_id": <device id>, "key_id": 9}}` | A favorite. The *device* id goes in `activity_id` ("Due to firmware design issue") | `S-MQTT-FAVORITE` | low [Y] only (seen) |
| `device/<MAC>/keys_control`               | `{"data": {"device_id": 1, "key_id": 7}}`            | A device's own command                     | `S-MQTT-DEVICE`   | high [M][H]  |
| `activity/<MAC>/list_request`             | `{"data": "activity_list"}`                          | Ask for the activity list                  | `S-MQTT-LISTS`    | medium       |
| `activity/<MAC>/{keys,macro_keys,favorites_keys}_request` | `{"data": {"activity_id": 101}}`    | Ask for an activity's keys, macros or favorites | `S-MQTT-LISTS` | medium    |
| `device/<MAC>/list_request`               | `{"data": "device_list"}`                            | Ask for the device list                    | `S-MQTT-LISTS`    | medium       |
| `device/<MAC>/keys_request`               | `{"data": {"device_id": 1}}`                         | Ask for a device's commands. **Never answered** on the owner's X2, so not sent | `S-MQTT-DEVICE-KEYS` | high (seen) |

### Behavior

| Id                     | Claim                                                                                                                                                         | Source                                                                    | Confidence |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------- | ---------- |
| `S-MQTT-MAC-CASE`      | The MAC is UPPERCASE in every topic                                                                                                                            | [M] measured for `<MAC>/up` and `device/<MAC>/keys_control`; `activity/` inferred | medium |
| `S-MQTT-SERIAL`        | The hub handles one request at a time, so we send them one by one, 200 ms apart                                                                               | [Y] and [H] both do this ("the hub is single-threaded"). Seen: a burst of unanswered requests wedged its request handling until a power cycle | medium     |
| `S-MQTT-REPLY-TIMEOUT` | A list request is answered within 5 s                                                                                                                         | none: our timeout                                                         | low        |
| `S-MQTT-SETTLE`        | After an announced activity change, the macro finishes within `SOFABATON_MQTT_SETTLE_S` (6 s). Presses over MQTT wait until then                             | none. [M] notes mid-macro commands can interrupt it, and there's no completion signal. Seen: ~5 s for Watch TV | low |
| `S-MQTT-DEVICE-KEYS`   | The X2 does **not** answer `device/<MAC>/keys_request`, so a device's own commands can't be listed or sent over MQTT                 | seen on hardware 2026-10-16: no reply for any of six devices; [Y] disables its device features | high (seen) |
| `S-MQTT-IDS`           | Nothing says MQTT ids equal sofabaton-x-server's, so ids never cross transports: names are resolved per path                                                  | none: a design choice that avoids depending on it                         | low        |

## Direct: the hub's own TCP protocol (find_remote only, X2, no server)

This is the protocol the Sofabaton app speaks and sofabaton-x proxies. We use the least of it
that makes the remote beep, in one short session per call (`direct.py`), and nothing else: the
same protocol also edits and erases the hub. Every frame is `A5 5A <opcode hi> <opcode lo>
<payload> <sum8>`, the opcode's high byte is the payload length, and `sum8` is the low byte of
the sum of the bytes before it ([M] `frame-format.md`).

| Step | Frame | Notes | Id | Confidence |
| ---- | ----- | ----- | -- | ---------- |
| UDP to hub:8102 | `CALL_ME` `0x0CC3`: 6 zero bytes, our IPv4, our TCP port | Repeated every 2 s until the hub connects back to that port over TCP | `S-DIRECT-CALL-ME` | high (seen) |
| TCP | `REQ_BANNER` `0x0001` | Answered with a banner: `0x1502` X2, `0x1D02` X1S, `0x1A02` X1; payload starts with the MAC (never logged) | `S-DIRECT-BANNER` | high (seen on X2) |
| (same banner) | payload offset 12, one byte: the firmware number | Read only from a payload of 15 bytes or more, as [L] 0.2.9 does (`record_banner_payload`). A comment in [L]'s `hub_versions.py` says "byte 6" for the same value. Offset 12 gave 9 on an X2 whose app showed firmware 9 (2026-12-22) | `S-DIRECT-FIRMWARE` | medium |
| TCP | `X2_REMOTE_LIST` `0x012E` `00` | Read-only: the hub answers with the rows it has stored for its paired devices (layout below), without polling the remotes. Payload `01` polls them (about 3 s) and is never sent | `S-DIRECT-PAIRED` | medium (not seen) |
| TCP | `FIND_REMOTE_X2` `0x0323` + 3 bytes | The three bytes are a bit field: byte 2 holds the remotes (`08` remote 1, `10`, `20`, `40`, `80` remotes 2 to 5), OR-ed over every remote row of the list. `00 00 08` (remote 1, what was recorded) when the list names no remote or isn't read in 2 s. The remote beeps. **No reply**, so it can't be confirmed | `S-DIRECT-FIND` (`00 00 08`), `S-DIRECT-PAIRED` (the rest) | high (seen) for `00 00 08`; medium for the rest |
| TCP | (hang up after 1 s) | Our choice; the probe that worked held ~4 s. Seen to be enough on an X2, firmware 9, on 2026-12-22 | `S-DIRECT-LINGER` | low |

`S-DIRECT-PAIRED` (medium; seen on a real X2 on 2026-12-22 with one remote, in slot 1: the request was
answered, the rows decoded to that remote, and it beeped. A second remote, a repeater, an RF device and the two
status frames have not been seen): the list's rows are family `0x2F` frames
(opcode `0x332F`, 51 bytes on the bench of [L] 0.2.9, `remote_sync_frames.py`). Offsets into the payload, the
checksum stripped: `[0]` row number (from 1), `[1]` row count (the last row has `[0] == [1]`), `[4]` a remote's
bit (`[3]` a repeater's, `[2]` a single-button RF device's; which one is set depends on `[12]`), `[12]` the row
type (0 remote, 1 repeater, 2 single-button RF), `[21:]` the name. Only these offsets are read; the remote's own
MAC (`[15:21]`) is never read, logged or returned. A row shorter than 21 bytes, or numbered 0 or past its count,
is skipped. A family-`0x03` status frame with first byte `0x07` means nothing is paired, and `0x11` that the hub is
updating a remote; both end the read. Only a row of type 0 whose bit is exactly one of the five remote bits adds
to the target: repeaters and RF devices add nothing, and an odd bit is not guessed at (the library ORs any remote
row's bit). The list is read for every find, since a session lasts one call; the read waits at most 2 s, and
whatever it yields, the find frame is still sent, with `00 00 08` as the last resort.

Nothing else is sent: `direct.py` keeps `ALLOWED_OPCODES` (`CALL_ME`, `REQ_BANNER`, `X2_REMOTE_LIST`,
`FIND_REMOTE_X2`), and `send_frame()` refuses any other opcode.

`S-DIRECT-EXCLUSIVE` (medium): the hub serves one client, and ignores `CALL_ME` while
the app or a proxy holds it, so a direct session can't disturb the app; it just times out. [M]
says the hub stops advertising while the app is connected, and [L] sends `CALL_ME` only while
it isn't connected. Seen on 2026-12-22: with sofabaton-x-server holding the hub and the app connected
through its proxy, a direct session timed out after 10 s and neither was disturbed. The app connected to
the hub on its own (no proxy) has not been tried.

The X1/X1S use `FIND_REMOTE` `0x0023` with no payload ([M]). We don't send it: nothing here has
been tried on those models, and they reach the remote through sofabaton-x-server anyway.

## What isn't known (and how the code copes)

- **Whether MQTT ids match REST ids.** Probably they do: both are the hub's own ids. But
  nothing confirms it, so the hybrid client resolves names separately on each path, and the
  tests give the two transports deliberately different id spaces (`mqtt_id_offset=1000`).
- **When a macro finishes, over MQTT.** The X2 announces the change at the start. The server
  path polls until the hub reports it; the MQTT path holds presses off for a settle window
  instead, and `get_status` shows `transition` while it runs.
- **Lowercase MACs.** If the X2 doesn't answer on uppercase topics, `doctor` retries in
  lowercase and tells you which one worked.
- **Discovery.** Hubs advertise `_x1hub._udp.local.` (X1, X1S) and `_sofabaton_hub._udp.local.`
  (X2), per sofabaton-x-server's docs in [M]'s repo. This server doesn't browse mDNS: the server
  path gets the MAC from sofabaton-x-server, and the MQTT-only path needs `SOFABATON_MQTT_MAC`.
