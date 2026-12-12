"""The diagnostic conversation: sessions, data, security, fault codes, and every way to say no.

A diagnostic server is a small state machine with a timer, and almost every interesting test is
about the state machine rather than the data: what is allowed in which session, what a wrong key
costs, what a session that timed out quietly forgot, and whether a code you cleared stays cleared.
"""

from __future__ import annotations

import pytest
from support.evidence import note, step

from battery_lab import uds

pytestmark = pytest.mark.once


def server() -> uds.Server:
    out = uds.Server()
    out.observe(pack_v=52.4, soc=0.63, max_cell_mv=3310, max_temp_c=24.0, fault="")
    return out


def unlocked(now: float = 0.0) -> uds.Server:
    """A server in the extended session with security open, which is where writing is allowed."""
    out = server()
    out.request(bytes([uds.SESSION_CONTROL, uds.EXTENDED_SESSION]), now)
    seed_response = out.request(bytes([uds.SECURITY_ACCESS, 0x01]), now)
    seed = int.from_bytes(seed_response[2:4], "big")
    out.request(bytes([uds.SECURITY_ACCESS, 0x02]) + uds.key_from_seed(seed).to_bytes(2, "big"), now)
    return out


def test_a_server_answers_the_default_session_without_being_asked_twice() -> None:
    """The default session is where a tester arrives, and reading data works there."""
    with step("read the pack voltage, with no session control at all"):
        answer = server().request(bytes([uds.READ_DATA]) + uds.DID_PACK_VOLTAGE.to_bytes(2, "big"))
        note("response", answer.hex(" "))
        volts = int.from_bytes(answer[3:5], "big") / 100
        note("pack voltage", f"{volts:.2f} V")
    assert answer[0] == uds.READ_DATA + 0x40
    assert volts == pytest.approx(52.4, abs=0.01)


@pytest.mark.parametrize(
    ("did", "what"),
    [
        (uds.DID_SERIAL, "the serial number"),
        (uds.DID_SOC, "the state of charge"),
        (uds.DID_MAX_CELL_MV, "the fullest cell in millivolts"),
        (uds.DID_MAX_TEMP, "the warmest cell"),
        (uds.DID_CHARGE_CAP_A, "the charge current cap"),
    ],
)
def test_every_identifier_the_server_claims_to_have_can_be_read(did: int, what: str) -> None:
    """Each data identifier answers positively and with a payload, or it should not be listed."""
    with step(f"read {what} ({did:#06x})"):
        answer = server().request(bytes([uds.READ_DATA]) + did.to_bytes(2, "big"))
        note("response", answer.hex(" "))
    assert answer[0] == uds.READ_DATA + 0x40
    assert answer[1:3] == did.to_bytes(2, "big")
    assert len(answer) > 3


def test_an_identifier_that_does_not_exist_is_refused_with_the_right_code() -> None:
    """Asking for something the server does not have is request out of range, not silence."""
    with step("read an identifier nobody implemented"):
        answer = server().request(bytes([uds.READ_DATA, 0xAB, 0xCD]))
        note("response", answer.hex(" "))
        note("meaning", uds.NRC_NAMES[answer[2]])
    assert answer == bytes([uds.NEGATIVE, uds.READ_DATA, uds.NRC_REQUEST_OUT_OF_RANGE])


def test_writing_needs_the_extended_session_and_then_a_key() -> None:
    """A workshop value cannot be written from the default session, nor before security is open."""
    box = server()
    write = bytes([uds.WRITE_DATA]) + uds.DID_CHARGE_CAP_A.to_bytes(2, "big") + (600).to_bytes(2, "big")
    with step("write from the default session"):
        answer = box.request(write)
        note("meaning", uds.NRC_NAMES[answer[2]])
        assert answer[2] == uds.NRC_CONDITIONS_NOT_CORRECT
    with step("move to the extended session and try again, still locked"):
        box.request(bytes([uds.SESSION_CONTROL, uds.EXTENDED_SESSION]))
        answer = box.request(write)
        note("meaning", uds.NRC_NAMES[answer[2]])
        assert answer[2] == uds.NRC_SECURITY_DENIED
    with step("unlock with the key for the seed, and the write lands"):
        seed = int.from_bytes(box.request(bytes([uds.SECURITY_ACCESS, 0x01]))[2:4], "big")
        note("seed", f"{seed:#06x}")
        note("key", f"{uds.key_from_seed(seed):#06x}")
        box.request(bytes([uds.SECURITY_ACCESS, 0x02]) + uds.key_from_seed(seed).to_bytes(2, "big"))
        answer = box.request(write)
        note("response", answer.hex(" "))
        assert answer[0] == uds.WRITE_DATA + 0x40
        assert box.charge_cap_a == pytest.approx(60.0)


