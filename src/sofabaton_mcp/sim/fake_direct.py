"""The hub's own TCP side, as far as finding the remote goes: answers CALL_ME by connecting back.

Like FakeX2, it writes its frames out by hand instead of using direct.py, so a
mistake there can't be mirrored here and go unnoticed. What it does, and what
the X2 did on 2026-10-27:

  UDP CALL_ME (0x0CC3)       -> connect back over TCP to the address and port in it
  TCP REQ_BANNER (0x0001)    -> a banner (0x1502 on an X2), starting with the MAC,
                                 with the firmware number at offset 12
  TCP X2_REMOTE_LIST (0x012E)-> one 0x332F row per paired device (`paired`), or a status frame
                                 (0x0103, status 07) when nothing is paired. Its layout is written out
                                 below from sofabaton-x 0.2.9's remote_sync_frames.py, not from direct.py.
                                 It records the payload (00 stored rows; 01 would poll the remotes).
  TCP FIND_REMOTE_X2 (0x0323)-> the remote beeps; no reply at all. The three payload bytes are
                                 recorded in `find_payloads`.

`busy=True` plays a hub whose session someone else holds: it ignores CALL_ME. `list_reply` plays the
other ways the list can go: "rows" (the default), "empty" (status 07, nothing paired), "updating"
(status 11), "silent" (no answer at all), "late" (the rows come after `late_s`), "malformed" (a
short row, a row numbered 0, and one numbered past its count, then the real rows), "truncated" (the
rows say there is one more than was sent, so the last never arrives).
"""

from __future__ import annotations

import asyncio
import socket
from dataclasses import dataclass
from typing import Any, Literal

from .hub_state import Executed, FakeHubState

_BANNER_OPCODE = {"X1": b"\x1a\x02", "X1S": b"\x1d\x02", "X2": b"\x15\x02"}


def _sum8(b: bytes) -> bytes:
    return bytes([sum(b) & 0xFF])


@dataclass(frozen=True)
class Paired:
    """One paired device: its row type (0 remote, 1 repeater, 2 single-button RF) and its bit in the class byte."""

    row_type: int
    bit: int


REMOTE_1 = Paired(0, 0x08)  # remotes are 0x08 (1), 0x10 (2), 0x20 (3), 0x40 (4), 0x80 (5)
REMOTE_2 = Paired(0, 0x10)
REMOTE_3 = Paired(0, 0x20)
REPEATER_1 = Paired(1, 0x01)  # a repeater's bit is not a remote's
RF_DEVICE_1 = Paired(2, 0x01)

ListReply = Literal["rows", "empty", "updating", "silent", "late", "malformed", "truncated"]
LIST_REQUEST_OPCODE = b"\x01\x2e"
FIND_OPCODE = b"\x03\x23"


def _frame(opcode: bytes, payload: bytes) -> bytes:
    body = b"\xa5\x5a" + opcode + payload
    return body + _sum8(body)


def _row(index: int, count: int, dev: Paired, name: str) -> bytes:
    """A paired-device row, 51 bytes (opcode 0x332F): [0] row, [1] count, [2] RF bit, [3] repeater bit, [4] remote
    bit, [5] battery, [6] hardware code, [7:11] batch, [11] firmware, [12] type, [13] online, [14] band or cable,
    [15:21] the device's MAC, [21:] name, null-padded."""
    p = bytearray(51)
    p[0], p[1] = index, count
    p[{0: 4, 1: 3, 2: 2}[dev.row_type]] = dev.bit  # the bit sits in the byte of its type
    p[5] = 90
    p[6] = 3
    p[7:11] = bytes.fromhex("20221120")
    p[11] = 7
    p[12] = dev.row_type
    p[13] = 1
    p[15:21] = bytes.fromhex("0200000000") + bytes([index])
    p[21 : 21 + len(name)] = name.encode()
    return bytes(p)


class _Udp(asyncio.DatagramProtocol):
    def __init__(self, hub: FakeDirectHub) -> None:
        self.hub = hub

    def datagram_received(self, data: bytes, addr: tuple[str | Any, int]) -> None:
        self.hub.call_mes.append(data)
        # A5 5A 0C C3, 6 zero bytes, IPv4, port, checksum: 17 bytes.
        if self.hub.busy or len(data) != 17 or data[:4] != b"\xa5\x5a\x0c\xc3" or _sum8(data[:-1])[0] != data[-1]:
            return
        if self.hub.connected:
            return  # one session at a time, like the hub
        ip, port = socket.inet_ntoa(data[10:14]), int.from_bytes(data[14:16], "big")
        self.hub.connected = True
        self.hub.tasks.append(asyncio.ensure_future(self.hub.serve(ip, port)))


