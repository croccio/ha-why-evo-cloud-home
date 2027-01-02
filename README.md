# Why Cloud Home

<p align="center">
  <img src="custom_components/why_cloud/brand/icon.png" alt="Why Cloud" width="160">
</p>

<p align="center">
  <a href="https://github.com/croccio/ha-why-evo-cloud-home/actions/workflows/validate.yml"><img src="https://github.com/croccio/ha-why-evo-cloud-home/actions/workflows/validate.yml/badge.svg" alt="Validate"></a>
  <a href="https://github.com/croccio/ha-why-evo-cloud-home/releases"><img src="https://img.shields.io/github/v/release/croccio/ha-why-evo-cloud-home" alt="Release"></a>
  <img src="https://img.shields.io/badge/HACS-Custom-orange.svg" alt="HACS Custom">
  <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT License">
</p>

Custom **Home Assistant** integration (**Why Cloud Home**) that presses the buttons of a **Why Cloud / Why Evo**
remote (1Control) over Bluetooth Low Energy, just like the Android Auto section of the
official Why Cloud app.

No cloud account and no phone app are required at runtime: Home Assistant talks directly
to the remote through its own Bluetooth stack.

## Features

- **Four `button` entities** (`Button 1` … `Button 4`), one for each action configured on
  the remote (indices 0–3).
- **Always-on BLE connection**: the integration keeps the GATT link open, like Android
  Auto, using a direct LE connection with indications on `E2` and no periodic traffic.
  If the link drops, it reconnects on the next button press.
- **Status and diagnostics**: firmware version and a connected binary sensor. Firmware
  and status are refreshed on connect and on every press.
- **Authentication** with the remote's **8-digit PIN** (the AES key is read from the remote
  automatically) or with a **manually entered AES key** (32 hex characters).
- **Native Home Assistant entity management**: rename the buttons and show/hide them from
  the Home Assistant UI (entity settings → rename / visibility). No integration-specific
  naming or visibility options.
- **Local only**: no cloud, no telemetry.

## Requirements

- Home Assistant **2024.12** or newer with the **Bluetooth** integration enabled and a
  Bluetooth adapter (or an ESPHome Bluetooth proxy) in range of the remote.
- The remote must be **awake** while configuring: if it does not answer, press one of its
  physical buttons to wake it.
- The phone running the official app must **not** be connected to the remote at the same
  time (BLE allows a single connection).

## Installation

### HACS (recommended)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=croccio&repository=ha-why-evo-cloud-home&category=integration)

1. Open **HACS → Integrations**.
2. Click the three-dot menu → **Custom repositories**.
3. Add `https://github.com/croccio/ha-why-evo-cloud-home` with category
   **Integration**.
4. Search for **Why Cloud Home**, install it and restart Home Assistant.

> The repository is ready for submission to the default HACS store; until it is accepted,
> install it as a custom repository.

### Manual

Copy the `custom_components/why_cloud` folder into `/config/custom_components/why_cloud`,
then restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & services → Add integration** and search for **Why Cloud Home**.
2. Select the remote discovered by Home Assistant Bluetooth (the list is filtered to show
   only Why Cloud / Why Evo remotes matching the vendor advertising signature), or choose
   **Enter MAC address manually** and type it (`AA:BB:CC:DD:EE:FF`).
3. Choose the authentication method:
   - **8-digit PIN of the remote**: the integration asks the remote for its AES key and
     verifies it with an encrypted ping.
   - **AES key**: enter the 32 hexadecimal characters of the remote key.
4. Finish: four button entities are created.

To get the remote to show up while configuring, press a physical button on it so it
starts advertising.

## Entities and UI

Each configured remote creates four button entities:

| Entity | Action index |
| --- | --- |
| `Button 1` / `Pulsante 1` | 0 |
| `Button 2` / `Pulsante 2` | 1 |
| `Button 3` / `Pulsante 3` | 2 |
| `Button 4` / `Pulsante 4` | 3 |

