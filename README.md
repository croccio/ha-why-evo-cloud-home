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
- **On-demand or always-on BLE connection**: by default each press opens a short-lived
  connection, sends the encrypted command, waits for the acknowledgement and disconnects.
  An optional **always-on connection** keeps the BLE link open for faster presses and
  live status, sending a lightweight ping every 10 seconds so the remote stays awake; it
  can be enabled during setup or later in the integration options.
- **Status and diagnostics**: firmware version and a connected binary sensor. Firmware
  is refreshed on every press / poll; with the always-on connection it is polled
  periodically over the existing link.
- **Authentication** with the remote's **8-digit PIN** (the AES key is read from the remote
  automatically) or with a **manually entered AES key** (32 hex characters).
- **Native Home Assistant entity management**: rename the buttons and show/hide them from
  the Home Assistant UI (entity settings → rename / visibility). No integration-specific
  naming or visibility options.
- **Local only**: no cloud, no telemetry.

## Requirements

- Home Assistant **2024.12** or newer with the **Bluetooth** integration enabled and a
  Bluetooth adapter (or an ESPHome Bluetooth proxy) in range of the remote.
- The remote must be **awake** while configuring or pressing: if it does not answer, press
  one of its physical buttons to wake it. With the always-on connection enabled, the
  periodic ping keeps it awake.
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
4. Choose whether to enable the **always-on connection** (off by default), then finish:
   four button entities are created.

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

## Always-on connection

The always-on option keeps the BLE connection open and pings the remote every 10 seconds
so it does not drop the idle link after about 20 seconds. If the link still drops, the
integration reconnects automatically, retrying periodically until the remote answers.
This makes button presses immediate and keeps the `Connected` status live, but it has
trade-offs:

- it drains the remote battery faster;
- the official phone app cannot connect while Home Assistant holds the link;
- it occupies one BLE connection slot on the Bluetooth adapter/proxy.

With always-on disabled, the integration connects only for a button press or for the
periodic firmware/system-info poll (every 6 hours), then disconnects immediately.

## Limitations

- Programming, copying and editing remotes is **not** supported: keep using the official
  app for that.
- Battery percentage and voltage are not exposed: the official app parses a battery
  field in the system info response but never displays it, and current Why Cloud
  firmware returns 0 for that field.
- With the always-on connection disabled, each press needs a BLE connection, so it takes
  a moment and fails if the remote is asleep, out of range or connected to the phone.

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
