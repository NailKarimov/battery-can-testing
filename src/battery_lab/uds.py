"""Diagnostics: UDS (ISO 14229) carried over ISO-TP (ISO 15765-2) on two CAN identifiers.

This is the other half of a battery's CAN life. The limits go out ten times a second to whoever is
listening; the diagnostics are a conversation with one tester, and the rules of that conversation
are where the interesting failures live — a session that times out while you are halfway through,
a security level that is still unlocked when it should not be, fault codes that come straight back
after you clear them because the fault never went away.

What is implemented here is a small but honest subset: sessions with the S3 timeout, reading data
by identifier, writing one, seed-and-key security with an attempt counter, reading and clearing
fault codes, and the negative responses for all the ways those can go wrong. Messages longer than
seven bytes are segmented properly, with a flow control frame in the middle, because the fault-code
response is the one message in this project that does not fit in a single frame.
"""

from __future__ import annotations

from dataclasses import dataclass, field

REQUEST_ID = 0x7E0
RESPONSE_ID = 0x7E8

# services
SESSION_CONTROL = 0x10
READ_DATA = 0x22
SECURITY_ACCESS = 0x27
WRITE_DATA = 0x2E
TESTER_PRESENT = 0x3E
READ_DTC = 0x19
CLEAR_DTC = 0x14
NEGATIVE = 0x7F

# sessions
DEFAULT_SESSION = 0x01
EXTENDED_SESSION = 0x03

# negative response codes, by the names the standard gives them
NRC_SERVICE_NOT_SUPPORTED = 0x11
NRC_SUBFUNCTION_NOT_SUPPORTED = 0x12
NRC_WRONG_LENGTH = 0x13
NRC_CONDITIONS_NOT_CORRECT = 0x22
NRC_REQUEST_OUT_OF_RANGE = 0x31
NRC_SECURITY_DENIED = 0x33
NRC_INVALID_KEY = 0x35
NRC_TOO_MANY_ATTEMPTS = 0x36
NRC_TIME_DELAY_NOT_EXPIRED = 0x37

NRC_NAMES = {
    NRC_SERVICE_NOT_SUPPORTED: "service not supported",
    NRC_SUBFUNCTION_NOT_SUPPORTED: "sub-function not supported",
    NRC_WRONG_LENGTH: "wrong message length",
    NRC_CONDITIONS_NOT_CORRECT: "conditions not correct",
    NRC_REQUEST_OUT_OF_RANGE: "request out of range",
    NRC_SECURITY_DENIED: "security access denied",
    NRC_INVALID_KEY: "invalid key",
    NRC_TOO_MANY_ATTEMPTS: "exceeded number of attempts",
    NRC_TIME_DELAY_NOT_EXPIRED: "required time delay not expired",
}

# data identifiers
DID_SERIAL = 0xF190
DID_PACK_VOLTAGE = 0x0100
DID_SOC = 0x0101
DID_MAX_CELL_MV = 0x0102
DID_MAX_TEMP = 0x0103
DID_CHARGE_CAP_A = 0x0200  # the one writable value: a workshop may cap the charge current

SERVICE_NAMES = {
    SESSION_CONTROL: "DiagnosticSessionControl",
    READ_DATA: "ReadDataByIdentifier",
    WRITE_DATA: "WriteDataByIdentifier",
    SECURITY_ACCESS: "SecurityAccess",
    READ_DTC: "ReadDTCInformation",
    CLEAR_DTC: "ClearDiagnosticInformation",
    TESTER_PRESENT: "TesterPresent",
}

DID_NAMES = {
    DID_SERIAL: "serial number",
    DID_PACK_VOLTAGE: "pack voltage",
    DID_SOC: "state of charge",
    DID_MAX_CELL_MV: "the fullest cell, in millivolts",
    DID_MAX_TEMP: "the warmest sensor",
    DID_CHARGE_CAP_A: "charge current cap (writable, locked)",
}

S3_TIMEOUT_S = 5.0
SECURITY_DELAY_S = 10.0
MAX_ATTEMPTS = 3

DTC_BY_FAULT = {
    "a cell is over its ceiling": 0x9A0100,
    "a cell is under its floor": 0x9A0200,
    "the pack is too hot": 0x9A0300,
    "more current than the pack is rated for": 0x9A0400,
    "the sensors have gone quiet": 0x9A0500,
}
DTC_TEXT = {code: fault for fault, code in DTC_BY_FAULT.items()}
STATUS_CONFIRMED = 0x09  # testFailed | confirmedDTC


def key_from_seed(seed: int) -> int:
    """The secret, such as it is: a real one lives in a supplier's document and is no cleverer."""
    return ((seed ^ 0x5A5A) + 0x1234) & 0xFFFF


@dataclass
class Session:
    """What the server remembers about the tester it is talking to."""

    kind: int = DEFAULT_SESSION
    unlocked: bool = False
    seed: int | None = None
    attempts: int = 0
    locked_until: float = 0.0
    last_heard: float = 0.0

    def timed_out(self, now: float) -> bool:
        return self.kind != DEFAULT_SESSION and now - self.last_heard > S3_TIMEOUT_S