Sensors and status entities:

| Entity | Description |
| --- | --- |
| `Firmware version` / `Versione firmware` | Remote firmware version, diagnostic |
| `Connected` / `Connesso` | Whether a BLE connection is currently open |

- **Rename**: Entity settings → rename (the integration does not force names from the
  app).
- **Hide/show**: Entity settings → **Visibility** tab, as for any Home Assistant entity.
- Button names are translated according to the Home Assistant language.

## How it works

The protocol was reconstructed by decompiling the official **Why Cloud 2.4.0** Android app
(`Why-Cloud_2.4.0_apkcube.apks`, package `it.onecontrol.and.sicecloud`):

- GATT service: `D973F2E0-B19E-11E2-9E96-0800200C9A66`
- Write characteristic: `D973F2E1-B19E-11E2-9E96-0800200C9A66`
- Indication characteristic: `D973F2E2-B19E-11E2-9E96-0800200C9A66`
- Transport framing: 2-byte TLV header `[type << 4 | seq, length]` + payload, with
  automatic fragmentation for payloads longer than 18 bytes.
- Encrypted commands: `[requestId=0x01] + AES-128-ECB/PKCS5(key, plaintext)`.
- Press action N: plaintext `[0x01, N]`, with `N` in `0..3`.
- Confirmation: indication on `E2` carrying `[0x01] + AES(status)`; `status = 0` means
  success.
- PIN key retrieval: raw command `0x90 0x02` followed by the 8-digit PIN encoded as a
  32-bit little-endian integer; the remote answers with its 16-byte AES key.

## Connection management

The integration mirrors the Android app connection parameters:

- direct LE connection (no auto-connect);
- up to 3 connection attempts: 8 s timeout for the first attempt, 15 s for the following
  ones, with a 2 s pause between attempts;
- indication descriptor enabled on `E2` and write-with-response on `E1`;
- the GATT link is left open and reused for every press, without periodic keepalive
  traffic (the Android Auto code path never disconnects it either);
- the ATT MTU is negotiated by the Bluetooth stack (Android requests 247; all frames used
  by this integration fit in the default 20-byte ATT payload).

If the link drops (for example out of range, idle timeout or because the phone app took
over), the integration does **not** reconnect in the background: like Android Auto, it
opens a new connection on the next button press. This makes button presses immediate
while the link is up and avoids useless reconnects, but it has trade-offs:

- it drains the remote battery faster;
- the official phone app cannot connect while Home Assistant holds the link;
- it occupies one BLE connection slot on the Bluetooth adapter/proxy.

## Limitations

- Programming, copying and editing remotes is **not** supported: keep using the official
  app for that.
- Battery percentage and voltage are not exposed: the official app parses a battery
  field in the system info response but never displays it, and current Why Cloud
  firmware returns 0 for that field.
- After an unexpected disconnection the status shows not connected until the next press
  (or Home Assistant restart) reopens the link.

## Troubleshooting

Enable debug logging for `custom_components.why_cloud` if you need details:

```yaml
logger:
  default: warning
  logs:
    custom_components.why_cloud: debug
```

- **Remote not found**: move it closer, press a physical button to wake it, check that
  Home Assistant Bluetooth is active and has a connectable adapter/proxy in range.
- **Cannot connect**: close the official app on the phone, move the phone away from the
  remote, wake the remote and retry.
- **PIN rejected**: check the 8-digit PIN. If the firmware does not support PIN key
  retrieval, configure the integration with the AES key instead.
- **Key rejected**: the key does not match the remote; reconfigure the integration.

Open an issue with logs here:
[Issues](https://github.com/croccio/ha-why-evo-cloud-home/issues).

## Disclaimer

This is an independent, unofficial project not affiliated with, endorsed by or supported
by 1Control S.r.l. “Why Cloud”, “Why Evo” and related names are trademarks of their
respective owners. Use at your own risk.

## License

[MIT](LICENSE)
