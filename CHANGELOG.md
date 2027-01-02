# Changelog

## 0.3.4 - 2027-01-02

- Changed the keepalive ping interval to 15 seconds to keep a safer margin below the remote's ~20 second idle timeout.

## 0.3.3 - 2027-01-02

- Changed the keepalive ping interval from 10 to 18 seconds to reduce traffic while staying below the remote's ~20 second idle timeout.

## 0.3.2 - 2027-01-02

- Reactivated the 10 second encrypted ping and the background keepalive loop: the link is pinged every 10 seconds to keep the remote awake and reconnects automatically if it drops.

## 0.3.1 - 2027-01-02

- Removed background and periodic reconnection: like Android Auto, if the BLE link drops the integration does not reconnect by itself and opens a new connection only on the next button press.
- Removed the periodic coordinator polling (previous 5 minute refresh), so the integration only connects at startup and on demand.

## 0.3.0 - 2027-01-02

- Mirrored the official Android app's BLE connection parameters: direct LE connection, up to 3 attempts (8 s first attempt, 15 s following attempts, 2 s pause between attempts), indications on `E2`, write-with-response on `E1`.
- Removed the periodic ping traffic: the GATT link is left open and reused like Android Auto; if it drops, the integration reconnects after 3 seconds and retries every 10 seconds.
- Documented that BlueZ/bleak negotiates the ATT MTU automatically (Android requests 247; all integration frames fit within the minimum ATT payload).

## 0.2.9 - 2027-01-02

- The always-on connection is now the only mode: removed the on/off choice during setup and the integration options flow.

## 0.2.8 - 2027-01-02

- Fixed the always-on connection dropping every ~20 seconds: the integration now sends a lightweight encrypted ping every 10 seconds to keep the remote awake.
- Added a background keepalive task that reconnects automatically when the link is lost, retries periodically until the remote answers and refreshes system info on reconnect, without blocking Home Assistant startup.

## 0.2.7 - 2027-01-02

- Restored the optional **always-on connection** flag from 0.2.0, selectable during setup and in the integration options; when disabled, connections are opened on demand.
- Restored the 0.2.0 Bluetooth connection handling: persistent session managed by the coordinator, 20 second connection timeout, up to 2 attempts, 3 second reconnect delay and system info refresh every 5 minutes for always-on connections (6 hour poll otherwise).
- Removed the 10 second keepalive ping and the dedicated background connection loop; restored the `Connected` binary sensor based on the actual BLE link.
- Kept the 0.2.6 discovery filter (manufacturer company ID `0x3F1C`), the system info request id `0x14` and the removal of the misleading battery sensors.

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
