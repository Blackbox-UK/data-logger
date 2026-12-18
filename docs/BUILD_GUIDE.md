# Environmental Data Logger — Build Guide

**Firmware version 0.7.0** · generated 2026-12-18 18:32 UTC from repository state.
This document is regenerated on every release by `tools/release.sh`; do not edit by hand.
Ordering of install steps and service start-up was verified by `tools/check_order.py`
(OK; install order: install_packages -> display_venv -> create_users -> install_app -> boot_config -> time_services -> usb_automount -> sudoers -> web -> systemd_enable -> network_static -> firewall; service order: envlogger-gpsconf.service -> envlogger-usb.service -> envlogger.service -> envlogger-web.service).

**Build profile: `gps`** — Uputronics GPS/RTC HAT fitted; timestamps disciplined by GPS+PPS.

## 0. Hardware summary (this build)
| Part | Fitted | Interface | GPIO (pin) |
|---|---|---|---|
| Raspberry Pi 3B+ (also runs on 4B / 2B) | yes | Ethernet only, radios disabled | — |
| DS18B20 waterproof probe | yes | 1-Wire | 4 (7) |
| DHT22 / AM2302 | yes | kernel dht11 driver | 27 (13) |
| M5Stack 6-axis IMU (MPU6886) | yes | I2C 0x68 | 2/3 (3/5) |
| Push button | yes | to GND | 17 (11) |
| LEDs red / yellow / green / blue | yes | active high | 22/23/24/25 |
| Uputronics GPS/RTC HAT | yes (MK2) | UART, PPS, I2C 0x42/0x52 | 14/15, 18 |
| DS3231 RTC module (battery, CR2032) | yes | bit-banged I2C (0x68 — same as IMU, so own bus) | SDA 12 (32), SCL 13 (33) |
| 3.12" 256×64 OLED (SSD1322, 4-wire SPI) | yes | SPI0 | MOSI 10, SCLK 11, CS 8, DC 5, RST 6 |
| M5Stack ENV III (SHT30 + QMP6988) | no (optional) | I2C 0x44/0x70 | 2/3 |

## 1. What it does
Raspberry Pi logger (4B, 3B/3B+, or 2B — see *Supported boards* in the deployment guide) recording temperature (DS18B20 probe + DHT22), humidity (DHT22), shock and vibration (MPU6886 at 500 Hz, ±16 g)
with GPS/PPS-disciplined timestamps, to a removable USB stick. One button, four status
LEDs (red, yellow, green, blue), a web interface on a fixed IP for setup and download. No radios.

## 2. Hardware

### 2.1 Pin allocation (all via the GPS HAT's stacking header)
| Function | GPIO | Header pin | Connects to |
|---|---|---|---|
| 3V3 | — | 1 | DS18B20 VDD + 1-Wire pull-up; DHT22 VCC + pull-up |
| 5V | — | 2, 4 | Grove red wire (IMU), GPS HAT super-caps |
| GND | — | 6, 9, 14, 20, 25, 30, 34, 39 | All sensors, button |
| I2C1 SDA / SCL | 2 / 3 | 3 / 5 | GPS 0x42, RTC 0x52, MPU6886 0x68 (Grove white = SDA, yellow = SCL) |
| 1-Wire | 4 | 7 | DS18B20 data (yellow) + 4.7 kΩ to 3V3 |
| DHT22 data | 27 | 13 | DHT22 DATA + 10 kΩ to 3V3 (omit if the module has one) |
| UART TXD / RXD | 14 / 15 | 8 / 10 | GPS HAT (do not connect anything else) |
| PPS | 18 | 12 | GPS HAT time pulse (do not connect anything else) |
| Button | 17 | 11 | Momentary switch to GND (internal pull-up) |
| LED red | 22 | 15 | 330 Ω → red LED anode; cathode → GND |
| LED yellow | 23 | 16 | 330 Ω → yellow LED anode; cathode → GND |
| LED green | 24 | 18 | 330 Ω → green LED anode; cathode → GND |
| LED blue | 25 | 22 | 330 Ω → blue LED anode; cathode → GND |
| RTC SDA / SCL | 12 / 13 | 32 / 33 | DS3231 module, **3V3 supply**, its own pull-ups; charging diode removed for a CR2032 |
| OLED SPI | 10 / 11 / 8 | 19 / 23 / 24 | MOSI / SCLK / CS (CE0) — SSD1322 module, **5 V supply, 3V3 logic**; links R5+R8 closed, R6+R7 open |
| OLED DC / RST | 5 / 6 | 29 / 31 | data/command and reset |
| Reserved | 0, 1 | 27, 28 | HAT ID EEPROM — leave unconnected |

