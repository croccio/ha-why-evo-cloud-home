"""Wire protocol for the Why Cloud / Why Evo Bluetooth remote.

This module is pure Python (apart from ``cryptography``, which is bundled with
Home Assistant) and knows nothing about Bluetooth or Home Assistant.  It
implements the framing and AES layer extracted from the official Android app
(Why Cloud 2.4.0, package ``it.onecontrol.and.sicecloud``).
"""

from __future__ import annotations

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

# Request id used by the app for most encrypted commands.
REQUEST_ID = 0x01
# The system info command (0xFF) is sent with request id 20 in the app.
REQUEST_ID_SYSTEM_INFO = 0x14

# Encrypted commands (first plaintext byte).
CMD_PRESS_ACTION = 0x01
CMD_PING = 0x0C
CMD_SYSTEM_INFO = 0xFF

# The device reports battery voltage in millivolts (2 bytes, little endian).
# These limits are used to convert it to an approximate percentage.
BATTERY_LOW_MV = 1800
BATTERY_HIGH_MV = 3200

# Raw (unencrypted) security commands.
RAW_COMMAND_ID = 0x90
RAW_CMD_GET_KEY = 0x02

# 0x90 responses with these status bytes mean pairing / security problems.
AUTH_ERROR_STATUSES = frozenset({0xCD, 0xCE, 0xCF, 0xD0})

MAX_SINGLE_PAYLOAD = 18  # 20 byte ATT payload - 2 byte TLV header
FRAGMENT_CHUNK_SIZE = 16  # 18 byte fragment payload - 2 byte fragment header

TLV_TYPE_SIMPLE = 0x0
TLV_TYPE_SIMPLE_ADDRESSED = 0x1
TLV_TYPE_SIMPLE_WITH_ACK = 0x2
TLV_TYPE_SIMPLE_ADDRESSED_WITH_ACK = 0x3
TLV_TYPE_FRAGMENTED = 0x4
TLV_TYPE_FRAGMENTED_ADDRESSED = 0x5
TLV_TYPE_FRAGMENTED_WITH_ACK = 0x6
TLV_TYPE_FRAGMENTED_ADDRESSED_WITH_ACK = 0x7
TLV_TYPE_ACK = 0x8
TLV_TYPE_ACK_ADDRESSED = 0x9


class ProtocolError(Exception):
    """Unexpected data from the remote."""


class InvalidPinError(ProtocolError):
    """The 8 digit PIN was rejected by the remote."""


class InvalidKeyError(ProtocolError):
    """The AES key is wrong or the remote refused the command."""


class DeviceError(ProtocolError):
    """The remote answered with a non-zero status."""

    def __init__(self, status: int) -> None:
        super().__init__(f"Device status {status}")
        self.status = status


# ---------------------------------------------------------------------------
# TLV framing
# ---------------------------------------------------------------------------


def encode_frames(payload: bytes) -> list[bytes]:
    """Wrap a payload in one or more TLV frames ready for GATT writes."""
    if len(payload) <= MAX_SINGLE_PAYLOAD:
        return [bytes([TLV_TYPE_SIMPLE << 4, len(payload)]) + payload]

    chunks = [
        payload[i : i + FRAGMENT_CHUNK_SIZE]
        for i in range(0, len(payload), FRAGMENT_CHUNK_SIZE)
    ]
    if len(chunks) > 0xFF:
        raise ProtocolError("Payload too large")
    frames = []
    total = len(chunks)
    for index, chunk in enumerate(chunks):
        body = bytes([total, index]) + chunk
        frames.append(
            bytes([TLV_TYPE_FRAGMENTED << 4, len(body)]) + body
        )
    return frames