class FakeDirectHub:
    def __init__(
        self,
        state: FakeHubState,
        *,
        model: str = "X2",
        busy: bool = False,
        firmware: int = 9,
        paired: tuple[Paired, ...] = (REMOTE_1,),
        list_reply: ListReply = "rows",
        late_s: float = 0.5,
    ) -> None:
        self.state = state
        self.model = model
        self.busy = busy
        self.firmware = firmware
        self.paired = paired  # the rows the list request is answered with
        self.list_reply = list_reply
        self.late_s = late_s  # how long "late" rows wait
        self.list_requests: list[bytes] = []  # the payload of every list request: 00 stored rows, 01 would poll
        self.find_payloads: list[bytes] = []  # the three bytes of every FIND_REMOTE_X2
        self.connected = False
        self.call_mes: list[bytes] = []
        self.received: list[bytes] = []  # every TCP frame we got, raw
        self.tasks: list[asyncio.Future[None]] = []
        self.port = 0
        self._transport: asyncio.DatagramTransport | None = None

    async def start(self) -> int:
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(lambda: _Udp(self), local_addr=("127.0.0.1", 0))
        self._transport = transport
        self.port = int(transport.get_extra_info("sockname")[1])
        return self.port

    async def stop(self) -> None:
        if self._transport is not None:
            self._transport.close()
        for t in self.tasks:
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    async def _answer_list(self, writer: asyncio.StreamWriter) -> None:
        count = len(self.paired)
        rows = [_frame(b"\x33\x2f", _row(i, count, dev, f"Remote {i}")) for i, dev in enumerate(self.paired, 1)]
        if self.list_reply == "silent":
            return
        if self.list_reply == "empty" or (self.list_reply == "rows" and not rows):
            out = [_frame(b"\x01\x03", b"\x07")]
        elif self.list_reply == "updating":
            out = [_frame(b"\x01\x03", b"\x11")]
        elif self.list_reply == "truncated":
            out = [_frame(b"\x33\x2f", _row(i, count + 1, dev, f"Remote {i}")) for i, dev in enumerate(self.paired, 1)]
        elif self.list_reply == "malformed":
            short = _frame(b"\x0c\x2f", _row(1, 1, REMOTE_3, "x")[:12])  # too short to carry a name
            zero = _frame(b"\x33\x2f", _row(0, 1, REMOTE_3, "row zero"))  # numbered 0
            past = _frame(b"\x33\x2f", _row(3, 2, REMOTE_3, "past the count"))  # row 3 of 2
            out = [short, zero, past, *rows]
        else:
            out = rows
        if self.list_reply == "late":
            self.tasks.append(asyncio.ensure_future(self._write_later(writer, b"".join(out))))
            return
        writer.write(b"".join(out))
        await writer.drain()

    async def _write_later(self, writer: asyncio.StreamWriter, data: bytes) -> None:
        await asyncio.sleep(self.late_s)
        if not writer.is_closing():
            writer.write(data)

    async def serve(self, ip: str, port: int) -> None:
        reader, writer = await asyncio.open_connection(ip, port)
        buf = b""
        try:
            while data := await reader.read(256):
                buf += data
                while len(buf) >= 5 and len(buf) >= 5 + buf[2]:
                    raw, buf = buf[: 5 + buf[2]], buf[5 + buf[2] :]
                    self.received.append(raw)
                    if raw == b"\xa5\x5a\x00\x01\x00":  # REQ_BANNER
                        mac = bytes.fromhex(self.state.mac)
                        body = b"\xa5\x5a" + _BANNER_OPCODE[self.model]
                        # Opcode-hi is the payload length: 21 bytes on the X2, as recorded. The layout is
                        # sofabaton-x's: MAC (6), 00, hardware code, production date (4, BCD), firmware (offset
                        # 12, ASSUMPTION S-DIRECT-FIRMWARE), two flag bytes, then the name.
                        ident = b"\x00\x03\x20\x22\x11\x20" + bytes([self.firmware]) + b"\x00\x00"
                        payload = (mac + ident + b"X2 HUB").ljust(body[2], b"\x00")
                        writer.write(body + payload + _sum8(body + payload))
                        await writer.drain()
                    elif raw[2:4] == LIST_REQUEST_OPCODE and _sum8(raw[:-1]) == raw[-1:]:
                        self.list_requests.append(raw[4:-1])
                        await self._answer_list(writer)
                    elif raw[2:4] == FIND_OPCODE and len(raw) == 8 and _sum8(raw[:-1]) == raw[-1:]:
                        # FIND_REMOTE_X2: the addressed remotes beep, nothing comes back. What the remote does
                        # with the bit field isn't modelled: the payload is recorded.
                        self.find_payloads.append(raw[4:-1])
                        self.state.executed.append(Executed("direct", "find_remote", 0))
        finally:
            writer.close()
            self.connected = False