def test_the_wrong_key_is_refused_and_counted() -> None:
    """Three wrong keys and the server stops answering the question for a while."""
    box = server()
    box.request(bytes([uds.SESSION_CONTROL, uds.EXTENDED_SESSION]))
    box.request(bytes([uds.SECURITY_ACCESS, 0x01]))
    wrong = bytes([uds.SECURITY_ACCESS, 0x02, 0x00, 0x00])
    with step("two wrong keys: invalid key, twice"):
        for _ in range(2):
            answer = box.request(wrong)
            note("meaning", uds.NRC_NAMES[answer[2]])
            assert answer[2] == uds.NRC_INVALID_KEY
    with step("the third is the last one"):
        answer = box.request(wrong)
        note("meaning", uds.NRC_NAMES[answer[2]])
        assert answer[2] == uds.NRC_TOO_MANY_ATTEMPTS
    with step("and now even asking for a seed is refused until the delay has passed"):
        answer = box.request(bytes([uds.SECURITY_ACCESS, 0x01]), 1.0)
        note("meaning", uds.NRC_NAMES[answer[2]])
        assert answer[2] == uds.NRC_TIME_DELAY_NOT_EXPIRED
    with step("the tester stays present through the delay, or it loses the session as well"):
        for now in (4.0, 8.0):
            box.request(bytes([uds.TESTER_PRESENT, 0x00]), now)
        answer = box.request(bytes([uds.SECURITY_ACCESS, 0x01]), uds.SECURITY_DELAY_S + 1)
        note("response", answer.hex(" "))
        assert answer[0] == uds.SECURITY_ACCESS + 0x40
    with step("and a tester that went away instead comes back to a locked default session"):
        gone = server()
        gone.request(bytes([uds.SESSION_CONTROL, uds.EXTENDED_SESSION]), 0.0)
        answer = gone.request(bytes([uds.SECURITY_ACCESS, 0x01]), uds.S3_TIMEOUT_S + 1)
        note("meaning", uds.NRC_NAMES[answer[2]])
        assert answer[2] == uds.NRC_CONDITIONS_NOT_CORRECT


def test_a_session_that_times_out_locks_the_door_behind_it() -> None:
    """Five seconds without a word and the server is back in the default session, and locked."""
    box = unlocked(now=0.0)
    write = bytes([uds.WRITE_DATA]) + uds.DID_CHARGE_CAP_A.to_bytes(2, "big") + (500).to_bytes(2, "big")
    with step("a write while the tester is present"):
        assert box.request(write, 1.0)[0] == uds.WRITE_DATA + 0x40
    with step("tester present keeps the session alive"):
        box.request(bytes([uds.TESTER_PRESENT, 0x00]), 4.0)
        assert box.request(write, 7.0)[0] == uds.WRITE_DATA + 0x40
    with step(f"but {uds.S3_TIMEOUT_S:.0f} s of silence ends it"):
        answer = box.request(write, 7.0 + uds.S3_TIMEOUT_S + 0.1)
        note("meaning", uds.NRC_NAMES[answer[2]])
        assert answer[2] == uds.NRC_CONDITIONS_NOT_CORRECT
        assert box.session.kind == uds.DEFAULT_SESSION
        assert not box.session.unlocked


def test_tester_present_can_be_told_not_to_answer() -> None:
    """With the suppress bit set there is no response at all, which is not the same as no answer."""
    with step("tester present with the suppress bit"):
        answer = server().request(bytes([uds.TESTER_PRESENT, 0x80]))
        note("response", answer.hex(" ") or "(nothing)")
    assert answer == b""


def test_a_fault_in_the_pack_becomes_a_fault_code() -> None:
    """A cell over its ceiling is a stored code with a status byte, readable by mask."""
    box = server()
    with step("the BMS reports a cell over its ceiling"):
        box.observe(pack_v=58.0, soc=0.99, max_cell_mv=3660, max_temp_c=26.0, fault="a cell is over its ceiling")
    with step("read the stored codes"):
        answer = box.request(bytes([uds.READ_DTC, 0x02, 0xFF]))
        note("response", answer.hex(" "))
        code = int.from_bytes(answer[3:6], "big")
        note("code", f"{code:#08x}")
        note("means", uds.DTC_TEXT[code])
    assert answer[0] == uds.READ_DTC + 0x40
    assert code == uds.DTC_BY_FAULT["a cell is over its ceiling"]
    assert answer[6] == uds.STATUS_CONFIRMED