class FrameAssembler:
    """Reassemble TLV frames received through GATT notifications."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._fragments: dict[int, dict[int, bytes]] = {}

    def feed(self, data: bytes) -> list[bytes]:
        self._buffer.extend(data)
        completed: list[bytes] = []

        while len(self._buffer) >= 2:
            header = self._buffer[0]
            length = self._buffer[1]
            if len(self._buffer) < 2 + length:
                break
            payload = bytes(self._buffer[2 : 2 + length])
            del self._buffer[: 2 + length]

            frame_type = header >> 4
            seq = header & 0x0F

            if frame_type in (
                TLV_TYPE_SIMPLE,
                TLV_TYPE_SIMPLE_ADDRESSED,
                TLV_TYPE_SIMPLE_WITH_ACK,
                TLV_TYPE_SIMPLE_ADDRESSED_WITH_ACK,
            ):
                completed.append(payload)
            elif frame_type in (
                TLV_TYPE_FRAGMENTED,
                TLV_TYPE_FRAGMENTED_ADDRESSED,
                TLV_TYPE_FRAGMENTED_WITH_ACK,
                TLV_TYPE_FRAGMENTED_ADDRESSED_WITH_ACK,
            ):
                if length < 2:
                    continue
                total = payload[0]
                index = payload[1]
                chunk = payload[2:]
                if total == 0:
                    continue
                fragments = self._fragments.setdefault(seq, {})
                fragments[index] = chunk
                if len(fragments) >= total and all(
                    i in fragments for i in range(total)
                ):
                    completed.append(
                        b"".join(fragments[i] for i in range(total))
                    )
                    self._fragments.pop(seq, None)
            elif frame_type in (TLV_TYPE_ACK, TLV_TYPE_ACK_ADDRESSED):
                # Pure acknowledgements carry no application payload.
                continue

        return completed


# ---------------------------------------------------------------------------
# AES-128-ECB / PKCS7
# ---------------------------------------------------------------------------


def _aes_encrypt(key: bytes, data: bytes) -> bytes:
    if len(key) != 16:
        raise ProtocolError("AES key must be 16 bytes")
    padder = padding.PKCS7(128).padder()
    padded = padder.update(data) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return encryptor.update(padded) + encryptor.finalize()


def _aes_decrypt(key: bytes, data: bytes) -> bytes:
    if len(key) != 16:
        raise ProtocolError("AES key must be 16 bytes")
    if not data or len(data) % 16 != 0:
        raise ProtocolError("Invalid encrypted payload length")
    decryptor = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    padded = decryptor.update(data) + decryptor.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    return unpadder.update(padded) + unpadder.finalize()


# ---------------------------------------------------------------------------
# Application payloads
# ---------------------------------------------------------------------------


def encrypt_command(
    key: bytes, plaintext: bytes, request_id: int = REQUEST_ID
) -> bytes:
    """Return the application payload for an encrypted command."""
    return bytes([request_id]) + _aes_encrypt(key, plaintext)


def encode_press_action(key: bytes, action: int) -> bytes:
    """Build the payload that presses action 0..3 on the remote."""
    if action not in range(4):
        raise ValueError("Action must be between 0 and 3")
    return encrypt_command(key, bytes([CMD_PRESS_ACTION, action]))


def encode_ping(key: bytes) -> bytes:
    """Build a harmless encrypted command used to validate the key."""
    return encrypt_command(key, bytes([CMD_PING]))


def encode_system_info(key: bytes) -> bytes:
    """Build the encrypted system info request (battery, firmware, etc.)."""
    return encrypt_command(
        key, bytes([CMD_SYSTEM_INFO]), request_id=REQUEST_ID_SYSTEM_INFO
    )


def parse_encrypted_response(
    key: bytes, payload: bytes, request_id: int = REQUEST_ID
) -> tuple[int, bytes]:
    """Decode an encrypted response payload into (status, data)."""
    if not payload:
        raise ProtocolError("Empty response")
    if len(payload) == 2 and payload[1] in AUTH_ERROR_STATUSES:
        raise InvalidKeyError(f"Security error 0x{payload[1]:02X}")
    if payload[0] != request_id:
        raise ProtocolError(f"Unexpected request id 0x{payload[0]:02X}")
    try:
        plaintext = _aes_decrypt(key, payload[1:])
    except Exception as err:  # noqa: BLE001 - wrong key or malformed data
        raise InvalidKeyError("Unable to decrypt response") from err
    if not plaintext:
        raise ProtocolError("Empty decrypted response")
    return plaintext[0], plaintext[1:]


def encode_raw_get_key(pin: str) -> bytes:
    """Build the raw 0x90 0x02 command that returns the device AES key."""
    pin_bytes = pin.encode("ascii")
    if len(pin_bytes) != 8 or not pin_bytes.isdigit():
        raise ValueError("PIN must be 8 digits")
    pin_value = int(pin)
    return bytes([RAW_COMMAND_ID, RAW_CMD_GET_KEY]) + pin_value.to_bytes(
        4, "little"
    )


def parse_raw_key_response(payload: bytes) -> bytes:
    """Parse a raw 0x90 response and return the 16 byte key."""
    if len(payload) < 2 or payload[0] != RAW_COMMAND_ID:
        raise ProtocolError("Not a raw 0x90 response")
    status = payload[1]
    if status != 0:
        raise InvalidPinError(f"PIN rejected with status 0x{status:02X}")
    data = payload[2:]
    if len(data) != 16:
        raise ProtocolError(f"Unexpected key length {len(data)}")
    return data


def parse_key(value: str) -> bytes:
    """Parse a 32 character hex key (separators are ignored)."""
    cleaned = value.strip().replace(":", "").replace("-", "").replace(" ", "")
    if len(cleaned) != 32:
        raise ValueError("Key must be 32 hexadecimal characters")
    try:
        return bytes.fromhex(cleaned)
    except ValueError as err:
        raise ValueError("Key contains non-hexadecimal characters") from err


def parse_system_info(data: bytes) -> dict[str, object]:
    """Parse the response data of the 0xFF system info command.

    ``data`` is the decrypted payload after the status byte, matching the
    layout parsed by the official app:
    serial (4), battery mV (2), maxActions (1), clonedMask (1),
    production epoch (4), version major/minor/patch (3), name (rest).
    """
    if len(data) < 15:
        raise ProtocolError("System info response too short")

    serial = int.from_bytes(data[0:4], "little")
    battery_mv = int.from_bytes(data[4:6], "little")
    max_actions = data[6]
    cloned_mask = data[7]
    production = int.from_bytes(data[8:12], "little")
    version = f"{data[12]}.{data[13]}.{data[14]}"
    name = data[15:].split(b"\x00", 1)[0].decode("utf-8", "ignore")

    return {
        "serial": serial,
        "battery_mv": battery_mv,
        "battery_percent": battery_mv_to_percent(battery_mv),
        "max_actions": max_actions,
        "cloned_mask": cloned_mask,
        "production": production,
        "version": version,
        "name": name,
    }


def battery_mv_to_percent(battery_mv: int) -> int | None:
    """Convert the reported battery voltage to an approximate percentage.

    Firmware that does not provide a battery reading reports 0; in that case
    the value is unknown instead of a misleading 0%.
    """
    if battery_mv <= 0:
        return None
    if battery_mv <= BATTERY_LOW_MV:
        return 0
    if battery_mv >= BATTERY_HIGH_MV:
        return 100
    return round(
        (battery_mv - BATTERY_LOW_MV)
        / (BATTERY_HIGH_MV - BATTERY_LOW_MV)
        * 100
    )