Four discrete LEDs, active high (`led_active_high = True`): GPIO high lights the LED. Order them
on the panel **red · yellow · green · blue** and label them **FAULT · CLOCK NOT SET · READY · LOGGING**; label the
button **RUN / STOP — hold 3 s to shut down** and the USB socket **ENVLOG exFAT — remove only when READY+LOGGING flash**.

### 2.2 Construction sequence
1. Fit heatsinks. Plug the **pass-through** terminal-block breakout (female below, male pins above)
   onto the Pi; all sensor, button, LED and OLED wiring goes to its terminals.
2. Fit the 20 mm standoffs from the HAT box and seat the GPS HAT on the breakout's top pins using
   the header with the embossed S, logo up, LEDs and SMA visible. The HAT must not sit on any tall
   component; check ~8 mm clearance.
3. Solder a small breakout (or use a terminal-block HAT) carrying: the 4.7 kΩ pull-up between
   GPIO4 and 3V3; three 330 Ω resistors, one per LED; screw terminals for the button and
   DS18B20. Keep the 1-Wire lead under 3 m or use shielded cable.
4. Wire the IMU's Grove lead to 5V / GND / SDA / SCL.
   The IMU cable should be as short as practical (I2C at 400 kHz; keep under 1 m).
   DHT22: VCC → 3V3, GND → GND, DATA → GPIO27 with 10 kΩ to 3V3; lead ≤ 1 m.
5. Mount the enclosure: Pi on standoffs, glands for DS18B20/DHT22/IMU/power/antenna,
   panel-mount RJ45 and USB coupler, LEDs and button on the lid.
6. The IMU unit must be bolted or hard-taped to the test article, not to the enclosure. The DHT22
   must sit outside the warm air around the Pi (external, shaded, on a lead) — inside the box it
   would read the Pi's heat, several degrees high and correspondingly low in %RH.
7. Antenna: active patch with sky view; SMA to the HAT.
8. Power: USB-C from the official PSU or a 5.1 V/3 A buck; add the optional UPS if clean
   shutdown on power loss is required.

### 2.3 Bill of materials
## Confirmed hardware (this build)
| # | Item | Notes |
|---|------|-------|
| 1 | Raspberry Pi 3B+ (the software also runs on a 4B or a 2B) | micro-USB 5 V 2.5 A supply |
| 2 | Waterproof DS18B20 probe + 4.7 kΩ resistor ("extras" kit) | 1-Wire on GPIO4 |
| 3 | DHT22 / AM2302 humidity-temperature sensor (3-pin module with pull-up, or bare sensor + 10 kΩ) | GPIO27 via kernel dht11 driver |
| 4 | M5Stack 6-Axis IMU Unit (MPU6886) | I2C 0x68, Grove |
| 5 | **MK2** Uputronics GPS/RTC Expansion Board (V6.x) | u-blox M8, RV-3028 RTC, PPS on GPIO18; stacks on the pass-through breakout with the 20 mm standoffs supplied. Needs #6 and #16 |
| 5a | **MK2** DS3231 + AT24C32 RTC module (ZS-042 type) + CR2032 | Own bit-banged I2C bus on GPIO12/13 (0x68 clashes with the IMU). **Remove the charging diode** for a CR2032, or use a LIR2032. Years of holdover; the HAT's RV-3028 is left unused |
| 5b | **MK2** 3.12" 256×64 OLED module, SSD1322, 4-wire SPI (e.g. "M312-25664-16" type, NHD-3.12-25664UC, DM-OLED312-640) | 7 wires: **5 V**, GND, CLK, SDA, CS, DC, RES on its 16-pin header (1 GND, 2 VCC, 4 CLK, 5 SDA, 14 DC, 15 RES, 16 CS). Ships as 8080 parallel: re-solder links to R5+R8 closed / R6+R7 open for 4-wire SPI |
| 5a | *(optional, not fitted)* M5Stack ENV III Unit (SHT30 + QMP6988) | `[env3] enabled = true` adds humidity/pressure on I2C 0x44/0x70 |

