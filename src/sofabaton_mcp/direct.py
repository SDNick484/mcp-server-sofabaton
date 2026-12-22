"""Find the remote by talking to the hub directly: no sofabaton-x-server, no MQTT.

The X2's MQTT topics have no "find remote", so on an MQTT-only setup the only
way to make the remote beep is the hub's own TCP protocol, the one the
Sofabaton app and sofabaton-x speak. We speak exactly as much of it as that
needs, one short session per call:

  1. Listen on TCP (SOFABATON_DIRECT_PORT, default 8200).
  2. Send CALL_ME to the hub on UDP 8102, carrying our address and that port.
     The hub *connects back to us*: it dials the client, not the other way
     round. ASSUMPTION S-DIRECT-CALL-ME
  3. REQ_BANNER: the hub answers with its banner, whose opcode says the model
     (0x1502 = X2). We refuse anything but an X2. ASSUMPTION S-DIRECT-BANNER
     Its payload also carries the firmware number. ASSUMPTION S-DIRECT-FIRMWARE
  4. X2_REMOTE_LIST (0x012E, payload 00): read the hub's paired-device list,
     the rows it has stored (payload 01 would poll the remotes, about 3 s, so
     it is never sent). The remotes in it decide who beeps. Read-only.
     ASSUMPTION S-DIRECT-PAIRED
  5. FIND_REMOTE_X2 (0x0323, three bytes: a bit field with the paired remotes'
     bits, 00 00 08 = remote 1 when the list names none). The remote beeps;
     the hub sends nothing back, so the only confirmation is the beep.
     ASSUMPTION S-DIRECT-FIND
  6. Hold the session a moment so the hub acts on it, then hang up.
     ASSUMPTION S-DIRECT-LINGER

The hub serves one client at a time, so this works only while nothing else
holds its session: the Sofabaton app, sofabaton-x-server or another proxy.
Then it simply doesn't dial back, and we say so. ASSUMPTION S-DIRECT-EXCLUSIVE
That is also why this path is used only when no sofabaton-x-server is
configured (the server holds the session and has its own find-remote route).

Every frame is ``A5 5A <opcode hi> <opcode lo> <payload> <sum8>``. The
opcode's high byte *is* the payload length, and sum8 is the low byte of the
sum of every byte before it. Source: m3tac0de/home-assistant-sofabaton-x1s,
docs/protocol/ (frame-format.md, connection-flow.md, opcodes.md), and the
sofabaton-x library it documents.

Nothing else from that protocol is here on purpose: it also carries edits,
deletes and erase, which this server never sends. ALLOWED_OPCODES is the whole
list of what this module may put on the wire; send_frame() and call_me() refuse
anything else, and test_direct fails if the module grows another opcode.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import socket
import time
from dataclasses import dataclass
from typing import Final

from .api import SofabatonError

log = logging.getLogger(__name__)

SYNC = b"\xa5\x5a"
HUB_UDP_PORT = 8102
OP_CALL_ME = 0x0CC3
OP_REQ_BANNER = 0x0001
OP_FIND_REMOTE_X2 = 0x0323
# The X2's paired-device list: the rows the hub has stored, without polling the remotes. ASSUMPTION S-DIRECT-PAIRED
OP_X2_REMOTE_LIST = 0x012E
X2_REMOTE_LIST_PAYLOAD = b"\x00"  # b"\x01" polls the remotes first (about 3 s): never sent
# Everything this module may send, on the wire or in a UDP datagram. Adding to it widens the rule in CLAUDE.md.
ALLOWED_OPCODES: Final = frozenset({OP_CALL_ME, OP_REQ_BANNER, OP_X2_REMOTE_LIST, OP_FIND_REMOTE_X2})
# The find target when the hub names no paired remote: remote 1, as the 2026-10-27 probe sent. ASSUMPTION S-DIRECT-FIND
FIND_REMOTE_X2_PAYLOAD = b"\x00\x00\x08"
# The list's replies. Rows are family 0x2F (opcode 0x332F on the X2); the hub also answers with a status frame,
# family 0x03, whose first payload byte says why there are no rows. ASSUMPTION S-DIRECT-PAIRED
ROW_FAMILY = 0x2F
STATUS_FAMILY = 0x03
STATUS_NO_ROWS = 0x07  # nothing is paired
STATUS_UPDATING_REMOTE = 0x11  # the hub is updating a remote or repeater: the list isn't read
# A row, with the offsets we read (the checksum stripped): [0] row number (1-based), [1] row count (the last row has
# [0] == [1]), [4] the remote's bit, [12] the row type. A row must reach its name at [21] to count; shorter frames
# of the family are something else.
ROW_MIN_PAYLOAD = 21
ROW_INDEX_AT, ROW_COUNT_AT, ROW_REMOTE_BIT_AT, ROW_TYPE_AT = 0, 1, 4, 12
ROW_TYPE_REMOTE = 0  # 1 is a repeater, 2 a single-button RF device: neither adds a bit
# The target is a bit field: byte 2 holds the remotes, remote 1 = 0x08 up to remote 5 = 0x80 (the low bits are the
# hub's own). Bytes 0 and 1 (single-button RF devices, repeaters) are never set.
REMOTE_BITS = (0x08, 0x10, 0x20, 0x40, 0x80)
# The banner is family 0x02; its opcode tells the model. ASSUMPTION S-DIRECT-BANNER
BANNER_FAMILY = 0x02
BANNER_MODELS = {0x1A02: "X1", 0x1D02: "X1S", 0x1502: "X2"}
# Where the firmware number sits in the payload, and the shortest payload to read it from (sofabaton-x's own
# minimum). ASSUMPTION S-DIRECT-FIRMWARE
BANNER_FIRMWARE_AT = 12
BANNER_MIN_PAYLOAD = 15


class WrongModelError(SofabatonError):
    """The banner named a model other than the X2. Carries it, so the client can remember what the hub is."""

    def __init__(self, model: str) -> None:
        super().__init__(
            f"The hub at SOFABATON_HUB_IP is an {model}: finding the remote directly is only known for "
            "the X2. Use sofabaton-x-server for this hub."
        )
        self.model = model


def banner_firmware(payload: bytes) -> int | None:
    """The firmware number in a banner's payload, or None if it's too short to be the header we know.

    Never an error: the version is a detail, and find_remote has to work without it. (Every banner in
    BANNER_MODELS is long enough, since the opcode fixes the length; this is for one that isn't.)
    """
    return payload[BANNER_FIRMWARE_AT] if len(payload) >= BANNER_MIN_PAYLOAD else None


def frame(opcode: int, payload: bytes = b"") -> bytes:
    """One wire frame. The opcode's high byte must equal the payload length."""
    if opcode >> 8 != len(payload):
        raise ValueError(f"opcode 0x{opcode:04X} implies {opcode >> 8} payload bytes, got {len(payload)}")
    body = SYNC + opcode.to_bytes(2, "big") + payload
    return body + bytes([sum(body) & 0xFF])


def _require_allowed(opcode: int) -> None:
    if opcode not in ALLOWED_OPCODES:
        raise ValueError(f"direct.py may not send opcode 0x{opcode:04X}")


async def send_frame(writer: asyncio.StreamWriter, opcode: int, payload: bytes = b"") -> None:
    """The one place a frame goes onto the hub's TCP connection, and only if its opcode is in ALLOWED_OPCODES."""
    _require_allowed(opcode)
    writer.write(frame(opcode, payload))
    await writer.drain()


def call_me(our_ip: str, our_port: int) -> bytes:
    """CALL_ME: six reserved zero bytes, our IPv4 address, our TCP port (big-endian). ASSUMPTION S-DIRECT-CALL-ME"""
    _require_allowed(OP_CALL_ME)
    return frame(OP_CALL_ME, b"\x00" * 6 + socket.inet_aton(our_ip) + our_port.to_bytes(2, "big"))


class Deframer:
    """Split the TCP byte stream into (opcode, payload) frames; frames with a bad checksum are dropped."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes) -> list[tuple[int, bytes]]:
        self._buf += data
        out: list[tuple[int, bytes]] = []
        while True:
            start = self._buf.find(SYNC)
            if start < 0:
                del self._buf[:-1]  # a trailing 0xA5 may begin the next sync
                return out
            del self._buf[:start]
            if len(self._buf) < 5 or len(self._buf) < 5 + self._buf[2]:
                return out
            size = 5 + self._buf[2]
            raw = bytes(self._buf[:size])
            del self._buf[:size]
            if sum(raw[:-1]) & 0xFF != raw[-1]:
                log.debug("direct: dropped a frame with a bad checksum")
                continue
            out.append(((raw[2] << 8) | raw[3], raw[4:-1]))


def local_ip_toward(hub_ip: str) -> str:
    """The address this machine uses to reach the hub (what the hub dials back). A UDP connect sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect((hub_ip, HUB_UDP_PORT))
        return str(s.getsockname()[0])


@dataclass(frozen=True)
class FindTarget:
    """The three bytes FIND_REMOTE_X2 carries, and where they came from."""

    payload: bytes
    paired: bool  # True: built from the remotes in the hub's paired list; False: the fixed remote-1 fallback
    why: str  # the fallback's reason, or a note that the list was cut short (never an address or a MAC)

    @property
    def remotes(self) -> list[int]:
        """The remote numbers (1-5) whose bits are set."""
        return [n for n, bit in enumerate(REMOTE_BITS, 1) if self.payload[2] & bit]

    def describe(self) -> str:
        which = ", ".join(str(n) for n in self.remotes)
        noun = "remote" if len(self.remotes) == 1 else "remotes"
        if self.paired:
            return f"{noun} {which}, from the hub's paired list" + (f" ({self.why})" if self.why else "")
        return f"{noun} {which} only: the fixed fallback, {self.why}"


@dataclass(frozen=True)
class PairedRow:
    """The three fields of a paired-device row that the target needs."""

    index: int
    count: int
    row_type: int
    remote_bit: int


def parse_paired_row(payload: bytes) -> PairedRow | None:
    """One family-0x2F row, or None if it is too short, or its numbering can't be right (never an error)."""
    if len(payload) < ROW_MIN_PAYLOAD:
        return None
    index, count = payload[ROW_INDEX_AT], payload[ROW_COUNT_AT]
    if not 1 <= index <= count:
        return None
    return PairedRow(index, count, payload[ROW_TYPE_AT], payload[ROW_REMOTE_BIT_AT])


def find_target(rows: list[PairedRow], why_none: str) -> FindTarget:
    """OR together the bit of every remote row. Without one, remote 1 (``why_none`` says why).

    Only a row that is a remote *and* carries exactly one known remote bit counts: a repeater or a single-button RF
    device adds nothing, and an odd bit is not guessed at. ASSUMPTION S-DIRECT-PAIRED
    """
    bits = 0
    for row in rows:
        if row.row_type == ROW_TYPE_REMOTE and row.remote_bit in REMOTE_BITS:
            bits |= row.remote_bit
    if bits:
        return FindTarget(bytes([0, 0, bits]), True, "")
    if rows:
        why_none = f"none of the hub's {len(rows)} paired-list rows is a remote"
    return FindTarget(FIND_REMOTE_X2_PAYLOAD, False, why_none)


@dataclass(frozen=True)
class Session:
    model: str  # from the banner
    connect_s: float  # CALL_ME to the hub's connect-back
    sent: list[str]  # what went on the wire, for the model (no addresses)
    firmware: int | None = None  # from the banner; None if it wasn't readable. ASSUMPTION S-DIRECT-FIRMWARE
    target: FindTarget | None = None  # who find-remote addresses (or would, for identify). ASSUMPTION S-DIRECT-PAIRED


class DirectHub:
    """One-shot sessions with the hub over its own TCP protocol. One at a time (the hub serves one client)."""

    connect_timeout = 10.0  # CALL_ME is repeated every call_me_interval until the hub dials back
    call_me_interval = 2.0  # what sofabaton-x uses
    banner_timeout = 3.0
    list_timeout = 2.0  # for the paired list, as sofabaton-x waits. ASSUMPTION S-DIRECT-PAIRED
    linger = 1.0  # ASSUMPTION S-DIRECT-LINGER

    def __init__(self, hub_ip: str, listen_port: int = 8200, *, hub_udp_port: int = HUB_UDP_PORT) -> None:
        self.hub_ip = hub_ip
        self.listen_port = listen_port  # 0: any free port (tests)
        self.hub_udp_port = hub_udp_port
        self._lock = asyncio.Lock()

    @staticmethod
    def plan(find: bool, target: FindTarget | None = None) -> list[str]:
        """What a session sends, described for the model (and for dry runs).

        With the ``target`` a session used, says which remotes that was and where it came from; without one (a dry
        run, nothing is read) says how it would be built.
        """
        steps = [
            "UDP CALL_ME -> hub:8102 (the hub connects back over TCP)",
            "TCP REQ_BANNER (00 01)",
            "TCP X2_REMOTE_LIST (01 2E 00): read the paired remotes, no polling, nothing changed",
        ]
        if find and target is None:
            steps.append(
                "TCP FIND_REMOTE_X2 (03 23 00 00 <bits of the paired remotes>; 00 00 08 if the hub names none)"
            )
        elif find and target is not None:
            steps.append(f"TCP FIND_REMOTE_X2 (03 23 {target.payload.hex(' ').upper()}): {target.describe()}")
        return steps

    async def find_remote(self) -> Session:
        """Make the remote beep. Raises SofabatonError if the hub doesn't connect back or isn't an X2."""
        return await self._session(find=True)

    async def identify(self) -> Session:
        """Connect and read the banner only (doctor): proves the path works without making a sound."""
        return await self._session(find=False)

    async def _session(self, *, find: bool) -> Session:
        if self._lock.locked():
            raise SofabatonError("A direct session with the hub is already running; try again in a few seconds.")
        async with self._lock:
            conn: asyncio.Queue[tuple[asyncio.StreamReader, asyncio.StreamWriter]] = asyncio.Queue(1)

            async def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
                # Only the hub may use this session; anything else that finds the port is dropped.
                peer = writer.get_extra_info("peername")
                if not peer or peer[0] != self.hub_ip or conn.full():
                    writer.close()
                    return
                conn.put_nowait((reader, writer))

            try:
                server = await asyncio.start_server(accept, "0.0.0.0", self.listen_port)
            except OSError as exc:
                raise SofabatonError(
                    f"Can't listen on TCP port {self.listen_port} for the hub's connect-back ({exc.strerror}). "
                    "Something else uses it (sofabaton-x-server, or Home Assistant's Sofabaton X1S integration "
                    "use 8200): set SOFABATON_DIRECT_PORT to a free port."
                ) from exc
            try:
                port = server.sockets[0].getsockname()[1]
                hello = call_me(local_ip_toward(self.hub_ip), port)
                t0 = time.monotonic()
                reader, writer = await self._wait_for_hub(conn, hello)
                connect_s = time.monotonic() - t0
            finally:
                server.close()
            try:
                dfr = Deframer()
                model, firmware = await self._banner(reader, writer, dfr)
                if model != "X2":
                    raise WrongModelError(model)
                # Even for identify (doctor): the read is harmless, and it shows what a find would address.
                target = await self._paired_target(reader, writer, dfr)
                if find:
                    await send_frame(writer, OP_FIND_REMOTE_X2, target.payload)  # ASSUMPTION S-DIRECT-FIND
                    await asyncio.sleep(self.linger)  # ASSUMPTION S-DIRECT-LINGER
            finally:
                writer.close()
                with contextlib.suppress(OSError):
                    await writer.wait_closed()
            log.info(
                "direct: %s hub connected back in %.2fs; find-remote target: %s%s",
                model,
                connect_s,
                target.describe(),
                " (sent)" if find else " (not sent)",
            )
            return Session(model, connect_s, self.plan(find, target), firmware, target)

    async def _wait_for_hub(
        self, conn: asyncio.Queue[tuple[asyncio.StreamReader, asyncio.StreamWriter]], hello: bytes
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.setblocking(False)
        deadline = time.monotonic() + self.connect_timeout
        try:
            while (left := deadline - time.monotonic()) > 0:
                with contextlib.suppress(OSError):  # a send error is just another miss; the deadline decides
                    udp.sendto(hello, (self.hub_ip, self.hub_udp_port))
                try:
                    return await asyncio.wait_for(conn.get(), min(self.call_me_interval, left))
                except TimeoutError:
                    continue
        finally:
            udp.close()
        # ASSUMPTION S-DIRECT-EXCLUSIVE: silence most likely means someone else holds the session.
        raise SofabatonError(
            f"The hub didn't connect back within {self.connect_timeout:.0f}s. Most likely something else holds its "
            "session: close the Sofabaton app on every phone and tablet (and stop sofabaton-x-server or any other "
            "proxy for this hub), then try again. Otherwise check SOFABATON_HUB_IP, and that the hub can reach this "
            f"machine on TCP {self.listen_port or 'the listen port'} (firewall, a NATed container)."
        )

    async def _banner(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, dfr: Deframer
    ) -> tuple[str, int | None]:
        """Ask for the banner: (model, firmware number)."""
        await send_frame(writer, OP_REQ_BANNER)
        deadline = time.monotonic() + self.banner_timeout
        while (left := deadline - time.monotonic()) > 0:
            try:
                data = await asyncio.wait_for(reader.read(4096), left)
            except TimeoutError:
                break
            if not data:
                raise SofabatonError("The hub closed the connection before sending its banner. Try again.")
            for opcode, payload in dfr.feed(data):
                # The payload starts with the hub's MAC: never logged or returned.
                if opcode & 0xFF == BANNER_FAMILY:
                    model = BANNER_MODELS.get(opcode, f"unknown model (banner 0x{opcode:04X})")
                    return model, banner_firmware(payload)
        raise SofabatonError(
            "The hub connected back but didn't send its banner, so nothing was sent to it. Try again; if it keeps "
            "happening, please report it."
        )

    async def _paired_target(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, dfr: Deframer
    ) -> FindTarget:
        """Ask for the paired-device list and build the find target from its remotes. Never fails the session.

        Rows are read until the last one (row number == row count), a "nothing paired" status, a refusal because the
        hub is updating a remote, or ``list_timeout``. A short or oddly numbered row is skipped; whatever remote rows
        came in before a timeout still count. With no remote row the fixed remote-1 target is used, and the target
        says why. ASSUMPTION S-DIRECT-PAIRED
        """
        await send_frame(writer, OP_X2_REMOTE_LIST, X2_REMOTE_LIST_PAYLOAD)
        rows: list[PairedRow] = []
        why = f"the hub sent no paired list within {self.list_timeout:.0f}s"
        deadline = time.monotonic() + self.list_timeout
        while (left := deadline - time.monotonic()) > 0:
            try:
                data = await asyncio.wait_for(reader.read(4096), left)
            except TimeoutError:
                break
            if not data:
                raise SofabatonError(
                    "The hub closed the connection while the paired remotes were being read. Try again."
                )
            for opcode, payload in dfr.feed(data):
                family = opcode & 0xFF
                if family == STATUS_FAMILY:
                    status = payload[0] if payload else None
                    if status == STATUS_NO_ROWS and not rows:
                        return find_target([], "the hub says nothing is paired")
                    if status == STATUS_UPDATING_REMOTE:
                        return find_target(rows, "the hub is updating a remote and wouldn't list them")
                elif family == ROW_FAMILY and (row := parse_paired_row(payload)) is not None:
                    rows.append(row)
                    if row.index >= row.count:
                        return find_target(rows, "")
        target = find_target(rows, why)
        if target.paired:  # a timeout with some rows in: use the remotes seen, and say the list was cut short
            target = FindTarget(target.payload, True, f"cut short: {len(rows)} of {rows[-1].count} rows arrived")
        return target