@dataclass
class Server:
    """The diagnostic server inside the BMS."""

    serial: str = "BMS-LAB-0001"
    charge_cap_a: float = 100.0
    session: Session = field(default_factory=Session)
    dtcs: dict[int, int] = field(default_factory=dict)
    live: dict[str, float] = field(default_factory=dict)
    faults_now: set[str] = field(default_factory=set)

    # ---- what the rest of the BMS tells it ---------------------------------------------------

    def observe(self, *, pack_v: float, soc: float, max_cell_mv: float, max_temp_c: float, fault: str) -> None:
        self.live = {"pack_v": pack_v, "soc": soc, "max_cell_mv": max_cell_mv, "max_temp_c": max_temp_c}
        if fault:
            self.faults_now = {fault}
            code = DTC_BY_FAULT.get(fault)
            if code is not None:
                self.dtcs[code] = STATUS_CONFIRMED
        else:
            self.faults_now = set()

    # ---- the conversation ----------------------------------------------------------------------

    def request(self, data: bytes, now: float = 0.0) -> bytes:
        """One request in, one response out. An empty answer means the server said nothing."""
        if self.session.timed_out(now):
            self.session = Session(last_heard=now)  # back to default, and locked again
        if not data:
            return self._no(0x00, NRC_WRONG_LENGTH)
        service = data[0]
        self.session.last_heard = now
        handler = {
            SESSION_CONTROL: self._session_control,
            READ_DATA: self._read_data,
            WRITE_DATA: self._write_data,
            SECURITY_ACCESS: self._security,
            READ_DTC: self._read_dtc,
            CLEAR_DTC: self._clear_dtc,
            TESTER_PRESENT: self._tester_present,
        }.get(service)
        if handler is None:
            return self._no(service, NRC_SERVICE_NOT_SUPPORTED)
        return handler(data, now)

    def _no(self, service: int, nrc: int) -> bytes:
        return bytes([NEGATIVE, service, nrc])

    def _session_control(self, data: bytes, now: float) -> bytes:
        if len(data) != 2:
            return self._no(SESSION_CONTROL, NRC_WRONG_LENGTH)
        wanted = data[1]
        if wanted not in (DEFAULT_SESSION, EXTENDED_SESSION):
            return self._no(SESSION_CONTROL, NRC_SUBFUNCTION_NOT_SUPPORTED)
        if wanted == DEFAULT_SESSION:
            self.session = Session(kind=DEFAULT_SESSION, last_heard=now)
        else:
            self.session.kind = wanted
            self.session.unlocked = False  # a new session is never already unlocked
        return bytes([SESSION_CONTROL + 0x40, wanted, 0x00, 0x32, 0x01, 0xF4])

    def _value_of(self, did: int) -> bytes | None:
        if did == DID_SERIAL:
            return self.serial.encode()
        if did == DID_PACK_VOLTAGE:
            return int(self.live.get("pack_v", 0) * 100).to_bytes(2, "big")
        if did == DID_SOC:
            return int(self.live.get("soc", 0) * 100).to_bytes(2, "big")
        if did == DID_MAX_CELL_MV:
            return int(self.live.get("max_cell_mv", 0)).to_bytes(2, "big")
        if did == DID_MAX_TEMP:
            return int(self.live.get("max_temp_c", 0) + 273).to_bytes(2, "big")
        if did == DID_CHARGE_CAP_A:
            return int(self.charge_cap_a * 10).to_bytes(2, "big")
        return None

    def _read_data(self, data: bytes, now: float) -> bytes:
        if len(data) != 3:
            return self._no(READ_DATA, NRC_WRONG_LENGTH)
        did = int.from_bytes(data[1:3], "big")
        value = self._value_of(did)
        if value is None:
            return self._no(READ_DATA, NRC_REQUEST_OUT_OF_RANGE)
        return bytes([READ_DATA + 0x40]) + data[1:3] + value

    def _write_data(self, data: bytes, now: float) -> bytes:
        if len(data) < 4:
            return self._no(WRITE_DATA, NRC_WRONG_LENGTH)
        did = int.from_bytes(data[1:3], "big")
        if did != DID_CHARGE_CAP_A:
            return self._no(WRITE_DATA, NRC_REQUEST_OUT_OF_RANGE)
        if self.session.kind != EXTENDED_SESSION:
            return self._no(WRITE_DATA, NRC_CONDITIONS_NOT_CORRECT)
        if not self.session.unlocked:
            return self._no(WRITE_DATA, NRC_SECURITY_DENIED)
        wanted = int.from_bytes(data[3:5], "big") / 10.0
        if not 0.0 <= wanted <= 200.0:
            return self._no(WRITE_DATA, NRC_REQUEST_OUT_OF_RANGE)
        self.charge_cap_a = wanted
        return bytes([WRITE_DATA + 0x40]) + data[1:3]

    def _security(self, data: bytes, now: float) -> bytes:
        if len(data) < 2:
            return self._no(SECURITY_ACCESS, NRC_WRONG_LENGTH)
        level = data[1]
        if self.session.kind != EXTENDED_SESSION:
            return self._no(SECURITY_ACCESS, NRC_CONDITIONS_NOT_CORRECT)
        if now < self.session.locked_until:
            return self._no(SECURITY_ACCESS, NRC_TIME_DELAY_NOT_EXPIRED)
        if level == 0x01:  # requestSeed
            self.session.seed = 0x1A2B if self.session.seed is None else self.session.seed
            return bytes([SECURITY_ACCESS + 0x40, level]) + self.session.seed.to_bytes(2, "big")
        if level == 0x02:  # sendKey
            if len(data) != 4:
                return self._no(SECURITY_ACCESS, NRC_WRONG_LENGTH)
            if self.session.seed is None:
                return self._no(SECURITY_ACCESS, NRC_CONDITIONS_NOT_CORRECT)
            sent = int.from_bytes(data[2:4], "big")
            if sent != key_from_seed(self.session.seed):
                self.session.attempts += 1
                if self.session.attempts >= MAX_ATTEMPTS:
                    self.session.locked_until = now + SECURITY_DELAY_S
                    self.session.attempts = 0
                    return self._no(SECURITY_ACCESS, NRC_TOO_MANY_ATTEMPTS)
                return self._no(SECURITY_ACCESS, NRC_INVALID_KEY)
            self.session.unlocked = True
            self.session.attempts = 0
            return bytes([SECURITY_ACCESS + 0x40, level])
        return self._no(SECURITY_ACCESS, NRC_SUBFUNCTION_NOT_SUPPORTED)

    def _read_dtc(self, data: bytes, now: float) -> bytes:
        if len(data) != 3:
            return self._no(READ_DTC, NRC_WRONG_LENGTH)
        if data[1] != 0x02:  # reportDTCByStatusMask is the only one here
            return self._no(READ_DTC, NRC_SUBFUNCTION_NOT_SUPPORTED)
        mask = data[2]
        out = bytearray([READ_DTC + 0x40, 0x02, STATUS_CONFIRMED])
        for code, status in sorted(self.dtcs.items()):
            if status & mask:
                out += code.to_bytes(3, "big") + bytes([status])
        return bytes(out)

    def _clear_dtc(self, data: bytes, now: float) -> bytes:
        if len(data) != 4:
            return self._no(CLEAR_DTC, NRC_WRONG_LENGTH)
        self.dtcs.clear()
        # A code whose fault is still present comes straight back, which is the whole point of
        # clearing codes being a diagnostic step rather than a repair.
        for fault in self.faults_now:
            code = DTC_BY_FAULT.get(fault)
            if code is not None:
                self.dtcs[code] = STATUS_CONFIRMED
        return bytes([CLEAR_DTC + 0x40])

    def _tester_present(self, data: bytes, now: float) -> bytes:
        if len(data) != 2:
            return self._no(TESTER_PRESENT, NRC_WRONG_LENGTH)
        if data[1] & 0x80:  # suppressPosRspMsgIndicationBit
            return b""
        return bytes([TESTER_PRESENT + 0x40, 0x00])