## Extra parts needed
| # | Item | Why | Qty |
|---|------|-----|-----|
| 6 | **MK2** Active GPS antenna, 3 V, SMA (e.g. 28 dB, 5 m) | HAT has no onboard antenna | 1 |
| 7 | Industrial / high-endurance USB flash drive, 32–128 GB | Log storage; formatted exFAT, label `ENVLOG`. Buy two so one is always ready | 2 |
| 8 | **Pass-through** terminal-block breakout (female 2×20 below, male 2×20 above, screw terminals) | Sits between Pi and GPS HAT; carries sensors, button, LEDs, OLED | 1 |
| 9 | Grove → female-Dupont/breakout cable | IMU to the header | 1 (2 + hub if ENV III fitted) |
| 10 | Discrete 5 mm LEDs: red, yellow, green, blue + four panel-mount holders | Status (fit in that order) | 4 |
| 11 | Resistors 330 Ω (×4; 150 Ω for the blue if dim), 4.7 kΩ (×1 if not in kit), 10 kΩ (×1 if DHT22 is a bare sensor) | LED current limit; 1-Wire and DHT22 pull-ups | 6 |
| 12 | IP67 momentary push button, 16 mm, NO | Start/stop/shutdown | 1 |
| 13 | IP65/66 ABS or die-cast enclosure with mounting flanges, ~200×120×75 mm | Field housing | 1 |
| 14 | Cable glands M12 (×4–5) | DS18B20, DHT22, IMU, power (+ antenna) | 5 |
| 15 | Panel-mount RJ45 (IP67) and USB-A (IP67) couplers | Laptop connection and stick access without opening the box | 1 each |
| 16 | **MK2** Panel-mount SMA bulkhead | | 1 |
| 17 | Power: official 5.1 V 3 A USB-C PSU **or** 9–36 V → 5 V 3 A buck converter + panel-mount USB-C / screw terminals | Field power from vehicle/plant supply | 1 |
| 18 | Optional: UPS HAT/PiJuice-style supercap board or small 12 V SLA + buck | Clean shutdown on power loss (otherwise rely on read-only root) | 1 |
| 19 | M2.5 standoffs and screws (enclosure mounting; 11 mm set for the GPS HAT later) | | kit |
| 20 | Passive heatsink for the Pi 3B+ SoC | Enclosure has no airflow | 1 |
| 21 | Rigid IMU mounting plate (aluminium, 30×30 mm) + M3 screws, or industrial double-sided tape | IMU must be rigidly coupled to the test article | 1 |
| 22 | Cat5e/6 patch lead, 2 m | Laptop | 1 |
| 23 | Cable ties, adhesive mounts, DIN-rail clips (optional) | | — |
| 24 | Label printer / engraved label: unit ID, IP 192.168.7.1, LED codes | Field usability | — |

## Consumables / tools
Soldering iron, heat-shrink, silicone sealant for glands, USB-C cable, laptop with SSH client and Raspberry Pi Imager, SD card 16 GB+ (A1/A2 class, industrial preferred).

## 3. Software install
Steps are listed in dependency order. Steps marked **(automated)** are performed by
`scripts/install.sh` in exactly this order; **(manual)** steps are yours.


### 3.1 Flash Raspberry Pi OS Lite (64-bit) **(manual)**
*Phase: 1. Prepare*

Use Raspberry Pi Imager with **Raspberry Pi OS Lite, Bookworm or later** — the 64-bit image for a
Pi 3B/3B+/4B (or Pi 2B v1.2), the **32-bit** image for a Pi 2B v1.1 (BCM2836, 32-bit only).
In the OS customisation dialog: hostname `envlogger`, username **`logger`** (the guides, `deploy.sh`
and `install.sh` assume this account) with a strong password, enable SSH with
**password authentication**, leave Wi-Fi unconfigured.
Boot the Pi once on a normal network (DHCP via Ethernet) and confirm you can SSH in.


### 3.2 Update the OS while it still has internet **(manual)**
*Phase: 1. Prepare · requires: flash_os*

```
sudo apt update && sudo apt full-upgrade -y && sudo reboot
```
This must happen **before** the static-IP and firewall steps, which remove internet access.


