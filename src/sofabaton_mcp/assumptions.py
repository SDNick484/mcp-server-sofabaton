"""Every protocol detail this server relies on that hasn't been checked on a real hub.

Same mechanism as mcp-server-harmony: each assumption has an id that code
cites next to where it depends on it (``# ASSUMPTION S-MQTT-STATE``), tests
cite to document it, HARDWARE_VALIDATION.md cites in the step that confirms
it, and `doctor` prints. tests/test_assumptions.py keeps the README and
HARDWARE_VALIDATION.md in step with this list.

Sources, shortened in ``source``:
  [Y]  yomonpet/ha-sofabaton-hub (control + list topics; called "the official
       Sofabaton Hub integration" by m3tac0de's README, unconfirmed on sofabaton.com)
  [H]  RepairGuyDK/com.repairguydk.sofabatonx2 (Homey app: device topics)
  [M]  m3tac0de/home-assistant-sofabaton-x1s docs/protocol/live-hub-testing.md
       (benches against real X1S/X2 hubs)
  [S]  sofabaton-x-server 0.2.4 (run here with no hub attached) and 0.4.0 (its
       committed OpenAPI document and source at tag sofabaton-x-server-v0.4.0,
       and, on 2026-12-22, a running 0.4.0 with an X2 attached);
       both OpenAPI documents are in tests/fixtures/
  [L]  the sofabaton-x library 0.2.5's source (x1_proxy.py, transport_bridge.py,
       protocol_const.py): how it frames, sends CALL_ME and finds the remote

Confidence:
  high   - measured on a real hub by [M], or recorded from the real server [S]
  medium - one or two independent client implementations agree, no measurement
  low    - our own choice or guess; the simulator implements it, nothing confirms it

To record a hardware result, set ``status`` to "hardware-verified" (or
"hardware-contradicted" with what you saw in ``note``) and commit.
"""

from __future__ import annotations

from .registry import Assumption, by_id
from .registry import contradicted as _contradicted
from .registry import unverified as _unverified

# The record, its statuses and the queries are shared with the sibling servers (registry.py, from
# mcp-server-shared); only this list is about the Sofabaton.
__all__ = ["ASSUMPTIONS", "BY_ID", "Assumption", "contradicted", "unverified"]


# Hardware runs, cited by the notes below.
_HW_2026_10_16 = "2026-10-16, the owner's X2 over MQTT (Home Assistant's Mosquitto) from the service on LXC210"
_HW_2026_10_27 = (
    "2026-10-27, the owner's X2, from a standalone probe (the same frames as direct.py) on a Proxmox LXC in another "
    "subnet than the hub, with the X2's MQTT link and Home Assistant's MQTT integration running"
)

_HW_2026_12_22 = (
    "2026-12-22, the owner's X2 (firmware 9, one remote paired, in slot 1), driven with this repo's command line "
    "(doctor, check, call) from a laptop on the hub's LAN, the owner in the room: first directly (no server), then "
    "through sofabaton-x-server 0.4.0 (library 0.2.9) started on that laptop for the run, without MQTT configured"
)

