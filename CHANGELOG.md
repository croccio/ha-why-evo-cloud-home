# Changelog

## 0.2.7 - 2027-01-02

- Restored reliable BLE connections during setup and reconnection: each attempt now gets 15 seconds (40 seconds total), retries wait up to 5 seconds for a fresh advertisement instead of reusing a possibly stale cached device, and failed attempts no longer fail early after 8 seconds.
- Restored the persistent connection behavior from the earlier keep-connected implementation: removed the 10 second keepalive ping, refresh system info every 5 minutes and reconnect after 3 seconds on disconnection or as soon as the remote advertises again.
- Fixed disconnection handling and status updates: a disconnect callback always marks the remote as unreachable immediately, resets the refresh timer and wakes the connection loop; events arriving during an operation are no longer lost.

## 0.2.6 - 2027-01-02

- Fixed device discovery in the initial configuration step: match the remote by its manufacturer company ID 0x3F1C (Home Assistant strips the company ID bytes from the advertisement payload, so the previous prefix check never matched).

## 0.2.5 - 2027-01-02

- Fixed Home Assistant startup hanging: run the persistent connection loop as a background task instead of a regular tracked task.

## 0.2.4 - 2027-01-02

- Restored a persistent BLE connection like the official app while Android Auto is active: the GATT link stays open, a keepalive ping is sent every 10 seconds to keep the remote awake, and the link reconnects automatically on advertisements after a disconnection.
- Ignore Home Assistant's synchronous replay of cached advertisements when waiting for a fresh advertisement during reconnection.

## 0.2.3 - 2027-01-01

- Made reconnection robust like the official app: wait up to 3 seconds for a fresh advertisement, retry up to 3 connection attempts with a 2 second delay and an 8 second per-attempt timeout, and re-enable notifications on each attempt.

## 0.2.2 - 2027-01-01

- Removed the battery percentage and battery voltage sensors: the official app parses the battery field but never exposes it, and firmware 1.1.10 reports 0. Kept firmware version and reachable status sensors.

## 0.2.1 - 2027-01-01

- Config flow now lists only Why Cloud / Why Evo remotes, identified by their manufacturer data signature (`1C 3F`) or service UUID.
- Fixed system info command to use request id 20 (0x14) like the official app, restoring battery/voltage/firmware sensors.
- Matched the official app behaviour: connections are opened on demand for each press/poll and closed afterwards; removed the always-on option and periodic keepalive.
- Status binary sensor now reports whether the remote answered the last connection attempt (`Reachable`).

## 0.2.0 - 2027-01-01

- Added battery percentage sensor, battery voltage diagnostic sensor and firmware version sensor.
- Added connection status binary sensor.
- Added optional always-on BLE connection mode (configurable during setup and from integration options).
- Button presses now also refresh battery and system information on the same connection.

## 0.1.3 - 2027-01-01

- Fixed missing `InvalidPinError` export in `client.py` that prevented the config flow from loading.

## 0.1.2 - 2027-01-01

- Improved Home Assistant compatibility for config flow loading.
- Removed runtime imports of newer-only config flow types.
- Deferred Bluetooth library imports until connection time.
- Used `hass.data` instead of `entry.runtime_data` and `asyncio.wait_for` for wider HA version support.

## 0.1.1 - 2027-01-01

- Added integration brand assets (`brand/icon.png`, `dark_icon.png`, `icon@2x.png`, `dark_icon@2x.png`) from the official app icon.
- Renamed integration to Why Cloud Home.

## 0.1.0 - 2027-01-01

- Initial release.
- Added config flow with Bluetooth discovery / manual MAC and PIN or AES key authentication.
- Added four button entities to press the configured actions on Why Cloud / Why Evo remotes.
- Added protocol implementation (TLV framing, AES-128-ECB, PIN key retrieval).
