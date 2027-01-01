"""Unit tests for the pure protocol helpers (run with pytest)."""

from __future__ import annotations

import pytest

from custom_components.why_cloud.protocol import (
    FrameAssembler,
    InvalidKeyError,
    InvalidPinError,
    encode_frames,
    encode_press_action,
    encode_raw_get_key,
    parse_encrypted_response,
    parse_key,
    parse_raw_key_response,
    parse_system_info,
    battery_mv_to_percent,
    encode_system_info,
)

KEY = bytes.fromhex("00112233445566778899aabbccddeeff")


def test_parse_key_accepts_separators() -> None:
    assert parse_key("00:11:22:33:44:55:66:77:88:99:AA:BB:CC:DD:EE:FF") == KEY
    assert parse_key("00112233445566778899aabbccddeeff") == KEY


def test_parse_key_rejects_bad_length() -> None:
    with pytest.raises(ValueError):
        parse_key("0011")


def test_simple_frame() -> None:
    frames = encode_frames(b"\x01\x02\x03")
    assert frames == [b"\x00\x03\x01\x02\x03"]


def test_fragmented_frames_roundtrip() -> None:
    payload = bytes(range(40))
    frames = encode_frames(payload)
    assert len(frames) == 3

    assembler = FrameAssembler()
    out: list[bytes] = []
    for frame in frames:
        out.extend(assembler.feed(frame))
    assert out == [payload]


def test_assembler_handles_concatenated_notifications() -> None:
    assembler = FrameAssembler()
    assert assembler.feed(b"\x00\x02\xAA\xBB\x00\x01\xCC") == [b"\xAA\xBB", b"\xCC"]


def test_raw_key_request() -> None:
    assert encode_raw_get_key("00001234") == b"\x90\x02\xd2\x04\x00\x00"


def test_raw_key_response() -> None:
    assert parse_raw_key_response(b"\x90\x00" + KEY) == KEY
    with pytest.raises(InvalidPinError):
        parse_raw_key_response(b"\x90\x01" + KEY)


def test_press_and_response_roundtrip() -> None:
    from custom_components.why_cloud.protocol import encrypt_command

    payload = encode_press_action(KEY, 2)
    assert payload[0] == 0x01
    assert len(payload) == 17

    response = encrypt_command(KEY, b"\x00")
    assert parse_encrypted_response(KEY, response) == (0, b"")


def test_encrypted_response_auth_error() -> None:
    with pytest.raises(InvalidKeyError):
        parse_encrypted_response(KEY, b"\x01\xd0")


def test_system_info_request_id() -> None:
    payload = encode_system_info(KEY)
    assert payload[0] == 0x14
    assert len(payload) == 17


def test_battery_percent() -> None:
    assert battery_mv_to_percent(0) is None
    assert battery_mv_to_percent(1700) == 0
    assert battery_mv_to_percent(1800) == 0
    assert battery_mv_to_percent(2500) == 50
    assert battery_mv_to_percent(3200) == 100
    assert battery_mv_to_percent(3300) == 100


def test_parse_system_info() -> None:
    data = (
        (123456).to_bytes(4, "little")
        + (2950).to_bytes(2, "little")
        + bytes([4, 3])
        + (1700000000).to_bytes(4, "little")
        + bytes([1, 2, 3])
        + b"Why Cloud\x00"
    )
    info = parse_system_info(data)
    assert info["serial"] == 123456
    assert info["battery_mv"] == 2950
    assert info["battery_percent"] == 82
    assert info["max_actions"] == 4
    assert info["cloned_mask"] == 3
    assert info["production"] == 1700000000
    assert info["version"] == "1.2.3"
    assert info["name"] == "Why Cloud"