ASSUMPTIONS: tuple[Assumption, ...] = (
    # --- sofabaton-x-server (any model) -----------------------------------------------------
    Assumption(
        "S-REST-API",
        "sofabaton-x-server 0.2.4 and 0.4.0 serve the routes and response fields we use under /api/v1 (0.3.0 and "
        "0.4.0 only add fields and routes).",
        "[S] OpenAPI document recorded from a running 0.2.4, and the one committed upstream at tag "
        "sofabaton-x-server-v0.4.0 (the same document a running 0.4.0 serves, compared 2026-12-22); "
        "test_openapi_contract.py checks every field we read against both",
        "high",
        status="hardware-verified",
        note=_HW_2026_12_22 + ": doctor found the server, the hub's session, its identity and its catalog (5 "
        "activities, 6 devices), with no version warning. The running server's /api/v1/openapi.json was identical to "
        "the committed 0.4.0 fixture. A doctor --dump capture (tests/fixtures/recorded/home.json) replays through "
        "test_recorded.py. Every route we use answered as the code expects: hubs, status, info, activity, the "
        "catalog and a device's commands, start, stop, send and find-remote. Not covered: a 0.2.x server with a hub "
        "attached, the presses route with a press in it, an X1 or X1S.",
    ),
    Assumption(
        "S-REST-MODES",
        "mode 'observe' (the Sofabaton app holds the proxy) refuses commands with 409; with no hub session, "
        "catalog reads and send/start/stop get 503 (they look the id up first) and find-remote 409; all are "
        "RFC 9457 problem bodies carrying 'mode'. From 0.4.0, a hub that is connected but has not named its model on "
        "this connection also answers those reads 503: same status, type 'hub_not_connected' and mode "
        "'disconnected' as an offline hub, told apart only by a detail saying the hub 'has not identified its model'.",
        "[S] 503 observed on 0.2.4 with no hub attached; the per-route mapping read from its routes_hub_data.py; "
        "observe mode itself not observed. The not-identified 503 read from 0.4.0's problems.py (problem_for, lines "
        "194-195: HubNotConnectedError -> 503, 'hub_not_connected', 'Hub is not connected', mode 'disconnected', "
        "detail str(err)) and sofabaton-x 0.2.9's aio.py (_ensure_hub_identified: the HubNotIdentifiedError text); "
        "never seen on a hub",
        "medium",
        note="Partial, " + _HW_2026_12_22 + ": with the Sofabaton app open on a phone (connected through the "
        "server's proxy), status said mode 'observe' and app_connected true; press_button was refused by this server "
        "before any request, and a hand-made POST to the send route got 409, type 'send_refused', title 'The hub "
        "refused the command', detail 'the proxy does not own the hub right now', mode 'observe'. Closing the app "
        "brought mode 'control' back. Not seen: the 409 for start, stop and find-remote in observe mode, any 503 "
        "(the hub would have to be unplugged), and the not-identified 503. Those keep the status where it is.",
    ),
    Assumption(
        "S-REST-MATTER",
        "On an X2 that a Matter controller has linked, sofabaton-x-server 0.3.0 and later list the hub's own Matter "
        "device (id 51) with device_class 'matter'. No activity can use it. We list it, marked, and send to it like "
        "any device.",
        "[S] 0.3.0 changelog; [L] sofabaton-x 0.2.9 protocol_const.py (DEVICE_CLASS_MATTER = 'matter', "
        "MATTER_DEVICE_ID = 51) and activity_sync.py (it is refused in an activity); never seen on a hub",
        "medium",
    ),
    Assumption(
        "S-REST-START",
        "A start/stop is confirmed when GET /activity shows the change; the power macro finishes within 30 s.",
        "[S] route semantics; 30 s is our timeout",
        "low",
        status="hardware-verified",
        note=_HW_2026_12_22 + ': start_activity "Watch TV" returned done after 4.8 s and power_off after 4.7 s, each '
        "once GET /activity showed the change. The owner saw the TV and receiver come on and later turn off; a "
        "volume press 19 s after the start changed the volume, so the power macro had finished by then. Whether the "
        "devices were fully on at the moment done came back was not timed. One activity, started from another "
        "running activity (Listen to Music), on an X2 only.",
    ),
    Assumption(
        "S-X1-NO-MQTT",
        "Only the X2 has MQTT; the X1 and X1S are reached through sofabaton-x-server only.",
        "[M] README (MQTT is X2-only); [Y] is X2-only",
        "high",
    ),
    # --- X2 MQTT --------------------------------------------------------------------------------
    Assumption(
        "S-MQTT-UP",
        'A key bound to an MQTT Wifi Device publishes {"device_id", "key_id"} to <MAC>/up, QoS 0, never retained.',
        "[M] measured; openHAB forum user report agrees",
        "high",
        status="hardware-verified",
        note=_HW_2026_10_16 + ": a button bound to an MQTT Wifi Device was pressed on the physical remote, and the "
        "owner saw the <MAC>/up message on the broker with mosquitto_sub.",
    ),
    Assumption(
        "S-MQTT-STATE",
        'Every activity change is published to activity/<MAC>/activity_control_up as {"activity_id", "state"} '
        "early in the power macro; activity_id 255 means everything off. This includes changes we request.",
        "[M] measured (incl. 'every transition'); [Y] parses the same shape",
        "high",
        status="hardware-verified",
        note=_HW_2026_10_16 + ': start_activity "Watch TV" got {"activity_id":101,"state":"on"}; power_off (which '
        'asked for 101 off) got {"activity_id":255,"state":"off"}, not 101 off. The X2 also pushed one when Watch TV '
        "was started from the physical remote. When in the macro it arrives wasn't timed.",
    ),
    Assumption(
        "S-MQTT-MAC-CASE",
        "Topics use the hub's MAC as UPPERCASE bare hex (02AB34CD56EF), for activity/ and device/ topics too.",
        "[M] measured for <MAC>/up and device/<MAC>/keys_control; activity/ topics inferred",
        "medium",
        status="hardware-verified",
        note=_HW_2026_10_16 + ": activity/<MAC>/ and device/<MAC>/ list requests were answered on the uppercase "
        "topics (doctor never needed its lowercase probe).",
    ),
    Assumption(
        "S-MQTT-CONTROL",
        'Publishing {"data": {"activity_id", "state": "on"|"off"}} to activity/<MAC>/activity_control_down '
        "starts or stops an activity.",
        "[Y]",
        "medium",
        status="hardware-verified",
        note=_HW_2026_10_16 + ": through the MCP connector, start_activity and power_off on Watch TV (101) each "
        "published this and the family room's devices turned on, then off.",
    ),
    Assumption(
        "S-MQTT-KEYS",
        '{"data": {"activity_id", "key_id"}} to activity/<MAC>/keys_control presses a hard button, with key_id = '
        "the ButtonName code (VOL_UP = 182).",
        "[Y] (its key table matches sofabaton-x's ButtonName codes)",
        "medium",
        status="hardware-verified",
        note=_HW_2026_10_16 + ": press_button VOL_UP repeat=2 on Watch TV published key_id 182 twice and the "
        "receiver's volume went up, twice in a row.",
    ),
    Assumption(
        "S-MQTT-MACRO",
        '{"data": {"activity_id", "key_id"}} to activity/<MAC>/macro_keys_control runs a macro.',
        "[Y]",
        "medium",
        status="hardware-verified",
        note=_HW_2026_10_16 + ': send_command "Big Volume Up" on Watch TV published macro_keys_control with key_id 8, '
        "and the receiver's volume went up by the macro's full amount.",
    ),
    Assumption(
        "S-MQTT-FAVORITE",
        "Favorites go to activity/<MAC>/favorites_keys_control with the *device* id in the activity_id field.",
        "[Y] only ('Due to firmware design issue')",
        "low",
        status="hardware-verified",
        note=_HW_2026_10_16 + ": Watch TV's favorites Netflix (device 1, on the TV) and Disney (device 6, on Home "
        "Assistant) both opened from Claude, with the device id in activity_id; each sent twice, both worked.",
    ),
    Assumption(
        "S-MQTT-DEVICE",
        '{"data": {"device_id", "key_id"}} to device/<MAC>/keys_control sends a device command.',
        "[M] measured ('the hub DOES honor device/<MAC>/keys_control'); [H] uses it",
        "high",
        note="Unused while S-MQTT-DEVICE-KEYS holds: without a device's key list there are no key ids to send.",
    ),
    Assumption(
        "S-MQTT-DEVICE-KEYS",
        "The X2 does NOT answer device/<MAC>/keys_request, so a device's own commands can't be listed or sent "
        "over MQTT (protocol.DEVICE_KEYS_OVER_MQTT = False).",
        "[H] requests them but tolerates 'the hub's occasional non-responses'; [Y] disables its device features",
        "high",
        status="hardware-verified",
        note=_HW_2026_10_16 + ": no reply at all for any of the six devices, on any topic under the MAC "
        "(mosquitto_sub on device/<MAC>/#, activity/<MAC>/# and <MAC>/#, 4 s per request). This disproved what "
        "the code first assumed from [H] (that it answers, then part of S-MQTT-LISTS). A burst of these wedged the "
        "X2's request handling until a power cycle (see S-MQTT-SERIAL), so nothing but doctor's one probe sends it.",
    ),
    Assumption(
        "S-MQTT-LISTS",
        'List requests ({"data": "activity_list"} etc.) are answered on activity/<MAC>/list, keys_list, '
        "macro_keys_list, favorites_keys_list and device/<MAC>/list with the shapes in protocol.py. (A device's "
        "own key list is S-MQTT-DEVICE-KEYS.)",
        "[Y] and [H] agree",
        "medium",
        status="hardware-verified",
        note=_HW_2026_10_16 + ": the activity list (5), the device list (6), and the first activity's keys, macros "
        "and favorites all answered and parsed (doctor --dump).",
    ),
    Assumption(
        "S-MQTT-IDS",
        "Nothing says the X2's MQTT ids equal sofabaton-x-server's; we never carry ids between the two.",
        "none: a design choice that avoids depending on it (hybrid tests use different id spaces)",
        "low",
    ),
    Assumption(
        "S-MQTT-SERIAL",
        "The hub handles one MQTT request at a time; requests are sent one by one, 200 ms apart.",
        "[Y] and [H] both serialize with a small gap ('the hub is single-threaded')",
        "medium",
        note=_HW_2026_10_16 + ": after a burst of a dozen-plus unanswered device/<MAC>/keys_request (a probe script "
        "and an older doctor), the X2 stopped answering every request while still pushing activity_control_up; a "
        "power cycle fixed it. A single unanswered request (doctor's probe) left it answering. Consistent with a "
        "one-at-a-time handler, not proof of it.",
    ),
    Assumption(
        "S-MQTT-REPLY-TIMEOUT",
        "The X2 answers a list request within 5 s.",
        "none: our timeout",
        "low",
        status="hardware-verified",
        note=_HW_2026_10_16 + ": every list request that is answered at all was answered within doctor's 5 s.",
    ),
    Assumption(
        "S-MQTT-SETTLE",
        "After an MQTT-announced activity change, the power macro finishes within SOFABATON_MQTT_SETTLE_S (6 s); "
        "presses over MQTT are held off until then.",
        "none: [M] notes commands sent mid-macro can interrupt it, and has no completion signal over MQTT",
        "low",
        status="hardware-verified",
        note=_HW_2026_10_16 + ": Watch TV's devices were fully on (picture, sound, input) about 5 s after the start, "
        "inside the 6 s window; a VOL_UP sent ~4 s in was refused with 'Try again in 2s', and one after it went "
        "through. Other activities' macros weren't timed.",
    ),
    # --- Direct: the hub's own TCP protocol, for find_remote without a server (X2) ------------------
    Assumption(
        "S-DIRECT-CALL-ME",
        "A CALL_ME frame (0x0CC3: six zero bytes, our IPv4, our TCP port) sent to the hub on UDP 8102 makes it connect "
        "back to that address and port over TCP within seconds.",
        "[M] connection-flow.md; [L] transport_bridge.py repeats it every 2 s until the hub connects",
        "high",
        status="hardware-verified",
        note=_HW_2026_10_27 + ": the X2 connected back 0.13 s after the first CALL_ME, across subnets.",
    ),
    Assumption(
        "S-DIRECT-BANNER",
        "REQ_BANNER (0x0001) is answered with a family-0x02 banner whose opcode names the model: 0x1502 X2, "
        "0x1D02 X1S, 0x1A02 X1. Its payload starts with the hub's MAC.",
        "[M] connection-flow.md (opcodes for all three); the X2's measured",
        "high",
        status="hardware-verified",
        note=_HW_2026_10_27 + ": a 0x1502 banner of 21 bytes, starting with the MAC and ending with the hub's name. "
        "The X1 and X1S opcodes are [M]'s only; we use them just to name the model when refusing.",
    ),
    Assumption(
        "S-DIRECT-FIRMWARE",
        "The banner's payload holds the firmware number in one byte, at offset 12 (after the MAC, a zero, the hardware "
        "code and the 4-byte production date), whenever the payload is at least 15 bytes.",
        "[L] 0.2.9 x1_proxy.record_banner_payload reads payload[12]; a comment in its hub_versions.py says 'byte 6' "
        "for the same value",
        "medium",
        status="hardware-verified",
        note=_HW_2026_12_22 + ": doctor read firmware 9 from the banner of a direct session, and the Sofabaton app "
        "showed firmware 9 for the hub (read by the owner; the app offered 10 as an update). sofabaton-x-server 0.4.0 "
        "reported 9 too, but it reads the same byte with the same library, so only the app is a second source. One "
        "X2 and one value; a number above 255 or another model's banner was not seen. Used only to report a version "
        "(doctor, and firmware_version in get_status after a find_remote). Later the same day the owner updated the "
        "hub to firmware 10 in the app, and doctor then read 10 from the banner: a second value that matches.",
    ),
    Assumption(
        "S-DIRECT-FIND",
        "On an X2, FIND_REMOTE_X2 (0x0323, three bytes) after the banner makes the addressed remotes beep. The hub "
        "sends no reply, so nothing confirms it but the sound.",
        "[M] opcodes.md; [L] x1_proxy.find_remote (sends it and waits for nothing)",
        "high",
        status="hardware-verified",
        note=_HW_2026_10_27 + ": the fixed payload 00 00 08 (remote 1) made that remote beep; no frame came back in "
        "the 4 s the probe waited, and the hub kept the connection open. The X2's MQTT link stayed connected "
        "(get_status right after). Which remotes other payloads address is S-DIRECT-PAIRED, not seen.",
    ),
    Assumption(
        "S-DIRECT-PAIRED",
        "On an X2, X2_REMOTE_LIST (0x012E, payload 00) is answered with its paired-device list rows, family 0x2F "
        "(opcode 0x332F, 51 bytes), without polling the remotes: [0] row number from 1, [1] row count (the last row "
        "has [0] == [1]), [4] a remote's bit, [12] the row type (0 remote, 1 repeater, 2 single-button RF device); "
        "with nothing paired, a family-0x03 status frame whose first byte is 0x07, and 0x11 while the hub updates a "
        "remote. The find target is a bit field: byte 2 holds the remotes (0x08 remote 1, 0x10, 0x20, 0x40, 0x80 "
        "remotes 2 to 5), so FIND_REMOTE_X2 with the OR of every remote row's bit makes every paired remote beep. "
        "Without a remote row, or if the list isn't read within 2 s, 00 00 08 is sent as before.",
        "[L] 0.2.9 proxy_x2_remotes.py (_x2_find_remote_target, read_x2_paired_devices) and remote_sync_frames.py "
        "(parse_x2_paired_row, x2_target); its changelog 0.2.6 says a fixed target reached only the first remote slot",
        "medium",
        status="hardware-verified",
        note=_HW_2026_12_22 + ": the X2 answered X2_REMOTE_LIST (payload 00) well inside the 2 s (each whole find "
        "call took 2.5 s, 1 s of it the linger), no remote beeped during the read, and the rows decoded to one "
        "remote in slot 1, which is what the owner has paired. doctor said 'would address remote 1, from the hub's "
        "paired list', find_remote sent 03 23 00 00 08 'from the hub's paired list' (not the fallback), and the "
        "owner heard that remote beep. Limits, all still as read from the library: the rows were seen only as this "
        "server decoded them (no wire log, so the 51-byte length and the offsets are confirmed only in that they gave "
        "the right answer); slot 1's bit is also the fallback's, so the beep alone does not tell the two apart; a "
        "remote in slots 2 to 5, a second remote, a repeater, an RF device, the nothing-paired status (0x07) and the "
        "updating status (0x11) were not seen. Only a row whose type is 0 and whose bit is exactly one of the five "
        "remote bits counts (the library ORs any remote row's bit). After the hub was updated to firmware 10 the "
        "same day, doctor read the list again and named the same remote; no find was sent on firmware 10.",
    ),
    Assumption(
        "S-DIRECT-LINGER",
        "Holding the session 1 s after FIND_REMOTE_X2 before hanging up is enough for the hub to act on it.",
        "none: our choice. The probe that worked held the session about 4 s",
        "low",
        status="hardware-verified",
        note=_HW_2026_12_22 + ": two direct find_remote calls, each hanging up 1 s after the frame. The owner "
        "confirmed the beep for the first; the second went out the same way and the owner was not asked about it. "
        "Firmware 9 only.",
    ),
    Assumption(
        "S-DIRECT-EXCLUSIVE",
        "While another client holds the hub's session (the Sofabaton app, sofabaton-x-server, another proxy), the hub "
        "ignores CALL_ME, so a direct session times out rather than interrupting the other client.",
        "[M] connection-flow.md (the hub stops advertising while the app is connected); [L] only sends CALL_ME while "
        "it isn't connected. Inferred, not measured",
        "medium",
        status="hardware-verified",
        note=_HW_2026_12_22 + ": while sofabaton-x-server held the hub's session and the Sofabaton app was connected "
        "through its proxy, a direct find_remote (on another connect-back port, since the server had 8200 on the same "
        "machine) timed out after 10 s with the close-the-app advice. Afterwards the server still reported the hub "
        "and the app connected, and the owner saw the app keep working and heard no beep. With the server stopped, "
        "the same command on the same port connected back in 0.12 s, so the timeout was the hub and not the port. Not "
        "tried: the app connected to the hub on its own, with no proxy in between.",
    ),
)

BY_ID = by_id(ASSUMPTIONS)  # raises at import if an id appears twice


def unverified() -> list[Assumption]:
    """Not yet seen on hardware ("simulator-only"). A contradicted one *was* checked, so it isn't listed here."""
    return _unverified(ASSUMPTIONS)


def contradicted() -> list[Assumption]:
    """Seen *not* to hold on hardware; the code no longer relies on these."""
    return _contradicted(ASSUMPTIONS)