# ---- ISO-TP: how a message longer than seven bytes crosses a CAN bus ----------------------------

SINGLE_FRAME = 0x00
FIRST_FRAME = 0x10
CONSECUTIVE = 0x20
FLOW_CONTROL = 0x30


def to_frames(payload: bytes, *, block_size: int = 0, separation_ms: int = 0) -> list[bytes]:
    """Cut a message into CAN frames the way ISO 15765-2 says to."""
    if len(payload) <= 7:
        return [bytes([SINGLE_FRAME | len(payload)]) + payload + bytes(7 - len(payload))]
    frames = [bytes([FIRST_FRAME | (len(payload) >> 8), len(payload) & 0xFF]) + payload[:6]]
    rest = payload[6:]
    index = 1
    while rest:
        chunk, rest = rest[:7], rest[7:]
        frames.append(bytes([CONSECUTIVE | (index & 0x0F)]) + chunk + bytes(7 - len(chunk)))
        index += 1
    return frames


def flow_control(block_size: int = 0, separation_ms: int = 0) -> bytes:
    return bytes([FLOW_CONTROL, block_size, separation_ms]) + bytes(5)


def from_frames(frames: list[bytes]) -> bytes:
    """Put a message back together, ignoring the flow control frames that travelled the other way."""
    if not frames:
        return b""
    head = frames[0]
    kind = head[0] & 0xF0
    if kind == SINGLE_FRAME:
        return head[1 : 1 + (head[0] & 0x0F)]
    if kind != FIRST_FRAME:
        raise ValueError("a message does not start with a first frame")
    total = ((head[0] & 0x0F) << 8) | head[1]
    out = bytearray(head[2:8])
    expected = 1
    for frame in frames[1:]:
        if frame[0] & 0xF0 != CONSECUTIVE:
            continue
        if frame[0] & 0x0F != expected & 0x0F:
            raise ValueError(f"consecutive frame out of order: wanted {expected & 0x0F}, got {frame[0] & 0x0F}")
        out += frame[1:8]
        expected += 1
    return bytes(out[:total])