### 3.3 Assemble the hardware **(manual)**
*Phase: 2. Hardware*

Follow the wiring table and construction notes in the *Hardware* section of this guide.
MK2 stack: Pi → pass-through breakout (sensors, button, LEDs, OLED) → GPS HAT on 20 mm standoffs.
Do this with the Pi **powered off**. LEDs: long leg (anode) to the resistor and GPIO, short leg to GND.


### 3.4 Copy the release tarball to the Pi and run the installer **(manual)**
*Phase: 3. Software install · requires: first_update*

With WinSCP, drag `envlogger-<version>.tar.gz` into `/home/logger`. Then in PuTTY:
```
sudo mkdir -p /opt/envlogger
sudo tar xzf ~/envlogger-<version>.tar.gz --strip-components=1 -C /opt/envlogger
cd /opt/envlogger && sudo ./scripts/install.sh
```
`install.sh` is idempotent and performs every automated step below in order, logging each
to the audit trail. Run it again after any software update (or use `scripts/update.sh`).


### 3.5 Install packages (apt) **(automated: `step_install_packages`)**
*Phase: 3. Software install · requires: copy_repo*

gpsd, gpsd-clients, chrony, pps-tools, i2c-tools, nginx-light, gunicorn, python3-flask, python3-smbus2, python3-gpiozero, python3-gps, python3-jinja2, exfatprogs, nftables, apache2-utils, rsync. `fake-hwclock` is removed because the HAT provides a real RTC.

### 3.6 Python venv for the OLED driver (luma.oled) **(automated: `step_display_venv`)**
*Phase: 3. Software install · requires: install_packages*

