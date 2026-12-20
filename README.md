# envlogger — Raspberry Pi environmental data logger

Temperature, humidity, shock and vibration logged to a removable USB stick. One button, four
status LEDs, HTTPS web UI on 192.168.7.1.

**Confirmed hardware (this build)**
| Part | Interface | GPIO / pin |
|---|---|---|
| Raspberry Pi 4B (3B+ with a USB panel cable) | Ethernet only; Wi-Fi/BT disabled | — |
| DS18B20 waterproof probe | 1-Wire | GPIO4 (pin 7), 4.7 kΩ to 3V3 |
| DHT22 / AM2302 | kernel `dht11` driver | GPIO27 (pin 13), 10 kΩ to 3V3 |
| M5Stack 6-axis IMU (MPU6886) | I2C 0x68 | GPIO2/3 (pins 3/5) |
| Push button | to GND | GPIO17 (pin 11) |
| LEDs red / yellow / green / blue | active high, 330 Ω | GPIO22/23/24/25 (pins 15/16/18/22) |
| Uputronics GPS/RTC HAT (**MK2**) | UART + PPS + I2C 0x42/0x52 | GPIO14/15 (pins 8/10), GPIO18 (pin 12); `[gps] enabled = true` |
| DS3231 RTC module + CR2032 (**MK2**) | bit-banged I2C | SDA GPIO12 (32), SCL GPIO13 (33), 3V3 — single system RTC |
| BigTreeTech TFT43 V3.0 touch front panel (**MK2**, firmware in `tft43-firmware/`) | UART4 GPIO8/9 (pins 24/21) | `/dev/envlogger-tft`, 115200; 5 V from pin 4 — `docs/TFT_PROTOCOL.md` |

MK2 timestamps come from GPS+PPS with the HAT's RTC as fallback; the MK1 operator time note (`docs/SOP_TIME.md`) remains the fallback procedure.

* **Fault codes:** `docs/FAULT_CODES.md` — generated from `envlogger/faults.py`.
* **Wiring (pin by pin):** `docs/WIRING_GUIDE.md` — regenerated every release.
* **Operators:** `docs/QUICK_START.md` (one page) and `docs/SOP.md` (full procedure)
* **Deployment guide (step by step):** `docs/DEPLOYMENT_GUIDE.md` — regenerated every release.
* **Build guide (design, pin-out, LED codes):** `docs/BUILD_GUIDE.md` — regenerated every release.
* **Bill of materials:** `docs/BOM.md`
* **Time SOP (no-GPS builds):** `docs/SOP_TIME.md` · post-processing: `tools/retime.py`
* **Security design:** `docs/SECURITY.md`
* **Change log (software):** `CHANGELOG.md` · **Deployment log (field):** `docs/DEPLOYMENT_LOG.md`

## Layout
```
envlogger/          daemon package (main.py), sensors/, web/ (Flask)
config/             default envlogger.toml
system/             boot config, systemd units, udev, chrony, gpsd, nginx, sudoers, nftables, NM profile
scripts/            install.sh (idempotent, audited), verify.sh (post-reboot checks)
tools/              steps.toml (install steps + dependencies), check_order.py, gen_build_guide.py, release.sh
docs/               generated BUILD_GUIDE.md and the hand-written documents above
```

## Releasing a change
1. Make the change; add a line under `## [Unreleased]` in `CHANGELOG.md`, then move it into a
   new `## [x.y.z] - date` section.
2. `tools/release.sh x.y.z` — compiles everything, checks install-step and service ordering,
   regenerates `docs/BUILD_GUIDE.md` and `docs/DEPLOYMENT_GUIDE.md`. It refuses if the changelog lacks the version.
3. Commit `VERSION`, `CHANGELOG.md`, `docs/BUILD_GUIDE.md` together.
4. On the device: `rsync` to `/opt/envlogger`, `sudo scripts/install.sh`, reboot, `scripts/verify.sh`.

## Development without hardware
Sensors, GPIO and gpsd are optional imports; the daemon runs headless and reports errors
through the status API, so the control socket and web UI can be exercised on any Linux box:
```
export ENVLOGGER_CONFIG=$PWD/config/envlogger.toml ENVLOGGER_SETTINGS=/tmp/settings.json
python3 -m envlogger.main
```
