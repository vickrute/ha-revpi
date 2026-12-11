# Revolution Pi for Home Assistant (`revpi_gpio`)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=vickrute&repository=ha-revpi&category=integration)
[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Industrial-grade Home Assistant integration for **KUNBUS Revolution Pi** controllers and expansion modules, built on `revpimodio2` with event-driven updates (`local_push`), automatic PiCtory topology discovery, and industrial safety guarantees.

---

## Features

- **Automatic PiCtory Discovery**: Reads your PiCtory `config.rsc` and automatically registers the base controller and all attached I/O expansion modules as structured devices in the Home Assistant Device Registry (`via_device` hierarchy).
- **Industrial Safety First**:
  - **No output writes on startup**: `switch` entities never write to hardware during initialization, preventing unintended actuation of boilers, chillers, pumps, or contactors when Home Assistant restarts.
  - **Clean lifecycle management**: Hooks `EVENT_HOMEASSISTANT_STOP` to call `rpi.exit()`, cleanly releasing `/dev/piControl0` and background I/O threads.
  - **Thread-safe event loop dispatch**: Hardware edge callbacks (`reg_event`) marshal state updates safely to Home Assistant's event loop via `call_soon_threadsafe`.
  - **Direct O(1) I/O access**: Reads and writes directly via `rpi.io[name]`.
- **Full Signal Coverage**:
  - Digital Inputs (`I_*`, `DI_*`) → `binary_sensor` (event-driven, zero polling)
  - Digital Outputs (`O_*`, `DO_*`) → `switch` (async, bidirectional)
  - Analog Inputs (`AI_*`) → `sensor` (mV / uA)
  - Analog Outputs (`AO_*`) → `number` (0–10 V in mV)
  - PWM Outputs (`PwmDutycycle_*`) → `number` (0–100%)
  - Pulse Counters (`Counter_*`) → `sensor` (`state_class: total_increasing`)
- **Built-in Hardware Diagnostics**:
  - Base controller: bus cycle time (`RevPiIOCycle` in ms), status register (`RevPiStatus`), and CPU temperature (°C).
  - Expansion modules: per-module status sensors (`Status_*`) exposing power failure and overtemperature attributes.
- **Stable Entity IDs**: Preserves PiCtory signal identifiers as `unique_id` (`I_1`, `O_11`, `Status_DIO01`, etc.) for seamless upgrades.

---

## Screenshots

### Base Controller & Connected Expansion Modules (`via_device` hierarchy)

![Revolution Pi Connect device page in Home Assistant showing diagnostics and connected expansion modules](docs/images/revpi-connect-device.png)

---

## Supported Hardware

| Category | Modules |
|---|---|
| **Base Controllers** | RevPi Core, RevPi Core 4, RevPi Connect, RevPi Connect 4, RevPi Compact, RevPi Flat |
| **Expansion I/O** | RevPi DIO, RevPi DI, RevPi DO, RevPi AIO, RevPi MIO |
| **Virtual Modules** | ModbusRTU Master, ModbusTCP Master, ModbusTCP Slave |

---

## Prerequisites

1. A Revolution Pi running PiCtory with a valid `config.rsc` (typically `/etc/revpi/config.rsc` or mounted into Home Assistant at `/config/revpi/config.rsc`).
2. Access to `/dev/piControl0` from the Home Assistant runtime:
   - **Docker / Container**: pass `--device /dev/piControl0:/dev/piControl0` and mount `/etc/revpi/config.rsc:/config/revpi/config.rsc:ro` (or `/etc/revpi:/etc/revpi:ro`).
   - **Host / Core**: ensure the Home Assistant user has read/write permissions on `/dev/piControl0`.

---

## Installation

### Option 1 — HACS (Recommended)

1. Open **HACS** in Home Assistant → **Integrations** → top-right menu (`⋮`) → **Custom repositories**.
2. Add repository URL: `https://github.com/vickrute/ha-revpi` with category **Integration**.
3. Search for **Revolution Pi** and click **Download**.
4. Restart Home Assistant.

### Option 2 — Manual Installation

1. Copy `custom_components/revpi_gpio/` into your Home Assistant `/config/custom_components/revpi_gpio/` directory.
2. Restart Home Assistant.

---

## Configuration

This integration is configured via the Home Assistant UI (**Config Flow**):

1. Go to **Settings → Devices & Services → Add Integration**.
2. Search for **Revolution Pi**.
3. Configure:
   - **PiCtory `config.rsc` path**: defaults to `/config/revpi/config.rsc` (falls back to `/etc/revpi/config.rsc`).
   - **Autodiscovery**: enabled by default to expose all exported PiCtory I/O signals.
   - **Device names filter** *(optional)*: comma-separated list of PiCtory device names (e.g., `dio01, mio01`) if you only want to expose specific modules.

---

## Architecture & Development

```text
custom_components/revpi_gpio/
├── __init__.py        # Entry setup, unload, and clean shutdown hook
├── config_flow.py     # UI configuration and options flow
├── const.py           # Domain, platforms, and KUNBUS product ID map
├── hub.py             # revpimodio2 wrapper, PiCtory parser, thread-safe events
├── binary_sensor.py   # Digital inputs (I_*, DI_*)
├── switch.py          # Digital outputs (O_*, DO_*) — zero startup writes
├── sensor.py          # Analog inputs, counters, and hardware diagnostics
├── number.py          # Analog outputs and PWM duty cycles
├── update.py          # Firmware/module status helpers
├── manifest.json      # HA metadata and revpimodio2 dependency
└── translations/      # English and Spanish UI strings
```

### Local Validation

```bash
python -m compileall custom_components/revpi_gpio
```

GitHub Actions automatically runs `home-assistant/actions/hassfest`, `hacs/action`, and Python syntax checks on every push and pull request.

---

## Troubleshooting

- **`/dev/piControl0` permission denied**: Verify container device mapping (`--device /dev/piControl0`) or udev permissions on the host.
- **Missing entities**: Check in PiCtory that the signal has `Export` enabled and that you saved and reset the driver (`piTest -x`) after editing PiCtory.
- **No `config.rsc` found**: Mount `/etc/revpi/config.rsc` into `/config/revpi/config.rsc` (read-only) and specify that path in the integration config flow.

---

## License

Released under the [MIT License](LICENSE).
