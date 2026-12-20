# Changelog
All notable changes to this project are recorded here. Format: [Keep a Changelog](https://keepachangelog.com);
versioning: [SemVer](https://semver.org). Every release regenerates `docs/BUILD_GUIDE.md`
via `tools/release.sh`, which refuses to build if this file has no entry for the version.

Operational change log (deployments, firmware versions, settings used, sticks) belongs in
`docs/DEPLOYMENT_LOG.md`, one dated line per event.

## [Unreleased]

## [0.11.1] - 2026-12-20
### Added
- Wiring guide §2a **wire colour schedule**: supplied lead colours recorded (DS18B20, Grove IMU,
  SH-U09G) and a house scheme assigned for everything else (5 V red, 3V3 orange, GND black, RTC
  SDA blue / SCL yellow, UART4 TXD green / RXD white, LED wires = LED colour, button grey pair,
  key violet pair); colours repeated in every module table. §3.9 power is now USB-C 5 V 3 A.
- `tools/export_pdf.py`: Markdown → A4 PDF (wkhtmltopdf) with colour swatches; `docs/pdf/` is
  ignored by git — the PDF is a print artefact, the Markdown remains the source.

## [0.11.0] - 2026-12-20
### Changed
- **MK2 hardware is the Raspberry Pi 4B.** The TFT43 front panel now wires **directly to the 4B's
  UART4** (GPIO8 TXD pin 24 → RX2, GPIO9 RXD pin 21 ← TX2): `dtoverlay=uart4` under `[pi4]`, udev maps
  the UART4 peripheral (`fe201800.serial`) to `/dev/envlogger-tft`, `envlogger.service` allows
  `char-ttyAMA`. UART0 (pins 8/10) stays with the GPS HAT. The USB-to-TTL cable remains supported by
  the same udev file as the 3B+/bench alternative; no config change between the two wirings.
- `check_order.py` reserves GPIO8/9 and checks the uart4 overlay, udev mapping and DeviceAllow;
  `verify.sh` reports what `/dev/envlogger-tft` resolves to and, on a Pi 4, that UART4 is present.
- Wiring guide (§1 stack, §2 header map pins 21/24, §3.7 rewritten, bus table), build and deployment
  guides (Pi 4B build, Imager device, heatsink set, step 11c, Part 6b/10 diagnostics), BOM (Pi 4B +
  USB-C 3 A PSU, heatsink set, cable now optional), README, SOP/Quick-start headers, protocol doc.

## [0.10.2] - 2026-12-19
### Changed
- `DEPLOYMENT_GUIDE.md` is now the complete bare-metal-to-running procedure for **both** the Pi and
  the TFT43 panel: procedure map, Part 1 steps 11a–11c (key switch, panel power, SH-U09G serial
  cable), new Part 6b (flash the panel from its SD slot, prove it alone, connect, verify versions),
  Part 8 panel/key/sleep acceptance tests, panel troubleshooting rows, Part 11 re-flash on update.
  Stale "future GPS HAT" wording removed from the deployment and build guides.

## [0.10.1] - 2026-12-19
### Changed
- Panel font is now **Roboto Mono Bold** (OFL 1.1; TTF and licence vendored in
  `tft43-firmware/tools/fonts/`) instead of DejaVu Sans Mono Bold. `gen_fonts.py` auto-fits the
  point size to the cell width so any monospace TTF can be dropped in.

## [0.10.0] - 2026-12-19
### Added
- **Front-panel firmware** `tft43-firmware/` for the BigTreeTech TFT43 V3.0, derived from the
  MKS-DLC32-CNC TFT43 pendant (GPL-3.0 hardware layer: SSD1963/FSMC, XPT2046, USART2, BTT
  bootloader layout and calibration storage). New: `proto.c` (newline-JSON reader for
  TFT_PROTOCOL v1, UTF-8 symbol folding), `ui.c` (nine tab screens, confirm dialogs, toast, fault
  jump, auto-home, PIN, encoder, lock behaviour), `power.c` (idle dim, LOGGING sleep, LOCK
  countdown → fully off, wake rules), backlight PWM on TIM4/PD12, SSD1963 sleep, encoder polling
  (ENA PA8 / ENB PC9 / BTN PC8), four DejaVu Sans Mono Bold fonts.
- PC simulator `tft43-firmware/sim` doubles as the test suite (60+ checks: messages sent, confirm
  gating, locked/asleep never command, countdown/sleep/wake timing, junk tolerance, link loss) and
  renders every screen to PNG; `tools/release.sh` runs it. GitHub Actions workflow builds the
  `.bin` (named `BIGTREE_TFT43_V3.0.envlogger-<VERSION>.bin` from the repo VERSION) and uploads it
  with the screenshots.
- `tft43-firmware/flashing/FLASH_TFT43.md`; wiring guide, BOM, README and protocol doc now point
  at the in-repo firmware (no separate repository).

## [0.9.4] - 2026-12-18
### Fixed
- `status` is pushed immediately on a key change and on every daemon state change, so a dark panel
  sees UNLOCK / STOPPING without waiting for the 5 s low-power heartbeat.

## [0.9.3] - 2026-12-18
### Changed
- Lock-out now **switches the panel off**: on LOCK the panel shows a 10 s countdown banner then goes
  fully dark (backlight 0, controller asleep); any touch/turn while locked is a 10 s peek, UNLOCK wakes
  it at once. `display.lock_off_s` (default 10) sent in `hello.power`. SOP/wiring text now says
  LOCK/UNLOCK rather than RUN/SET.

## [0.9.2] - 2026-12-18
### Added
- **Panel low-power mode while LOGGING**: policy in `[display]` (`idle_dim_s`, `sleep_s`,
  `sleep_backlight_pct`, `wake_on_fault`) is sent to the panel in `hello.power`; after `sleep_s`
  without input the panel blanks (backlight off, SSD1963 asleep) and reports `power:"low"`, on which
  the daemon drops to a 0.2 Hz `status` heartbeat plus `faults` on change. Any touch/turn (swallowed),
  a state change away from LOGGING, or a new FAULT wakes it; `power:"full"` gets a fresh snapshot.

## [0.9.1] - 2026-12-18
### Added
- **Lock-out key switch** (`[lockout]`, GPIO16 pin 36 to GND): RUN = locked. While locked the daemon
  refuses every panel command (audited `tft cmd_refused`), `status.locked` tells the panel to ignore
  touch and encoder, the web Status page shows a padlock, and `E57 PANEL LOCKED` (INFO) sits in the
  ticker. Optional `lock_button` also ignores the physical button. Web is never locked. Fail-open
  (GPIO failure → E54, panel unlocked). `envlogger/lockout.py`.
- Protocol: `status.locked`; firmware contract for the TFT43's own rotary encoder (ENC pads) as an
  equal to touch (turn = tab, press = activate, hold = pin).
- Wiring guide §3.7a, BOM 5d, SOP §1.2, build guide table updated; `check_order.py` tracks the key GPIO.

## [0.9.0] - 2026-12-18
### Changed
- **Front panel is now a BigTreeTech TFT43 V3.0 touch screen** running envlogger's own firmware
  (separate repository `envlogger-tft43`), replacing the SSD1322 OLED and KY-040 encoder. The daemon
  publishes newline-delimited JSON over a USB-to-TTL adapter (`/dev/envlogger-tft`, 115200) and
  accepts `start`/`stop`/`shutdown` from the panel, audited as actor `tft`. Contract: `docs/TFT_PROTOCOL.md` (proto 1).
- `[display]` config is now `type/port/baud`; `[encoder]` removed. `envlogger/display.py` and
  `envlogger/encoder.py` replaced by `envlogger/tft.py`.
- E55 is now **DISPLAY LINK DOWN** (WARN): adapter missing, port error or no ping from the panel for 10 s.
- The daemon runs on the system Python again: `/opt/envlogger-venv`, luma.oled, python3-pil,
  python3-spidev and the `spi` group are gone; `python3-serial` added. SPI0 and GPIO 5/6/16/20/21 freed.
- udev names FTDI (0403:6001, incl. FT232RNL), CP210x and CH340 adapters `/dev/envlogger-tft`;
  `envlogger.service` allows `char-ttyUSB`/`char-ttyACM` instead of spidev.
- Wiring guide §3.7, BOM (5b/5c), SOP §1.2, build/deployment guides, README regenerated for the TFT43 +
  DSD TECH SH-U09G cable (VCC wire left unconnected; panel fed from pin 4).
- `check_order.py`: SPI leftovers refused; display port must have a udev SYMLINK rule.

## [0.8.2] - 2026-12-18
### Changed
- USB screen and LOGGING header text fitted to 256 px (hours-left wording, session line, short
  time-source labels UNSET/BROWSER).

## [0.8.1] - 2026-12-18
### Added
- Second GPS screen **SKY**: azimuth/elevation plot (used satellites filled) and per-satellite C/N0
  bars grouped by constellation (G GPS, E Galileo, R GLONASS, C BeiDou, S SBAS, J QZSS), with
  used/in-view, fix and corrections state. Drawing primitives (ellipse/rect/line) added to the renderer.

## [0.8.0] - 2026-12-18
### Added
- **Rotary encoder** (`[encoder]`, KY-040 on GPIO16/20/21) and a **multi-screen display**: HOME ·
  TIME · GPS · ENV · MOTION · USB · FAULTS · SYSTEM. Turn = next/previous, press = pin; auto-return
  to HOME after 30 s; a new FAULT jumps to the FAULTS view. Header shows screen name and position dots.
- **USB stick status**: size, used/free, % full, estimated hours left at the measured write rate
  (`usb_status()`); a 0–100 % fill bar along the bottom of HOME and on the USB screen; the same
  figures and a meter on the web Status page.
- Live ENV and MOTION readings while idle (display-triggered sampling, rate-limited), so probes
  and IMU mounting can be checked before logging; last shock remembered for the MOTION screen.
### Notes
- Verified in the luma emulator with simulated sensors; encoder direction may need CLK/DT swapped.

## [0.7.1] - 2026-12-18
### Changed
- Red FAULT LED is now a single indication (steady = a FAULT-class code is active; read the OLED or
  the web Faults page). Category flash counts dropped.
- New web **Faults** page: live active-fault table with age, detail and what-to-check per category,
  plus the full code table grouped by category. Status page shows a one-line summary linking to it.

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

## [0.6.5] - 2026-12-18
### Changed
- Wiring guide / BOM for the SSD1322 OLED from the module as actually supplied: 16-pin header map
  (1 GND, 2 VCC, 4 CLK, 5 SDA, 14 DC, 15 RES, 16 CS), **5 V supply** (pin 4) with 3.3 V logic, solder
  links R5+R8 closed / R6+R7 open for 4-wire SPI (ships as 8080 parallel).

## [0.6.4] - 2026-12-18
### Added
- `docs/WIRING_GUIDE.md`, generated from the config on every release: stack order, full header map,
  per-module wiring tables (DS18B20, DHT22, IMU, DS3231, button, LEDs, OLED, HAT, power), bus/address
  summary, bench check order. Served in the web UI under *Wiring*.

## [0.6.3] - 2026-12-18
### Added
- Battery-backed **DS3231** RTC module as the single system RTC (`[rtc]` section): bit-banged I2C on
  GPIO12/13 via `i2c-rtc-gpio` (it is 0x68, the IMU's address, so it cannot share bus 1). Installer
  writes `config-envlogger-rtc.txt` from the config and removes `fake-hwclock` whenever an RTC exists;
  the HAT's RV-3028 is no longer bound (one RTC, no probe-order ambiguity). CR2032 holdover: years.
- `verify.sh`: exactly one RTC, it is the DS3231, kernel set the clock from it, no oscillator/low
  warnings. `check_order.py` pin bookkeeping rewritten to cover DHT22, RTC, OLED and SPI pins.
### Notes
- Remove the ZS-042 module's charging diode before fitting a CR2032 (or use a LIR2032).

## [0.6.2] - 2026-12-18
### Changed
- `verify.sh` (gps profile) now proves the RTC is the clock: kernel set system time from rtc-rv3028
  at boot, no low-voltage warning, `fake-hwclock` not installed, chrony `rtcsync` present.
  `GPS_FIRST_BOOT.md` §2a explains the RTC/chrony/browser relationship.

## [0.6.1] - 2026-12-18
### Changed
- One time policy for every build: **GPS time when locked, browser time otherwise.** The Time page
  always offers *Set clock from this browser's time*; it is disabled (and the daemon refuses) only
  while chrony reports a GPS lock, since GPS would override it. With the HAT fitted the RTC is
  written after a manual set so it survives a reboot.
- `time_source` ladder unified: `GPS+PPS` / `GPS` / `BROWSER-SET` / `RTC` / `SYSCLOCK-UNSET`
  (`SYSCLOCK-SET` renamed `BROWSER-SET`). Green LED = GPS locked or browser-set this boot.
- SOP §0 states the rule; docs updated. Display driver moves to 0.7.0.

## [0.6.0] - 2026-12-18  — MK2
### Added
- **GPS profile is the default** (Uputronics GPS/RTC HAT fitted). Position logging on by default.
- `envlogger-gpsconf.service`: at every boot applies the declared receiver configuration —
  constellations (default GPS+Galileo+GLONASS+QZSS), **SBAS on** (EGNOS by default via
  *search all*), navigation rate — saves it to the module's flash and audits the read-back.
- **GPS page** in the web UI (modelled on the Sentinel GPS page): status strip (receiver, fix,
  sats used/in view, PPS pulsing, HDOP, corrections state, position), live sky view, per-
  constellation C/N₀ bars, constellation checkboxes with channel counts, SBAS enable + service
  selector, receiver module/firmware/SBAS read-back, nav-rate control. All applies go through the
  daemon, are validated (M8 rules), saved to flash and audited. Live JSON at `/api/gps`.
- `nmea.log` per session: raw NMEA sentences from gpsd, each prefixed `<unix_ns>\t` (for voyage
  replay). `gps.csv` gains `fix_quality` (GNSS / DGPS-SBAS / RTK…).
- `envlogger/ubx.py`: CFG-GNSS / CFG-SBAS / MON-VER read-back and apply; `priv.ubxtool_args()` with a
  strict token allow-list (only a CFG-SBAS raw payload may be sent).
- PPS liveness from `/sys/class/pps/pps0/assert`; gpsd DEVICES captured (path, baud).
- `[display]` config section and SPI0/GPIO5/GPIO6 reserved for the 3.12" SSD1322 OLED (driver 0.6.1).
- Docs: `GPS_FIRST_BOOT.md` (timings, verify lines, faults), BOM/README/guides for the MK2 stack
  (Pi → pass-through breakout → HAT), SOP/Quick Start MK1-vs-MK2 notes.
### Notes
- Tested here against a simulated gpsd; first hardware run of the gps profile is still to come.
- NMEA 2000 remains out of scope.

## [0.5.19] - 2026-09-17
### Changed
- Panel labels defined (FAULT · CLOCK NOT SET · READY · LOGGING; RUN / STOP; USB socket) and every
  LED state - single lights, flash counts and combinations - fully described in the Quick Start and
  in a new SOP §1.1 reference table; build guide construction notes updated.

## [0.5.18] - 2026-09-11
### Added
- **Calibrate IMU at rest** (web Status page, `imu_calibrate` command): measures gravity with the
  unit still and stores `imu.scale_correction` so a stationary reading is 1.00 g (field unit read
  1.074 g). Refuses if the unit is moving; audited.
- `imu_summary.csv` gains `amag_peak_20ms` and `amag_peak_100ms` (moving-average peaks) next to the
  raw single-sample `amag_peak`; shock detection now uses `imu.shock_window_ms` (default 20 ms)
  so `shocks.csv` reflects "felt" events rather than 2 ms sensor-board impacts.
### Notes
- Field data review: 3.3 g single-sample peaks were the loosely placed sensor board lifting
  (0.44 g) and landing; over 20 ms the same event is 2.0 g, over 100 ms 1.6 g. Mount the IMU rigidly.

## [0.5.17] - 2026-09-11
### Fixed (first field run - 23 min car journey)
- 6.8% of seconds lost IMU samples to FIFO overflow: the IMU thread wrote to the USB stick itself
  and blocked whenever the stick stalled (periodic internal housekeeping). All IMU/summary/shock
  writes now go through a queue to a dedicated writer thread; the IMU thread never touches the disk.
  The queue is drained fully before the session closes.
- IMU FIFO set to 1 kB (ACCEL_CONFIG2 FIFO_SIZE), doubling the buffer to ~146 ms at 500 Hz.
- IMU rest check overflowed its own FIFO by waiting 500 ms; it now drains every 40 ms.
- Repeated overflow events are counted per minute in `events.log` instead of one line each.
### Notes
- `retime.py` verified on the field session: +24,099 s offset applied from the operator's noted start.

## [0.5.16] - 2026-09-11
### Added
- Operator documents: `docs/QUICK_START.md` (one page: lights, button, a run, data) and
  `docs/SOP.md` (full standard operating procedure with fault-finding, run sheet, glossary).
  Both served in the web UI.

## [0.5.15] - 2026-09-11
### Fixed
- 0.5.14 hung the daemon's status call (web page timed out): the throttle-flag lookup used a
  recursive glob under `/sys`, which loops on sysfs symlinks. Replaced with explicit paths.

## [0.5.14] - 2026-09-11
### Fixed
- IMU rest check discarded its first batch because a stale FIFO-overflow flag from the idle
  period was still set; `reset_fifo()` now clears it. (Data confirmed sane on 0.5.13: 506 Hz,
  gravity 1.0x g, gyro at bias.)
- Throttle flags: search sysfs for `get_throttled`, fall back to the `rpi_volt` under-voltage
  alarm, then `vcgencmd` (`/dev/vcio_gencmd` allowed).

## [0.5.13] - 2026-09-11
### Fixed (first data review)
- **IMU data was mis-parsed.** The MPU6886 FIFO frame is 14 bytes (accel XYZ, temperature, gyro
  XYZ) - the temperature word is always included with gyro data on this ICM-20602-family part -
  but the driver assumed 12 bytes. Every sample after the first was sliced across frames: rest
  read 1.15 +/- 0.92 g, gyro ~120 dps stationary, rate 603 Hz, light taps "6.5 g". Corrected;
  `FIFO_EN` now `0x18`. **All IMU data recorded with 0.5.12 or earlier is invalid.**
- FIFO overflow is now detected from `INT_STATUS` (previous check could never fire) and the FIFO
  is discarded/reset on overflow because its contents are misaligned; poll interval is capped at
  a third of the FIFO's capacity.
- New IMU rest check at every session start (|a| must be ~1.00 g): result written to `events.log`
  and `meta.json` so a scale/frame fault is visible immediately.
- `health.csv` throttle flags read from sysfs (`vcgencmd` could not open `/dev/vcio` in the sandbox);
  `/dev/vcio` also allowed.

## [0.5.12] - 2026-09-11
### Fixed
- 502 Bad Gateway persisted after 0.5.7: the `RuntimeDirectoryMode=0770` line carried a trailing
  comment, which systemd does not permit, so the value was ignored and `/run/envlogger` was created
  0755. Comment moved to its own line; `check_order.py` now rejects trailing comments in unit files.

## [0.5.11] - 2026-09-11
### Fixed
- Stale "sensor warnings" after boot: the daemon probed once before the 1-Wire bus and DHT IIO
  device had enumerated. It now retries for up to 60 s at start-up and, while idle with a
  sensor missing, re-probes every 60 s.

## [0.5.10] - 2026-09-11
### Fixed
- `prepare-usb.sh` created the partition with the Linux-filesystem type GUID, which Windows hides;
  it now sets Microsoft basic data. Guide has the in-place `sfdisk` fix for existing sticks.
- DHT22 driver matched the IIO device name exactly (`dht11`); now matches any name containing `dht`.
### Changed
- Guide: how to locate pin 9/11 on the header for the button, with the `pinctrl` test.

## [0.5.9] - 2026-09-11
### Changed
- Button initialisation failures are now logged loudly and shown on the web Status page (they were
  silent); every press/hold is logged. Troubleshooting row added.

## [0.5.8] - 2026-09-11
### Fixed
- `CapabilityBoundingSet=` (empty) on the daemon unit stripped capabilities from the sudo helpers,
  so setting the clock (`date -s`), USB unmount, hwclock and poweroff all failed. Removed.
- `prepare-usb.sh` refused `/dev/sda` by name; it now refuses only the device holding the running
  system and requires a USB transport, so it works on the Pi where the stick is `/dev/sda`.
### Changed
- Deployment guide: wiring checklist gains an `i2cdetect` check (SDA/SCL swap is the common fault);
  USB preparation notes that installer-image sticks need wiping on the Pi.

## [0.5.7] - 2026-09-11
### Fixed
- Web UI socket could not be created: `/run/envlogger` was 0750 (owner-only write) while
  gunicorn runs as `envlogger-web` with group access only. Now 0770.
- `fake-hwclock` enable/verify use the Trixie unit names (`-load.service`, `-save.timer`).
- `verify.sh` additionally checks the Flask app answers through the socket.

## [0.5.6] - 2026-09-11
### Fixed (first hardware run, Pi 3B+ / Pi OS Trixie)
- Status LEDs never lit: gpiozero's lgpio backend writes `.lgd-nfy*` into the process CWD, which
  was the read-only `/opt/envlogger`; every pin backend then failed and the LED driver hid the
  error. Service `WorkingDirectory` is now `/var/lib/envlogger`, `/dev/gpiomem` is allowed as a
  fallback, and a GPIO failure is now logged loudly and shown on the web Status page.
- `/dev/i2c-1` missing (IMU not found): `i2c-dev` module now loaded via
  `/etc/modules-load.d/envlogger.conf` (and `modprobe` immediately).
- `apt-get update` failure (no internet on the fixed IP) no longer aborts a re-run.
- `verify.sh` checks `/dev/i2c-1` and that lgpio works as the `envlogger` user.
- Stray `sync; sleep` text in the completion box.
### Notes
- Tested baseline is now Raspberry Pi OS **Trixie** (Debian 13, kernel 6.18) on a Pi 3B+.

## [0.5.5] - 2026-09-11
### Fixed (installer review before fresh install)
- `audit()` aborted under `set -u` when `SUDO_USER` was unset; the audit log was created
  root-owned so the daemon could not append and would crash on first start — now chowned.
- nginx bound `192.168.7.1:443` and failed at boot if it started before the address existed;
  now listens on all addresses (nftables limits reach).
- Install log `tee` could die on hangup; now `--output-error=warn` and PIPE ignored.
- `apt-get update` before installing; `python3-lgpio` added explicitly.
- USB mount uses numeric uid/gid filled in at install time.

## [0.5.4] - 2026-09-11
### Fixed
- Installer now survives an SSH disconnect (`trap '' HUP`) and logs everything to
  `/var/log/envlogger/install.log`; prints a banner up front (detected interface, current address,
  the 192.168.7.1 change at reboot) and a completion box; explains when the web-username prompt
  is skipped on re-runs; prompt reads from `/dev/tty`.
- Wired interface is detected (`eth*`/`en*`) instead of assuming `eth0`; the NM profile, dnsmasq,
  nftables and dhcpcd fragments are templated with it. A profile naming a non-existent interface
  never activates, which left the Pi on DHCP.
- `ListenAddress 192.168.7.1` removed from sshd: it made sshd fail to start whenever the static
  address was missing, locking the unit out. nftables still limits exposure.
### Added
- `scripts/netcheck.sh`: one-shot network diagnosis (interfaces, addresses, NM profiles and
  errors, dnsmasq/ssh state, install-log tail).
- `verify.sh`: interface-agnostic checks plus sshd running.

## [0.5.3] - 2026-09-11
### Fixed
- Pi kept taking a DHCP address after reboot. The `method=shared` NetworkManager profile could
  fail to activate (its internal dnsmasq/NAT helper), and NM then fell back to its auto-created
  "Wired connection 1" DHCP profile. Now: plain `method=manual` static profile with a fixed UUID
  and priority 999; `/etc/NetworkManager/conf.d/envlogger.conf` sets `no-auto-default=*` so no
  DHCP profile can ever be generated; installer disables autoconnect on any other Ethernet
  profile and verifies ours loaded; laptop DHCP is served by a standalone `dnsmasq`
  (DHCP-only, eth0, 192.168.7.50–99); `dhcpcd` images handled via `/etc/dhcpcd.conf`.
- `verify.sh` now checks for a single address on eth0, no other autoconnecting profile, and dnsmasq.

## [0.5.2] - 2026-09-11
### Changed
- SSH now uses password login for `logger` (PuTTYgen/key steps removed from the deployment guide;
  Imager set to password authentication; WinSCP session uses the password). Root login and
  forwarding remain disabled, `MaxAuthTries 4` added. Trade-off recorded in `docs/SECURITY.md`;
  `verify.sh` now checks *no root login* instead of *key-only*.

## [0.5.1] - 2026-09-10
### Changed
- Documentation aligned to the confirmed hardware: Pi 3B+, DS18B20, DHT22, MPU6886, button, four
  LEDs; GPS HAT recorded as a future addition with pins reserved; ENV III optional. Hardware
  summary tables added to README, build guide and deployment guide; BOM reorganised; last Pi 4
  / tri-colour wording removed.
- Web UI: GPS status card and receiver controls hidden unless `[gps] enabled = true`.

## [0.5.0] - 2026-09-10
### Added
- DHT22 (AM2302) support on GPIO27 through the kernel `dht11` IIO driver (`sensors/dht22.py`,
  `dtoverlay=dht11,gpiopin=27`), with retry, plausibility check and 2 s rate limit. `verify.sh`
  checks the IIO device and a reading; `check_order.py` checks the GPIO matches the overlay.
### Changed
- M5Stack ENV III (SHT30 + QMP6988) is no longer part of the default build: `[env3] enabled = false`.
  The driver remains and re-enables with one line. No air-pressure channel in the default build.
- `env.csv` columns are now chosen from the sensors that actually initialised (recorded in
  `meta.json` → `env_columns`). Default: `dht22_temp_c, dht22_rh_pct, imu_temp_c, ds18b20_<id>…`.
- Runtime key renamed `env.sht30_heater` → `env3.sht30_heater`. Guides, BOM, pin table updated.

## [0.4.1] - 2026-09-09
### Changed
- Status indication moved from one tri-colour LED to **four discrete LEDs** (red GPIO22, yellow
  GPIO23, green GPIO24, blue GPIO25; active high via 330 Ω to GND). `led.py` drives a gpiozero
  `LEDBoard`; state meanings unchanged (yellow replaces amber; two-LED combinations replace
  magenta/cyan/white). Guides, BOM, SOP and troubleshooting updated.

## [0.4.0] - 2026-09-09
### Added
- **sysclock build profile** (`[gps] enabled = false`, now the default) for a Pi 3B+ with no GPS
  HAT and no RTC. Installer skips gpsd/chrony/PPS/UART, keeps `fake-hwclock`; boot config split
  into `config-envlogger.txt` + `config-envlogger-gps.txt`; `verify.sh` is profile-aware.
- `time_source` values `SYSCLOCK-SET` / `SYSCLOCK-UNSET`; LED green/amber now reflect whether the
  operator has set the clock since power-up.
- Web UI → Time: **Set Pi clock from this laptop's clock** (audited; `date -u -s @<int>` via a
  validated sudo whitelist entry; saves `fake-hwclock`).
- `tools/retime.py`: applies the operator's run-sheet START/STOP times to a session (offset +
  linear drift), writing `retimed/` copies and `TIMING_CORRECTION.json`; originals untouched.
- `docs/SOP_TIME.md`: operator procedure and printable run sheet; served in the web UI.
- `meta.json` records `time_profile`.
### Changed
- `envlogger.service` no longer `Wants=` gpsd/chrony (ordering kept for the gps profile).
- Guides, BOM and pin table are generated per profile; GPS parts marked *gps profile only*;
  RV-3028 breakout listed as the RTC upgrade (DS3231/PCF8523 clash with the IMU at 0x68).
- IMU/env threads only start for sensors that initialised.

## [0.3.0] - 2026-09-09
### Added
- Support for Pi 3B/3B+ and Pi 2B: `config-envlogger.txt` now uses `[pi3]`/`[pi4]` model filters
  for the Bluetooth/Wi-Fi overlays so the same file is correct on every board. Guides and BOM
  updated with OS-image (32/64-bit), power-connector and IMU-rate guidance per model.

## [0.2.2] - 2026-09-07
### Changed
- Deployment guide rewritten for a Windows laptop with WinSCP + PuTTY: key generation with
  PuTTYgen, saved WinSCP session (binary transfer mode), tarball dragged to `/home/logger`,
  Windows exFAT formatting, certificate import, WinSCP-based updates, related troubleshooting.
  `deploy.sh` remains as the Linux/macOS alternative.
- `update.sh` defaults to the newest `envlogger-*.tar.gz` in `/home/logger`.

## [0.2.1] - 2026-09-07
### Changed
- Pi login account fixed as **`logger`** everywhere: Imager instructions, all guide commands,
  `deploy.sh` (now takes just the address), `install.sh` (checks the account exists and warns
  if not run from it), README and SECURITY. Defined once as `PI_USER` in `tools/gen_build_guide.py`.

## [0.2.0] - 2026-09-07
### Added
- `docs/DEPLOYMENT_GUIDE.md`: generated step-by-step procedure from bare SD card to first
  logging run, with troubleshooting table and every script/config inlined (Appendix A).
- `scripts/deploy.sh` (laptop: scp + remote install), `scripts/prepare-usb.sh` (exFAT `ENVLOG`
  formatter with system-disk guard), `scripts/update.sh` (on-device release update with
  rollback copy, refuses while logging or with overlay root enabled; audited).
### Changed
- `priv.py` returns an error tuple instead of raising when `sudo`/`ubxtool` are absent.
- `tools/release.sh` now also produces the deployment guide.

## [0.1.0] - 2026-09-07
### Added
- Daemon: state machine, button (short = start/stop, hold 3 s = shutdown), common-anode
  tri-colour LED with error blink codes.
- Sensors: DS18B20 (multi-probe), SHT30, QMP6988 (+ barometric altitude), MPU6886 via FIFO
  with per-second RMS/peak summary and shock event detection, IMU die temperature.
- GPS via gpsd; time from GPS+PPS through chrony, RV-3028 RTC fallback, per-row
  `time_source` quality column. Position logging toggle (time always logged).
- Storage: session directories on USB (`ENVLOG`), rotation, fsync every second, health log,
  events log, optional raw UBX capture, SHA-256 manifest, safe unmount + LED confirmation.
- Web UI (nginx TLS + basic auth → gunicorn/Flask): status, time & GPS (chrony, RTC,
  u-blox presets via ubxtool), settings, session browser/download, audit viewer, docs.
- Hash-chained audit trail; install steps audited.
- Fixed IP 192.168.7.1 with DHCP for a directly connected laptop; Wi-Fi/BT disabled;
  nftables default-deny; SSH keys-only; systemd hardening; sudo whitelist.
- Build-guide generator with dependency-checked install order and service start-up order.

### Known limitations / to verify on hardware
- QMP6988 compensation constants and MPU6886 FIFO size taken from reference drivers.
- `ubxtool` preset argument syntax for RATE must be confirmed against the installed gpsd.
- udev w1 `resolution` permission rule may need adjustment for the kernel in use.