`luma.oled` is not in Debian, so it goes into `/opt/envlogger-venv` (created with system site-packages visible, so Debian's smbus2/gpiozero/PIL/spidev are still used). The daemon runs from this venv; gpsconf and the web app use the system Python. Needs internet once; if it fails the daemon runs without the display and reports E55.

### 3.7 Create service users and groups **(automated: `step_create_users`)**
*Phase: 3. Software install · requires: install_packages*

`envlogger` (daemon; groups i2c, gpio, dialout) and `envlogger-web` (gunicorn; group envlogger). `www-data` joins group `envlogger` so nginx can reach the web socket. No login shells.

### 3.8 Install application files and default configuration **(automated: `step_install_app`)**
*Phase: 3. Software install · requires: create_users*

Config to `/etc/envlogger/envlogger.toml` (not overwritten if present), state dir `/var/lib/envlogger`, log dir `/var/log/envlogger`, random web secret.

### 3.9 Boot configuration (I2C, 1-Wire, radios off; UART/PPS/RTC for the gps profile) **(automated: `step_boot_config`)**
*Phase: 3. Software install · requires: install_packages*

Loads `i2c-dev` (`/etc/modules-load.d/envlogger.conf`, needed for `/dev/i2c-1`), copies `system/config-envlogger.txt` to `/boot/firmware/` and adds `include config-envlogger.txt` to `config.txt` (model filters handle Pi 2/3/4). Disables `hciuart`, `bluetooth` and `wpa_supplicant`. **gps profile only:** also installs `config-envlogger-gps.txt` (UART, PPS, RTC overlays) and removes `console=serial0,115200` from `cmdline.txt`.

### 3.10 Configure time services for the build profile **(automated: `step_time_services`)**
*Phase: 3. Software install · requires: boot_config, install_packages*

`systemd-timesyncd` is disabled in both profiles (no NTP on an isolated network). **gps profile:** gpsd reads `/dev/ttyAMA0` and `/dev/pps0`; chrony uses gpsd's SHM as a reference and PPS as the preferred lock; `rtcsync` keeps the RV-3028 written. **sysclock profile:** `fake-hwclock` is kept and enabled so the last-known time is restored at boot; the operator sets the clock from the web UI and notes the time at the run button (`docs/SOP_TIME.md`).

### 3.11 USB drive automount **(automated: `step_usb_automount`)**
*Phase: 3. Software install · requires: create_users*

udev rule + `envlogger-usb.service` mount a removable **vfat/exfat partition labelled `ENVLOG`** at `/media/logger` with `noexec,nosuid,nodev`. Any other stick is ignored.

### 3.12 Privilege separation (sudoers whitelist) **(automated: `step_sudoers`)**
*Phase: 3. Software install · requires: create_users*

The daemon may run exactly: stop the USB mount unit, poweroff, hwclock read/write, chronyc makestep/burst. Validated with `visudo -c` before being installed.

### 3.13 Web interface: TLS certificate, password, nginx **(automated: `step_web`)**
*Phase: 3. Software install · requires: install_app*

Generates a 10-year self-signed certificate for `envlogger` / 192.168.7.1, creates the htpasswd file (**you will be prompted for the web password**), installs the nginx site. Import `cert.pem` on your laptop to avoid browser warnings.

### 3.14 Enable services in dependency order **(automated: `step_systemd_enable`)**
*Phase: 3. Software install · requires: time_services, usb_automount, sudoers, web*

Enables `gpsd`, `chrony`, `envlogger`, `envlogger-web`, `nginx`, `nftables`. Startup order is enforced by unit dependencies (see *Service start-up order*).

### 3.15 Fixed IP 192.168.7.1/24 on the wired interface, and DHCP for a directly connected laptop **(automated: `step_network_static`)**
*Phase: 3. Software install · requires: systemd_enable*

Detects the wired interface (never assumes `eth0`), installs a static NetworkManager profile (`method=manual`, 192.168.7.1/24, no gateway), forbids NM from auto-creating any DHCP profile (`no-auto-default=*`), disables autoconnect on every other Ethernet profile, and runs `dnsmasq` as a DHCP-only server on eth0 so a laptop set to DHCP receives 192.168.7.50–99 (or set it manually to 192.168.7.2/24). Falls back to `/etc/dhcpcd.conf` on older images. **After reboot the Pi no longer has internet access**; later apt work needs a temporary DHCP profile (see troubleshooting).

### 3.16 Firewall, sysctl hardening, SSH settings **(automated: `step_firewall`)**
*Phase: 3. Software install · requires: network_static*

nftables default-deny: only 22/80/443 TCP and 67 UDP in on eth0. IPv6 and IP forwarding off. SSH: password login for `logger`, no root, listens on 192.168.7.1 only.

### 3.17 Reboot and verify **(manual)**
*Phase: 4. Commission · requires: firewall, hardware_assembly*

Connect the laptop directly to the Ethernet port, then:
```
sudo reboot
# from the laptop:
ssh logger@192.168.7.1
sudo /opt/envlogger/scripts/verify.sh
```
`verify.sh` checks I2C addresses, 1-Wire probes, the USB mount, all services and the firewall
(plus PPS, gpsd and chrony on the gps profile). Then open **https://192.168.7.1/** and confirm
the status page shows READY: green LED = time good, yellow = time not yet set/locked.
On the gps profile also open the **GPS** page: fix 3D, Corrections DGPS/SBAS, PPS pulsing — see
`docs/GPS_FIRST_BOOT.md` for the expected timings.


### 3.18 Make the SD card read-only (overlay filesystem) **(manual)**
*Phase: 4. Commission · requires: reboot_verify*

Only once everything is verified. `sudo raspi-config` → Performance Options → Overlay File
System → enable, and write-protect `/boot/firmware`. All logging goes to the USB stick, so
an abrupt power loss on a vibration rig can no longer corrupt the OS.
**Note:** settings changed from the web UI (`/var/lib/envlogger/settings.json`) and the audit
log then live in RAM and are lost on reboot. For a deployment where those must persist,
either disable the overlay while configuring, or leave the overlay off and rely on the
ext4 journal. Record the choice in the change log.


### 3.19 Pre-deployment checklist **(manual)**
*Phase: 4. Commission · requires: readonly_root*

1. Web UI → Settings: set **position logging** on/off as required for this deployment; set IMU rate and shock threshold.
2. Web UI → Time: **gps** — confirm `GPS+PPS`, write system time to RTC, `save_to_flash` if receiver settings changed. **sysclock** — set the Pi clock from the laptop; print the run sheet from `docs/SOP_TIME.md`.
3. Insert a freshly formatted stick (exFAT, label `ENVLOG`). Green LED should be steady.
4. Short-press the button: blue heartbeat. Wait 30 s, press again: red+blue flash, then green+blue flash (safe to remove).
5. Check the session on a laptop: `manifest.sha256` present, `sha256sum -c manifest.sha256` passes.
6. Note firmware version, settings and stick serial in the change log.



## 4. Service start-up order
Derived from the `After=`/`Requires=` declarations in `system/*.service` and checked for
cycles. Kernel overlays (I2C, 1-Wire, PPS, RTC) load before user space; the kernel sets the
system clock from the battery-backed DS3231 at boot, so timestamps are always at least RTC-quality
(the HAT's supercap RV-3028 is left unbound — one RTC, no probe-order ambiguity).

```mermaid
flowchart LR
  K[Kernel: i2c-dev, w1-gpio, pps-gpio, rtc-rv3028<br>clock set from RTC] --> U[udev: USB label ENVLOG → envlogger-usb.service]
  K --> G[gpsd.service<br>/dev/ttyAMA0 + /dev/pps0]
  G --> C[chrony.service<br>SHM(GPS) + PPS refclocks]
  C --> D[envlogger.service<br>daemon, control socket]
  U -.-> D
  D --> W[envlogger-web.service<br>gunicorn unix socket]
  W --> N[nginx.service<br>TLS + auth on 192.168.7.1:443]
  NM[NetworkManager<br>eth0 192.168.7.1 + DHCP] --> N
  F[nftables.service] --> N
```

Unit ordering as declared:

- `envlogger-gpsconf.service` — After: gpsd.service; Requires: —; Wants: gpsd.service

- `envlogger-usb.service` — After: local-fs.target; Requires: —; Wants: —

- `envlogger-web.service` — After: envlogger.service, network.target; Requires: envlogger.service; Wants: —

- `envlogger.service` — After: local-fs.target, gpsd.service, chrony.service, envlogger-gpsconf.service, systemd-udev-settle.service; Requires: —; Wants: —


Runtime sequence inside the daemon on power-up: LED white blink (boot) → probe sensors →
READY (green LED if time is good, yellow if not) → if
`auto_start_on_boot` wait up to 60 s for the USB stick then start logging.

## 5. Operation

### 5.1 LED codes
| LEDs (R·Y·G·B) | Meaning |
|---|---|
| All four flashing | Booting / daemon starting |
| Green steady | Ready: USB mounted, sensors OK, time good (GPS or GPS+PPS) |
| Yellow steady | Ready, but time from RTC only (no GPS lock yet — normal for the first minute; up to 12 min for PPS) |
| Blue heartbeat (1/s) | Logging (time good) |
| Blue then yellow heartbeat | Logging with RTC-only time |
| Red + blue flashing together | Stopping: flushing files, writing manifest, unmounting — do not pull the stick |
| Green + blue flashing together | USB unmounted — safe to remove |
| All four steady | Shutting down — wait 20 s, then remove power |
| Red ×N + pause | Fault in category N: 1 storage · 2 sensors · 3 time · 4 GPS · 5 system — exact code on the OLED / web (see `FAULT_CODES.md`) |
| Red slow blink | Internal error before the fault registry started — check `journalctl -u envlogger` |

### 5.2 Button
Short press: start logging / stop logging (stop flushes, writes the manifest and unmounts).
Hold ≥ 3.0 s: clean shutdown (stops logging first). All four LEDs go steady; wait 20 s before removing power.

### 5.3 Web interface
Connect a laptop to the Ethernet port (DHCP or 192.168.7.2/24), browse to
**https://192.168.7.1/**, accept/import the certificate, log in. Pages: Status (start/stop,
eject, shutdown, live time/USB state), Time (chrony tracking and sources, RTC
read/write, step clock, u-blox constellation/rate presets, save to flash, cold start),
Settings (runtime keys below), Sessions (browse and download), Audit, and these documents.

Runtime-adjustable settings (all changes audited, refused while logging):

- `env3.sht30_heater` (currently `False`)

- `gps.constellations` (currently `['GPS', 'GALILEO', 'GLONASS', 'SBAS', 'QZSS']`)

- `gps.nav_rate_hz` (currently `1`)

- `gps.nmea_logging` (currently `True`)

- `gps.raw_ubx_logging` (currently `False`)

- `gps.sbas` (currently `True`)

- `gps.sbas_service` (currently `auto`)

- `imu.accel_range_g` (currently `16`)

- `imu.gyro_range_dps` (currently `2000`)

- `imu.rate_hz` (currently `500`)

- `imu.scale_correction` (currently `1.0`)

- `imu.shock_threshold_g` (currently `4.0`)

- `imu.shock_window_ms` (currently `20`)

- `logging.auto_start_on_boot` (currently `False`)

- `logging.position_logging` (currently `True`)

- `logging.rotation_minutes` (currently `60`)


### 5.4 Data format
Each session is a directory `SESSION_YYYYMMDD_HHMMSSZ/` on the stick:
```
  <mount>/SESSION_20260907_143012Z/
           meta.json          version, config snapshot, sensor ids, start/stop, time source
           env.csv            1 Hz: DHT22 T/RH, IMU die temp, DS18B20(s) [+ SHT30/QMP6988 if ENV III fitted]
           imu_000.csv ...    raw IMU at rate_hz, rotated every rotation_minutes
           imu_summary.csv    1 Hz: per-axis RMS & peak; |a| peak raw (2 ms), 20 ms- and 100 ms-averaged;
                              sample count; overflow flag. Use the averaged peaks for "felt" shocks.
           shocks.csv         one row per threshold crossing: start/end, duration, peak |a|
           gps.csv            1 Hz: fix, sats, DOP, GPS time; position only if enabled
           health.csv         CPU temp, throttle flags, free space, chrony offset
           events.log         human-readable start/stop/errors
           nmea.log           gps profile: raw NMEA sentences, '<unix_ns>\t$GxRMC,...' (voyage replay)
           raw_ubx.bin        optional raw receiver stream
           manifest.sha256    written at stop; sha256 of every file above
```

Rows carry `unix_ns` (system clock, GPS-disciplined), `mono_ns` (monotonic, immune to clock
steps) and `time_source` (`GPS+PPS`, `GPS`, `RTC`, `UNSYNC`). To align streams after a clock
step, use `mono_ns`. IMU sample times are back-dated from the FIFO read time at the configured
ODR; treat them as accurate to one poll interval (20 ms) in absolute terms and to the
ODR period relative to each other.

## 6. Change control
- Code and configuration changes: `CHANGELOG.md` (Keep-a-Changelog), released with
  `tools/release.sh <version>`, which runs `check_order.py`, regenerates this guide and refuses
  to proceed without a changelog entry.
- Field events: `docs/DEPLOYMENT_LOG.md`.
- Runtime actions: hash-chained audit log on the device (`/var/log/envlogger/audit.jsonl`,
  visible in the web UI, verifiable with `python3 -m envlogger.audit <file> verify`).

## 7. Changelog (this release)
## [0.7.0] - 2026-12-18
### Added
- **Fault registry** (`envlogger/faults.py`): 26 coded conditions E10–E56 in five categories with
  FAULT/WARN/INFO classes; one active set drives the LED, OLED, web Status page, `events.log` and the
  audit log. Category-1/2/5 FAULTs block a session; category 4 (GPS) does not. `docs/FAULT_CODES.md`
  is generated from the table.
- **OLED display driver** (`envlogger/display.py`, luma.oled SSD1322 over SPI0, DC GPIO5, RES GPIO6):
  BOOT / READY (large UTC clock, time source, GPS, USB) / LOGGING (session, elapsed, rows, peak g) /
  STOPPING / SAFE TO REMOVE / SHUTDOWN / FAULT (code, text, hint, cycling) screens; WARN/INFO ticker;
  contrast dim after idle and 1-px drift. Runs from `/opt/envlogger-venv` (new `display_venv` install
  step); the daemon is unaffected if the display fails (E55).
- `dtparam=spi=on`; `spi` group and `/dev/spidev0.*` for the daemon; `fonts-dejavu-core`.
### Changed
- **Red LED now flashes the fault category** (1 storage · 2 sensors · 3 time · 4 GPS · 5 system)
  instead of the four MK1 codes. Quick Start, SOP and label card text updated.
- Sensor warnings (DS18B20/DHT22 missing) no longer delay READY at boot; only blocking faults retry.
- Daemon threads are guarded: an unhandled exception raises E53 and stops the session cleanly.
### Notes
- Display and fault logic verified with the luma emulator; first run on the real OLED pending.