def test_clearing_a_code_whose_fault_is_still_there_brings_it_straight_back() -> None:
    """Clearing codes is a diagnostic step, not a repair, and the server must not pretend otherwise."""
    box = server()
    box.observe(pack_v=58.0, soc=0.99, max_cell_mv=3660, max_temp_c=26.0, fault="a cell is over its ceiling")
    with step("clear all codes while the cell is still over its ceiling"):
        assert box.request(bytes([uds.CLEAR_DTC, 0xFF, 0xFF, 0xFF]))[0] == uds.CLEAR_DTC + 0x40
        answer = box.request(bytes([uds.READ_DTC, 0x02, 0xFF]))
        note("codes after clearing", str((len(answer) - 3) // 4))
        assert len(answer) > 3
    with step("the fault goes away, and now clearing works"):
        box.observe(pack_v=52.0, soc=0.6, max_cell_mv=3300, max_temp_c=24.0, fault="")
        box.request(bytes([uds.CLEAR_DTC, 0xFF, 0xFF, 0xFF]))
        answer = box.request(bytes([uds.READ_DTC, 0x02, 0xFF]))
        note("codes after clearing", str((len(answer) - 3) // 4))
        assert len(answer) == 3


@pytest.mark.parametrize(
    ("request_bytes", "nrc"),
    [
        (bytes([0x31, 0x01]), uds.NRC_SERVICE_NOT_SUPPORTED),
        (bytes([uds.SESSION_CONTROL, 0x7F]), uds.NRC_SUBFUNCTION_NOT_SUPPORTED),
        (bytes([uds.SESSION_CONTROL]), uds.NRC_WRONG_LENGTH),
        (bytes([uds.READ_DATA, 0x01]), uds.NRC_WRONG_LENGTH),
        (bytes([uds.READ_DTC, 0x01, 0xFF]), uds.NRC_SUBFUNCTION_NOT_SUPPORTED),
    ],
)
def test_every_way_of_asking_wrongly_has_its_own_answer(request_bytes: bytes, nrc: int) -> None:
    """The negative response code says what was wrong, which is the difference between UDS and a shrug."""
    with step(f"send {request_bytes.hex(' ')}"):
        answer = server().request(request_bytes)
        note("response", answer.hex(" "))
        note("meaning", uds.NRC_NAMES[answer[2]])
    assert answer[0] == uds.NEGATIVE
    assert answer[2] == nrc


def test_a_short_message_crosses_the_bus_in_one_frame() -> None:
    """Seven bytes or fewer need no segmentation, and the length lives in the first nibble."""
    with step("a six byte response"):
        frames = uds.to_frames(bytes(range(6)))
        note("frames", str(len(frames)))
        note("on the wire", frames[0].hex(" "))
    assert len(frames) == 1
    assert frames[0][0] == 0x06
    assert uds.from_frames(frames) == bytes(range(6))


def test_a_long_message_is_cut_up_and_put_back_together() -> None:
    """A fault-code response longer than seven bytes travels as a first frame and consecutive ones."""
    payload = bytes(range(30))
    with step("thirty bytes out"):
        frames = uds.to_frames(payload)
        note("frames", str(len(frames)))
        note("first frame", frames[0].hex(" "))
        note("flow control from the other side", uds.flow_control(8, 10).hex(" "))
    assert frames[0][0] & 0xF0 == uds.FIRST_FRAME
    assert ((frames[0][0] & 0x0F) << 8 | frames[0][1]) == len(payload)
    assert [frame[0] & 0x0F for frame in frames[1:]] == [1, 2, 3, 4]
    with step("and the same thirty bytes come back"):
        assert uds.from_frames(frames) == payload


def test_a_consecutive_frame_out_of_order_is_an_error_and_not_a_guess() -> None:
    """A missing frame in the middle must not be stitched over: the message is broken, and says so."""
    frames = uds.to_frames(bytes(range(30)))
    with step("drop the second consecutive frame"):
        broken = [frames[0], frames[1], frames[3]]
    with pytest.raises(ValueError, match="out of order"):
        uds.from_frames(broken)
