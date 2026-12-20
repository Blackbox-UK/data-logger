# envlogger — Step-by-Step Deployment Guide (Pi + TFT43 front panel)

**Release 0.11.0** · generated 2026-12-20 19:37 UTC. Companion to `BUILD_GUIDE.md` (design,
pin-out, BOM, LED codes) and `WIRING_GUIDE.md`. This document is the *procedure*, from a blank
microSD card and an unflashed panel to a unit that has logged its first session: follow it top
to bottom on a bench with the laptop next to the Pi. Every script and configuration file it uses
is printed in full in Appendix A, so the unit can be rebuilt from this document alone.
Regenerated automatically by `tools/release.sh`; do not edit by hand.

Time required: about 2½ hours the first time, 40 minutes for later units.

**Map of the procedure**

| Part | What | Needs |
|---|---|---|
| 1 | Wire the Pi stack, sensors, LEDs, button, RTC, key switch, panel power and serial cable | bench, unpowered |
| 2–3 | Flash Raspberry Pi OS, first boot on the house network, update | internet |
| 4–5 | Install envlogger, reboot onto the fixed address 192.168.7.1, `verify.sh` | laptop ↔ Pi direct |
| 6 | Format the USB stick | — |
| 6b | **Flash the TFT43 panel firmware**, connect it, confirm the link | microSD card, 5 V |
| 7 | Web UI first login, GPS/time, settings | browser |
| 8 | First logging test from the button **and** from the panel; key switch | — |
| 9–11 | Optional read-only root, troubleshooting, updating (Pi and panel together) | — |

---

## Part 0 — Before you start

This guide assumes a **Windows laptop** using **WinSCP** for file transfer and **PuTTY** (bundled
with WinSCP) for the command line. Linux/macOS users can use `scp`/`ssh` and the optional
`scripts/deploy.sh` instead.

**Install on the laptop**
- Raspberry Pi Imager — https://www.raspberrypi.com/software/
- WinSCP — https://winscp.net (during setup tick *Install PuTTY*).

**Login**: SSH and WinSCP use the `logger` account's **password** (set in Raspberry Pi Imager). Pick a
strong one — it is the only thing protecting the shell — and record it in your unit log.

**Files to have in a folder on the laptop** (e.g. `Documents\envlogger\`)
- `envlogger-0.11.0.tar.gz` — the release tarball. Transfer it **as one file**; do not unpack it
  on Windows (that loses Linux permissions and can change line endings).
- This guide.

**Build profile: `gps`.** GPS HAT fitted.

**This build**: Pi 4B · DS18B20 (GPIO4) · DHT22 (GPIO27) · MPU6886 IMU (I2C) · button (GPIO17) ·
LEDs R/Y/G/B (GPIO22–25) · DS3231 RTC (GPIO12/13) · lock-out key
(GPIO16) · **BigTreeTech TFT43 V3.0 touch front panel** on the Pi 4's UART4 (GPIO8/9, `/dev/envlogger-tft`) ·
Uputronics GPS/RTC HAT (UART0 pins 8/10, PPS GPIO18).

**Panel firmware**: `BIGTREE_TFT43_V3.0.envlogger-0.11.0.bin` — built by GitHub Actions for
every release (*Actions → TFT43 front-panel firmware → artifact*), or `make` in `tft43-firmware/`.
**The panel and the Pi must run the same release number**; the panel's SYSTEM screen shows both.

**Supported boards**: **Pi 4B** — every MK2 logger. Pi 3B/3B+ still works (lower power, but no spare
header UART: the panel then needs the USB-to-TTL cable, §3.7 of the wiring guide); Pi 2B only without GPS
(32-bit OS; keep `imu.rate_hz` ≤ 500). The boot configuration adapts to the model automatically.
Not suitable: Zero/Zero 2 W and 3A+ (no Ethernet), Pi 1/B+ (too slow).

**You also need**: the assembled hardware (Part 1), a network with DHCP and internet for the *first*
boot only, a plain Ethernet lead, a microSD card (16 GB+, A1/A2) and one or two USB sticks.

**Conventions**: `pi$` = type into the PuTTY window (logged in to the Pi). `→` = expected result.
The Pi login account is always **`logger`**.

**WinSCP session (create once, save as "envlogger")**
- File protocol *SFTP*, host name `envlogger.local` (changes to `192.168.7.1` after Part 4),
  port 22, user name `logger`, password (tick *Save password* if the laptop is yours alone).
- *Advanced → Environment → Transfer*: set default transfer mode to **Binary**.
- Save. The **Open session in PuTTY** button (Ctrl+P) on the WinSCP toolbar gives you the `pi$` window.

---

## Part 1 — Hardware assembly

Pin-by-pin detail for every module is in **WIRING_GUIDE.md** (also on the web UI under *Wiring*);
this checklist is the order of work.

Work with the Pi **unpowered**. Tick each line.

1. ☐ Fit the heatsink set to the Pi 4B: SoC, RAM and USB controller (the enclosure has no airflow; the panel's SYSTEM screen shows the throttle flag if it is not enough).
2. ☐ Plug the **pass-through** terminal-block breakout onto the Pi (female socket down, pins up).
3. ☐ Fit the 20 mm standoffs from the HAT box to the Pi.
4. ☐ Seat the GPS HAT on the breakout's top pins with the embossed-S header, logo up; screw down.
   All sensor, button, LED and TFT power wiring goes to the breakout's terminals underneath.
5. ☐ Make the small breakout: 4.7 kΩ between GPIO4 (pin 7) and 3V3 (pin 1); four 330 Ω
   resistors, one per LED; screw terminals for button and DS18B20.
6. ☐ LEDs (discrete, long leg = anode): GPIO → 330 Ω → anode; all four cathodes → GND (pin 20).
   Red GPIO22 (pin 15) · yellow GPIO23 (pin 16) · green GPIO24 (pin 18) · blue GPIO25 (pin 22).
   Mount them in that order on the panel. A blue LED's forward voltage (~3 V) leaves little
   headroom at 3.3 V — if it looks dim, use 150 Ω for the blue one only.
7. ☐ Button: one side GPIO17 (pin 11), other side GND (pin 9). No resistor needed. Pin 1 is the
   inner-row corner pin at the SD-card end; odd pins run along the inner row, so pin 9 and pin 11 are the
   5th and 6th inner-row pins from that end, side by side. Test: press and `pinctrl get 17` reads `lo`.
8. ☐ DS18B20: red → 3V3 (pin 1), black → GND (pin 6), yellow → GPIO4 (pin 7).
9. ☐ IMU (Grove): red → 5V (pin 2/4), black → GND (pin 14), white (SDA) → GPIO2 (pin 3),
   yellow (SCL) → GPIO3 (pin 5).
9b. ☐ DS3231 RTC module: VCC → **3V3** (pin 17), GND → GND (pin 34), SDA → GPIO12 (pin 32),
   SCL → GPIO13 (pin 33). **Before fitting a CR2032, remove the module's charging diode** (the
   small SMD diode beside the 200 Ω resistor, next to the battery holder) — or fit a rechargeable LIR2032
   and leave it. Do not wire it to the IMU's I2C pins: both are address 0x68.
9a. ☐ DHT22: VCC (+) → 3V3 (pin 1), GND (−) → GND (pin 25), DATA → GPIO27 (pin 13).
   Bare 4-pin sensor: add 10 kΩ between DATA and 3V3 and leave the third pin unconnected.
   3-pin module board: the pull-up is already fitted. Mount it outside the enclosure.
10. ☐ Active GPS antenna to the HAT's SMA. Route the lead so it has sky view.
11. ☐ Do **not** connect anything to pins 8, 10, 12, 27, 28 (UART, PPS, HAT EEPROM — the HAT owns them).
11a. ☐ **Lock-out key switch**: one terminal → GPIO16 (pin 36), the other → GND (pin 34).
    Key turned to LOCK must *close* the contacts (check with a meter); if your switch is the other way
    round, set `lockout.closed_is_locked = false` in Part 7 rather than rewiring.
11b. ☐ **Front panel power**: TFT43 "RS232" header **+5V → pin 4 (5 V)** and **GND → pin 39**, via the
    breakout. The header is printed `RST · RX2 · TX2 · GND · +5V` on the board — read the silkscreen.
    RST stays unconnected.
11c. ☐ **Front panel serial — direct to the Pi 4's UART4**: panel **RX2 → pin 24 (GPIO8, TXD4)**, panel
    **TX2 → pin 21 (GPIO9, RXD4)**. 3.3 V both ends, no adapter. Twist the pair with the GND lead, keep it
    under 1 m, label it "TFT". (3B+ only: use the SH-U09G USB-to-TTL cable instead — TXD→RX2, RXD→TX2,
    GND→GND, red 5 V wire insulated and unused.)
12. ☐ Enclosure: mount the stack, fit glands, panel RJ45 and USB couplers, LEDs, button, key switch and the TFT43
    in the lid. IMU on a rigid plate to the test article; DHT22 outside the Pi's warm air.
13. ☐ Visual check for shorts on the breakout; confirm no LED is wired to 5V.
14. ☐ After Part 5, before closing the enclosure: `sudo i2cdetect -y 1` must show `68`. An empty
    grid with the IMU powered almost always means the white/yellow (SDA/SCL) wires are swapped.

---

## Part 2 — Flash the SD card

On the laptop, open **Raspberry Pi Imager**.

1. Device: Raspberry Pi 4. OS: *Raspberry Pi OS (other)* → **Raspberry Pi OS Lite (64-bit)** for a Pi 3B/3B+/4B
   or Pi 2B v1.2; **Raspberry Pi OS Lite (32-bit)** for a Pi 2B v1.1 (check the board silkscreen).
2. Storage: the microSD. Click Next → **Edit Settings**:
   - General: hostname `envlogger`; username **`logger`** (exactly this — the scripts and guides assume it) with a strong password;
     locale/timezone **UTC**; leave Wi-Fi *unticked*.
   - Services: Enable SSH → **Use password authentication**.
   - Options: untick telemetry.
3. Save, Yes, write, wait for verification. Eject.

---

## Part 3 — First boot on your normal network (internet needed)

1. Insert the SD card, connect the Pi to the router with Ethernet, apply power. The status LED
   does nothing yet (software not installed). Wait ~90 s.
2. Open the saved **envlogger** session in WinSCP (host `envlogger.local`; if that name does not
   resolve, look up the Pi's address in the router's DHCP table and use that). Accept the host key
   once. You should see the empty home folder `/home/logger`.
3. Press **Ctrl+P** (Open in PuTTY) and update the OS:
   ```
   pi$ sudo apt update && sudo apt full-upgrade -y && sudo reboot
   ```
   Wait for it to come back, SSH in again.

---

## Part 4 — Install the software

1. **Transfer the tarball with WinSCP**: in the right-hand pane you are in `/home/logger`. Drag
   `envlogger-0.11.0.tar.gz` from the left pane (laptop) to the right pane. Transfer mode must be
   *Binary* (WinSCP shows it in the transfer dialog). Wait for it to finish (~120 kB, instant).
2. **Unpack and install** in the PuTTY window:
   ```
   pi$ sudo mkdir -p /opt/envlogger
   pi$ sudo tar xzf ~/envlogger-0.11.0.tar.gz --strip-components=1 -C /opt/envlogger
   pi$ cd /opt/envlogger && sudo ./scripts/install.sh
   ```
   The installer prints a banner naming the wired interface and warning that the address becomes
   192.168.7.1 after reboot. It keeps running and logs to `/var/log/envlogger/install.log` even
   if the PuTTY window is closed or the connection drops, and ends with a *Install complete* box.
   If you are **re-running** it, the web-username prompt is skipped (the login already exists).

   What happens (all of it audited into `/var/log/envlogger/audit.jsonl`):

| # | Step | What you see / do |
|---|------|-------------------|
| 1 | `install_packages` — Install packages (apt) | apt runs for a few minutes. |
| 2 | `create_users` — Create service users and groups | silent |
| 3 | `install_app` — Install application files and default configuration | silent; keeps an existing /etc/envlogger/envlogger.toml |
| 4 | `boot_config` — Boot configuration (I2C, 1-Wire, radios off; UART/PPS/RTC for the gps profile) | silent; edits config.txt and cmdline.txt |
| 5 | `time_services` — Configure time services for the build profile | silent |
| 6 | `usb_automount` — USB drive automount | silent |
| 7 | `sudoers` — Privilege separation (sudoers whitelist) | `visudo -c` prints the parsed file OK |
| 8 | `web` — Web interface: TLS certificate, password, nginx | **Prompts:** `Web UI username:` then `New password:` twice (this is the browser login, separate from the `logger` account) |
| 9 | `systemd_enable` — Enable services in dependency order | prints created symlinks |
| 10 | `network_static` — Fixed IP 192.168.7.1/24 on the wired interface, and DHCP for a directly connected laptop | lists NetworkManager profiles; states the new address applies at reboot |
| 11 | `firewall` — Firewall, sysctl hardening, SSH settings | silent; `sshd -t` and `nft -c` validate the files; then the *Install complete* box |


Linux/macOS alternative: `./scripts/deploy.sh envlogger.local envlogger-0.11.0.tar.gz` does
steps 1–2 in one go over `scp`/`ssh`.

→ ends with a boxed **Install complete (v0.11.0). Now: sudo reboot** message. If you do not see it,
read `/var/log/envlogger/install.log` — the last lines say which step failed and why.

**Important:** from the next reboot the Pi has the fixed address **192.168.7.1** and no
route to the internet. Disconnect it from the router.

---

## Part 5 — Reboot, connect directly, verify

1. `pi$ sudo reboot`, unplug from the router, connect the Ethernet lead **directly between
   laptop and Pi**. Set the laptop's Ethernet to DHCP (it receives an address in
   192.168.7.50–99 from the Pi within ~30 s of the link coming up) or to 192.168.7.2/24 manually.
2. Watch the LEDs on power-up: all four flash → then **yellow** (ready, RTC time only) or
   **green** (GPS lock already) or **red ×1** (no USB stick — expected right now).
3. In WinSCP, edit the saved session: host name → `192.168.7.1`, save, open it. Ctrl+P for
   PuTTY, then run the checks:
   ```
   pi$ sudo /opt/envlogger/scripts/verify.sh
   ```
   → Every line `PASS`, except *USB drive mounted* (no stick yet) and possibly *gpsd reporting* /
   *chrony has sources* / *PPS pulses* until the receiver has a fix (indoors this can take
   minutes; with no sky view it never will). Fix any other `FAIL` using Part 10 before continuing.
4. Give the receiver sky view and re-run `verify.sh` after 5 minutes: PPS and gpsd lines should
   now pass and `chronyc tracking` should show `Reference ID … (PPS)`.

---

## Part 6 — Prepare the USB stick

On Windows: plug the stick into the laptop, open *This PC*, right-click the drive → **Format…** →
File system **exFAT**, Allocation unit size default, Volume label **ENVLOG** (capitals), Quick
Format → Start. Note the stick's make/serial for the deployment log.

Alternative on the Pi — also the right tool for a stick that already carries another layout (e.g. a
bootable installer image with several partitions, which Windows' Format cannot clean up). `lsblk` first
to identify the stick, e.g. `/dev/sda`; the SD card is `mmcblk0`:
```
pi$ sudo /opt/envlogger/scripts/prepare-usb.sh /dev/sda
```

Insert the stick: within 3 s the **green** (or yellow) LED should come on. `verify.sh` now passes the
USB line. Record the stick serial in `docs/DEPLOYMENT_LOG.md`.

---

## Part 6b — Flash and connect the TFT43 front panel

The panel runs envlogger's own firmware; it is flashed from its **own microSD slot**, not from the Pi.
Do this **before** connecting the serial cable, so the first thing you see proves the panel alone.

1. **Get the file**: `BIGTREE_TFT43_V3.0.envlogger-0.11.0.bin` for *this* release
   (GitHub → *Actions* → the *TFT43 front-panel firmware* run for tag `v0.11.0` → artifact; or build it
   with `make` in `tft43-firmware/`). The version in the filename must equal the Pi's `VERSION`.
2. **Card**: format a microSD (≤ 32 GB) as **FAT32**, copy the `.bin` to the **root** of the card,
   nothing else. **Don't rename it** — the panel's bootloader only takes names starting
   `BIGTREE_TFT43_V3.0` and ending `.bin`.
3. **Flash**: panel **unpowered** → insert the card → power the panel (the Pi's 5 V from step 11b is
   fine, or any 5 V bench supply; D6 red = power, D4 red = card seen). A progress bar runs for about
   10 s, then the **envlogger** splash appears. Nothing after 20 s → power off, re-seat the card firmly,
   power on; the bootloader occasionally misses the card. The file on the card is renamed `.CUR`
   when it has been flashed. Remove the card; it is not needed to run.
4. **Touch calibration**: a panel calibrated under BTT's or the CNC firmware keeps its calibration.
   If three crosses appear, tap each in turn. To redo it later, hold a finger on the screen during the
   splash, or SYSTEM → *calibrate touch*.
5. **Panel alone**: with no serial cable the panel must show **NO LINK TO LOGGER** within 5 s of the
   splash. That proves LCD, touch controller, font and the link watchdog. Turn the encoder — nothing
   should happen yet (no screens without a link).
6. **Connect the serial cable** (step 11c) with the Pi running (Part 5 done). Within 2 s the panel
   shows **HOME** with the clock, the time source and the state the LEDs show. If instead it stays on
   NO LINK: swap the two data wires at the panel end (crossing TX/RX is harmless), then
   `pi$ ls -l /dev/envlogger-tft` — on a Pi 4 it must point at a `ttyAMA*` device; if the symlink is
   missing, `grep uart4 /boot/firmware/config-envlogger.txt` and `ls /sys/bus/platform/devices/ | grep
   fe201800` (the overlay did not load → reboot after install). With the USB cable instead, `lsusb` must
   list the FTDI/CP210x/CH340 device; if it lists but no symlink, add its `idVendor:idProduct` to
   `99-envlogger-usb.rules`. The web **Faults** page shows **E55 DISPLAY LINK DOWN** while the Pi
   cannot hear the panel; it clears within 10 s of the link coming up.
7. **Check**: SYSTEM tab → `logger v0.11.0`, `panel fw v0.11.0`, `proto 1 ►`. Tap through all nine
   tabs; each should populate within a second. `verify.sh` now passes *TFT43 adapter present* and
   *TFT43 link up*.
8. **Panel does not come back after sleep / LOCK** (screen stays black on touch or UNLOCK): the LEDs and
   web page are unaffected; power-cycle the panel and report it — it is the SSD1963 wake sequence in
   `lcd_sleep()`. **Encoder turns the tabs the wrong way**: note it; the sign is one line in
   `encoder_read()`. **Screen stays dark or inverted brightness**: backlight PWM polarity on PD12,
   also one line. These three are the only untested-on-hardware areas of the panel firmware.

---

## Part 7 — Web interface first-time setup

1. Browse to **https://192.168.7.1/**. Accept the self-signed certificate warning — or, once, use
   WinSCP to copy `/etc/envlogger/tls/cert.pem` to the laptop, double-click it → *Install
   Certificate* → Local Machine → *Trusted Root Certification Authorities*, so the warning goes away.
   Log in with the web user/password you set in Part 4.
2. **Status**: state READY, USB mounted, time source shown. If it says `RTC`, wait for a fix.
3. **Time** **and GPS**:
   - **GPS** page: receiver `/dev/ttyAMA0 @ 115200`, fix 3D, Corrections `DGPS/SBAS` (1–3 min after
     fix, southern sky needed for EGNOS), PPS *Pulsing* (up to 12 min from cold). Constellations and
     SBAS are applied at every boot from the config; change them here only if a deployment needs it.
   - **Time** page: when source shows `GPS+PPS`, click **Write system time to RTC** once.
     Confirm chrony offset is in the microsecond range.
4. **Settings** — set for this deployment (every change is audited):
- `env3.sht30_heater` (default `False`)
- `gps.constellations` (default `['GPS', 'GALILEO', 'GLONASS', 'SBAS', 'QZSS']`)
- `gps.nav_rate_hz` (default `1`)
- `gps.nmea_logging` (default `True`)
- `gps.raw_ubx_logging` (default `False`)
- `gps.sbas` (default `True`)
- `gps.sbas_service` (default `auto`)
- `imu.accel_range_g` (default `16`)
- `imu.gyro_range_dps` (default `2000`)
- `imu.rate_hz` (default `500`)
- `imu.scale_correction` (default `1.0`)
- `imu.shock_threshold_g` (default `4.0`)
- `imu.shock_window_ms` (default `20`)
- `logging.auto_start_on_boot` (default `False`)
- `logging.position_logging` (default `True`)
- `logging.rotation_minutes` (default `60`)

   In particular set `imu.rate_hz` / `imu.shock_threshold_g` for the test and
   `logging.position_logging` on/off. Changes are refused while logging.
5. **Audit**: confirm *Chain check: N records verified* and that your setting changes appear
   with your username.

---

## Part 8 — First logging test

1. Short-press the button → **blue heartbeat**. Tap the enclosure a few times.
2. After 60 s short-press again → **red+blue flashing** (flushing/unmounting) then **green+blue flashing** (safe to remove).
3. Pull the stick, open it on the laptop. In `SESSION_<timestamp>/`:
   - `meta.json` has `version`, `time_at_start.source`, `position_logging`.
   - `imu_000.csv` has roughly `60 × imu.rate_hz` rows; `imu_summary.csv` 60 rows; `shocks.csv`
     has your taps; `env.csv` 60 rows with `dht22_temp_c`, `dht22_rh_pct`, `imu_temp_c` and one
     `ds18b20_<id>` column per probe (DHT22 values repeat every other row — it updates every 2 s);
     `gps.csv` 60 rows; `health.csv` 6 rows.
   - `sha256sum -c manifest.sha256` → all `OK` (Windows: `certutil -hashfile <file> SHA256`).

4. Reinsert the stick — green LED returns. Web UI → Sessions shows the run.
5. **Same again from the panel**: HOME → **START LOGGING** (one touch) → state LOGGING on the panel,
   blue heartbeat on the LEDs. Watch MOTION while you tap the enclosure. After 30 s touch **STOP** →
   the confirm dialog → **YES, STOP** → the panel goes full-screen **SAVING — DO NOT REMOVE THE STICK**,
   then SAFE TO REMOVE. Try it with the encoder too: press = STOP dialog, turn to YES, press.
   Audit page must show `tft start` and `tft stop` with actor `tft`.
6. **Key switch**: start a session, turn the key to **LOCK** → padlock in the panel header, amber
   "LOCKED — screen off in 10" countdown, then the screen goes fully dark; the blue LED keeps beating.
   Touch the screen → it wakes for 10 s showing the LOCKED toast and **does not stop logging**; the
   web Faults page lists **E57 PANEL LOCKED** (INFO). Turn the key to **UNLOCK** → screen on at once.
   Audit shows `key panel_locked` / `key panel_unlocked`. Stop the session from the button.
7. **Panel sleep**: with a session running and the key unlocked, leave the panel alone for 60 s → it
   goes dark (power saving). A touch wakes it without acting; stopping the session wakes it by itself.
8. Hold the button 3 s → all four LEDs steady, panel shows SHUTDOWN → wait 20 s → remove power.
   Re-apply power and confirm it returns to READY on its own, panel following within seconds.
   Add a line to `docs/DEPLOYMENT_LOG.md` (Pi serial, stick serial, panel flashed version, key sense).

---

## Part 9 — Optional: lock the SD card (read-only root)

Do this last, only for units going onto a rig where power will be cut abruptly.
```
pi$ sudo raspi-config     # Performance Options → Overlay File System → Enable → also write-protect boot → reboot
```
Consequences: web-UI setting changes and the on-device audit log no longer survive a reboot
(they live in RAM). Configure everything **before** enabling, and note "overlay on" in the
deployment log. To update software later: disable the overlay, reboot, update, re-enable.

---

## Part 10 — Troubleshooting

| Symptom | Check | Fix |
|---|---|---|
| No LED ever lights but `systemctl status envlogger` is running | `sudo journalctl -u envlogger -b | grep -i 'LEDS DISABLED\|Fallback'` | GPIO backend failed (should not happen since 0.5.6). Test: `cd /tmp && sudo -u envlogger python3 -c "from gpiozero import LED; import time; l=LED(22); l.on(); time.sleep(2)"` |
| Button press does nothing (LED stays green) | Web UI *Start logging* works? `pinctrl get 17` reads `lo` while pressed? `journalctl -u envlogger -b \| grep -i button` | Web works + pin never goes `lo` → wiring: switch between pin 11 (GPIO17) and GND. Journal shows `BUTTON DISABLED` → GPIO problem |
| No LED ever lights | `pi$ systemctl status envlogger` | LED polarity (long leg to the resistor/GPIO, short leg to GND); `journalctl -u envlogger -b` |
| One LED never lights | swap it with a known-good one | That LED reversed or its resistor/GPIO wiring |
| Red ×1 | `pi$ lsblk -f` shows stick but no mount | Label must be exactly `ENVLOG`, exFAT/FAT; `pi$ sudo systemctl start envlogger-usb` and read the error |
| Red ×2 | `df -h /media/logger` | Stick full — copy off and reformat |
| Red ×3, or journal says `/dev/i2c-1: No such file` | `ls /dev/i2c*`; `lsmod | grep i2c_dev` | `i2c-dev` module not loaded: `sudo modprobe i2c-dev`; the installer writes `/etc/modules-load.d/envlogger.conf` since 0.5.6 |
| Red ×3 | `pi$ i2cdetect -y 1` | 0x68 missing: IMU Grove wiring (white=SDA, yellow=SCL), 5V on red |
| DHT22 columns empty / `verify.sh` DHT22 FAIL | `ls /sys/bus/iio/devices/*/name`; `dmesg | grep dht` | Overlay not loaded (reboot after install), DATA on wrong pin, missing 10 kΩ pull-up, lead too long. Occasional single failed reads are normal |
| Red ×4 | `dmesg | tail` | Stick I/O errors — replace stick |
| `verify.sh`: no `/dev/rtc0`, or two RTCs | `dmesg \| grep -i rtc`; `ls /dev/rtc*` | DS3231 wiring (3V3, SDA pin 32, SCL pin 33), or an old `i2c-rtc,rv3028` line left in config.txt |
| Clock wrong after a long time off, `oscillator` / `low` in dmesg | battery | CR2032 flat, or never fitted; replace, then set from GPS/browser |
| No DS18B20 (`ls /sys/bus/w1/devices` empty) | pull-up fitted? `config-envlogger.txt` included? | Check `grep include /boot/firmware/config.txt`; 4.7 kΩ to 3V3 on GPIO4 |
| Yellow LED stays on (sysclock profile) | Time page: *clock has NOT been set* | Set the clock from the laptop (Part 7). Logging still works; note the time on the run sheet |
| Session times look hours/days wrong | `meta.json` → `time_at_start.source` = `SYSCLOCK-UNSET` | Expected without GPS: run `tools/retime.py` with the run-sheet times |
| No PPS (`ppstest /dev/pps0` silent) *(gps)* | receiver has no fix yet | Antenna outdoors; `gpsmon` shows sats. PPS only starts after a fix |
| `gpsd` no data *(gps)* | `pi$ sudo systemctl status gpsd; ls -l /dev/ttyAMA0` | `cmdline.txt` still has `console=serial0`? `disable-bt` overlay applied? Reboot after install |
| chrony stays `RTC` *(gps)* | `chronyc sources -v` | Wait for PPS; `chronyc makestep` from the Time page once GPS is up |
| Browser: 502 | `systemctl status envlogger-web` | Daemon socket missing → restart `envlogger` then `envlogger-web` |
| Browser: can't connect | `ip -4 a` on Pi; laptop IP | Laptop must be 192.168.7.x; firewall allows 443 only on the wired interface |
| WinSCP: *Access denied* | Username `logger`, password as set in Imager | Caps lock / keyboard layout; after 4 failed tries the connection drops — reconnect |
| WinSCP can't find `envlogger.local` | router DHCP table | Use the IP address instead; mDNS needs Bonjour on Windows (installing iTunes/Bonjour Print Services provides it) |
| Forgotten password | — | Mount the SD card's boot partition on the laptop and create `userconf.txt` per the Raspberry Pi docs, or re-flash (15 minutes; no data lives on the card) |
| Pi still gets a DHCP address after reboot | Find it on the router, log in, `pi$ sudo /opt/envlogger/scripts/netcheck.sh` (interface name, profiles, NM errors, install log) | `sudo nmcli con up envlogger-eth0`; check `/etc/NetworkManager/conf.d/envlogger.conf` exists; `journalctl -b -u NetworkManager` for the activation error; `verify.sh` lists any other profile that still autoconnects |
| Install stopped / session dropped part-way | `pi$ tail -40 /var/log/envlogger/install.log` | Since 0.5.4 the installer survives a disconnect; just re-run it — every step is safe to repeat |
| Image uses dhcpcd, not NetworkManager (`systemctl status dhcpcd` active) | — | `install.sh` writes `/etc/dhcpcd.conf` instead; check the `# envlogger static` block is there |
| Windows doesn't show the stick (Pi mounts it fine) | `sudo sfdisk -l /dev/sda` type is *Linux filesystem* | `sudo sfdisk --part-type /dev/sda 1 EBD0A0A2-B9E5-4433-87C0-68B6B72699C7` (Microsoft basic data); `prepare-usb.sh` does this since 0.5.10 |
| Laptop gets no address (169.254.x.x) | `pi$ systemctl status dnsmasq; journalctl -u dnsmasq` | Set the laptop to 192.168.7.2/24 manually as a workaround; dnsmasq needs eth0 link up and port 67 open in nftables |
| Panel: NO LINK TO LOGGER, daemon running | `ls -l /dev/envlogger-tft`; web Faults shows E55 | No symlink on a Pi 4 → `dtoverlay=uart4` not active (reboot after install); symlink present → swap RX2/TX2 (pins 24/21); `journalctl -u envlogger -b \| grep -i tft` for open/write errors. USB cable: `lsusb` must list the chip |
| Panel: shows HOME but START does nothing, toast shows a fault code | that code on the web Faults page | The Pi refused — a FAULT blocks sessions. Same answer the button gives |
| Panel: every touch shows "LOCKED" | key position; web Status padlock | Key is in LOCK (or wired the other sense — set `lockout.closed_is_locked = false`) |
| Panel: web Status says *Lock-out key switch disabled* | `journalctl -u envlogger -b \| grep -i lock-out` | GPIO16 not available (E54); panel stays unlocked — fail-open by design |
| Panel: versions differ on SYSTEM screen | `cat /opt/envlogger/VERSION` vs panel | Re-flash the panel with this release's `.bin` (Part 6b); proto mismatch is shown, not fatal |
| Panel: stays dark after sleep or UNLOCK | LEDs/web fine? | Power-cycle the panel; report — `lcd_sleep()` wake timing |
| Panel: progress bar never appears when flashing | card format, filename | FAT32 (not exFAT), ≤ 32 GB, file in root, name begins `BIGTREE_TFT43_V3.0`; re-seat the card |
| Need internet for apt | — | Plug into the router and: `pi$ sudo nmcli con add type ethernet ifname eth0 con-name tmp-dhcp ipv4.method auto && sudo nmcli con up tmp-dhcp`; afterwards `sudo nmcli con delete tmp-dhcp` and reboot |

---

## Part 11 — Updating a unit to a new release

1. WinSCP (session `192.168.7.1`): drag the new `envlogger-<new>.tar.gz` into `/home/logger`.
2. PuTTY:
   ```
   pi$ sudo /opt/envlogger/scripts/update.sh ~/envlogger-<new>.tar.gz
   ```
`update.sh` refuses while logging or while the overlay is enabled, keeps the previous version
in `/opt/envlogger.prev-<old>`, re-runs the installer and writes a `software_update` audit record.
Re-run `verify.sh` afterwards. Read the new release's `CHANGELOG.md` section first for any
manual steps.
3. **Re-flash the panel** with the same release's `BIGTREE_TFT43_V3.0.envlogger-<new>.bin` (Part 6b,
   steps 1–3). The Pi and the panel are released together; a version mismatch is shown on the
   panel's SYSTEM screen. The protocol tolerates additive changes, so an old panel keeps working
   on a new Pi until you get to it — but don't leave it that way.

---

## Appendix A — Every script and configuration file (v0.11.0)


### `scripts/install.sh`
```bash
#!/usr/bin/env bash
# envlogger installer - idempotent. Run as root from /opt/envlogger.
# Each step is a function named step_<id>; ids match tools/steps.toml and the order below is
# checked by tools/check_order.py against the declared dependencies.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }
# Survive an SSH disconnect: ignore hangup and log everything, so the install always finishes
# and you can read what happened in /var/log/envlogger/install.log afterwards.
trap '' HUP PIPE
mkdir -p /var/log/envlogger
exec > >(tee -a --output-error=warn /var/log/envlogger/install.log) 2>&1
echo "===== envlogger install $(date -u '+%Y-%m-%dT%H:%M:%SZ') ====="
[ "$HERE" = "/opt/envlogger" ] || echo "WARNING: expected to run from /opt/envlogger (got $HERE)"
VERSION="$(cat "$HERE/VERSION")"
PI_USER=logger
if [ "${SUDO_USER:-}" != "$PI_USER" ]; then echo "WARNING: expected to be run as: sudo ./scripts/install.sh from the '$PI_USER' account (got '${SUDO_USER:-root}')"; fi
id "$PI_USER" &>/dev/null || { echo "ERROR: Pi account '$PI_USER' does not exist - create it in Raspberry Pi Imager (see DEPLOYMENT_GUIDE Part 2)"; exit 1; }
BOOT=/boot/firmware; [ -d $BOOT ] || BOOT=/boot
AUDIT=/var/log/envlogger/audit.jsonl
# Build profile from the *installed* config if present (so re-runs honour edits), else the repo default.
CFG=/etc/envlogger/envlogger.toml; [ -f $CFG ] || CFG="$HERE/config/envlogger.toml"
PROFILE="$(python3 -c "import tomllib,sys;print('gps' if tomllib.load(open(sys.argv[1],'rb'))['gps']['enabled'] else 'sysclock')" "$CFG")"
echo "Build profile: $PROFILE  (set [gps] enabled in $CFG to change)"
read -r RTC_EN RTC_CHIP RTC_SDA RTC_SCL < <(python3 -c "import tomllib,sys;r=tomllib.load(open(sys.argv[1],'rb')).get('rtc',{});print(int(bool(r.get('enabled'))),r.get('chip','ds3231'),r.get('sda_gpio',12),r.get('scl_gpio',13))" "$CFG")
echo "Battery RTC: $([ "$RTC_EN" = 1 ] && echo "$RTC_CHIP on GPIO$RTC_SDA/$RTC_SCL" || echo none)"
# Detect the wired interface: never assume eth0 (Bookworm may use enx.../end0 names).
IFACE="$(ip -o link show | awk -F': ' '$2 ~ /^(eth|en)/ {print $2; exit}')"
[ -n "$IFACE" ] || { echo "ERROR: no wired Ethernet interface found (ip link)"; exit 1; }
CUR_IP="$(ip -4 -o addr show "$IFACE" | awk '{print $4}' | head -1)"
cat <<BANNER

  ###################################################################
  #  Wired interface: $IFACE   current address: ${CUR_IP:-none}
  #  After this install and a REBOOT the Pi will be at 192.168.7.1
  #  (static, no DHCP). Connect the laptop directly to the Pi and
  #  browse to https://192.168.7.1/  or  ssh logger@192.168.7.1
  #  Full log: /var/log/envlogger/install.log
  ###################################################################

BANNER
log(){ echo -e "\e[1;34m[install]\e[0m $*"; }
audit(){ PYTHONPATH="$HERE" python3 -m envlogger.audit "$AUDIT" "install:${SUDO_USER:-root}" "$1" "${2:-{\}}" >/dev/null || true
         id envlogger &>/dev/null && chown envlogger:envlogger "$AUDIT" 2>/dev/null || true; }   # daemon must be able to append

step_install_packages(){
  export DEBIAN_FRONTEND=noninteractive
  apt-get update || log "apt-get update failed (no internet? fine for a re-run) - using cached package lists"
  apt-get install -y i2c-tools nginx-light gunicorn python3-flask python3-smbus2 python3-gpiozero python3-lgpio \
      python3-jinja2 exfatprogs nftables apache2-utils rsync dnsmasq python3-serial
  if [ "$PROFILE" = gps ]; then
    apt-get install -y gpsd gpsd-clients chrony pps-tools python3-gps
  else
    apt-get purge -y chrony gpsd 2>/dev/null || true
  fi
  if [ "$PROFILE" = gps ] || [ "$RTC_EN" = 1 ]; then
    apt-get purge -y fake-hwclock || true          # a real RTC is the clock
  else
    apt-get install -y fake-hwclock                 # no RTC at all: restore last-known time at boot (docs/SOP_TIME.md)
  fi
  apt-get autoremove -y
}

step_create_users(){
  getent group envlogger >/dev/null || groupadd --system envlogger
  getent group i2c >/dev/null || groupadd --system i2c
  getent group gpio >/dev/null || groupadd --system gpio
  id envlogger &>/dev/null || useradd --system --gid envlogger --groups i2c,gpio,dialout --home /var/lib/envlogger --shell /usr/sbin/nologin envlogger
  usermod -aG systemd-journal envlogger
  id envlogger-web &>/dev/null || useradd --system --gid envlogger --home /nonexistent --shell /usr/sbin/nologin envlogger-web
  usermod -aG envlogger www-data
}

step_install_app(){
  install -d -m 0750 -o envlogger -g envlogger /var/lib/envlogger /var/log/envlogger /media/logger
  install -d -m 0755 /etc/envlogger
  [ -f /etc/envlogger/envlogger.toml ] || install -m 0644 "$HERE/config/envlogger.toml" /etc/envlogger/envlogger.toml
  [ -f /var/lib/envlogger/web_secret ] || { head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > /var/lib/envlogger/web_secret; chown envlogger:envlogger /var/lib/envlogger/web_secret; chmod 0640 /var/lib/envlogger/web_secret; }
  chown -R root:root "$HERE"; chmod -R a+rX,go-w "$HERE"
  find "$HERE" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
  install -m 0644 "$HERE/system/envlogger.service" "$HERE/system/envlogger-web.service" "$HERE/system/envlogger-gpsconf.service" /etc/systemd/system/
  sed "s/@UID@/$(id -u envlogger)/; s/@GID@/$(id -g envlogger)/" "$HERE/system/envlogger-usb.service" > /etc/systemd/system/envlogger-usb.service
  chown envlogger:envlogger /var/lib/envlogger /var/log/envlogger; [ -f "$AUDIT" ] && chown envlogger:envlogger "$AUDIT" || true
  install -m 0644 "$HERE/system/99-envlogger-usb.rules" /etc/udev/rules.d/
  systemctl daemon-reload; udevadm control --reload
}

step_boot_config(){
  install -m 0644 "$HERE/system/modules-envlogger.conf" /etc/modules-load.d/envlogger.conf
  modprobe i2c-dev 2>/dev/null || true
  install -m 0644 "$HERE/system/config-envlogger.txt" $BOOT/config-envlogger.txt
  grep -q '^include config-envlogger.txt' $BOOT/config.txt || echo 'include config-envlogger.txt' >> $BOOT/config.txt
  if [ "$RTC_EN" = 1 ]; then
    sed "s/@CHIP@/$RTC_CHIP/g; s/@SDA@/$RTC_SDA/g; s/@SCL@/$RTC_SCL/g" "$HERE/system/config-envlogger-rtc.txt" > $BOOT/config-envlogger-rtc.txt
    grep -q '^include config-envlogger-rtc.txt' $BOOT/config.txt || echo 'include config-envlogger-rtc.txt' >> $BOOT/config.txt
  else
    sed -i '/^include config-envlogger-rtc.txt/d' $BOOT/config.txt; rm -f $BOOT/config-envlogger-rtc.txt
  fi
  if [ "$PROFILE" = gps ]; then
    install -m 0644 "$HERE/system/config-envlogger-gps.txt" $BOOT/config-envlogger-gps.txt
    grep -q '^include config-envlogger-gps.txt' $BOOT/config.txt || echo 'include config-envlogger-gps.txt' >> $BOOT/config.txt
    sed -i -E 's/console=serial0,115200 ?//; s/console=ttyAMA0,115200 ?//' $BOOT/cmdline.txt
    systemctl disable --now serial-getty@ttyAMA0.service serial-getty@serial0.service 2>/dev/null || true
  else
    sed -i '/^include config-envlogger-gps.txt/d' $BOOT/config.txt; rm -f $BOOT/config-envlogger-gps.txt
  fi
  systemctl disable --now hciuart.service bluetooth.service wpa_supplicant.service 2>/dev/null || true
  systemctl mask hciuart.service bluetooth.service wpa_supplicant.service 2>/dev/null || true
}

step_time_services(){
  # No NTP source on an isolated network in either profile
  systemctl disable --now systemd-timesyncd.service 2>/dev/null || true
  if [ "$PROFILE" = gps ]; then
    install -m 0644 "$HERE/system/gpsd.default" /etc/default/gpsd
    install -d /etc/chrony/conf.d
    install -m 0644 "$HERE/system/chrony-envlogger.conf" /etc/chrony/conf.d/envlogger.conf
    systemctl disable gpsd.socket 2>/dev/null || true   # gpsd runs as a service with -n, not socket-activated
  else
    if [ "$RTC_EN" != 1 ]; then
      # no RTC: fake-hwclock saves the time hourly and at shutdown (Trixie: -load / -save(+timer) units)
      systemctl enable fake-hwclock-load.service fake-hwclock-save.timer 2>/dev/null || systemctl enable fake-hwclock.service 2>/dev/null || true
    fi
  fi
}

step_usb_automount(){
  # nothing else to install here - files placed in install_app; ensure mountpoint perms
  install -d -m 0750 -o envlogger -g envlogger /media/logger
}

step_sudoers(){
  install -m 0440 "$HERE/system/sudoers-envlogger" /etc/sudoers.d/envlogger.tmp
  visudo -cf /etc/sudoers.d/envlogger.tmp && mv /etc/sudoers.d/envlogger.tmp /etc/sudoers.d/envlogger
}

step_web(){
  install -d -m 0750 -g www-data /etc/envlogger/tls
  if [ ! -f /etc/envlogger/tls/cert.pem ]; then
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 3650 \
      -subj "/CN=envlogger" -addext "subjectAltName=DNS:envlogger,IP:192.168.7.1" \
      -keyout /etc/envlogger/tls/key.pem -out /etc/envlogger/tls/cert.pem 2>/dev/null
    chgrp www-data /etc/envlogger/tls/key.pem; chmod 0640 /etc/envlogger/tls/key.pem
  fi
  if [ ! -f /etc/envlogger/htpasswd ]; then
    read -rp "Web UI username: " WEBUSER </dev/tty
    htpasswd -B -c /etc/envlogger/htpasswd "$WEBUSER" </dev/tty
    chgrp www-data /etc/envlogger/htpasswd; chmod 0640 /etc/envlogger/htpasswd
  else
    log "web login already exists ($(cut -d: -f1 /etc/envlogger/htpasswd | tr '\n' ' ')) - to add/change: sudo htpasswd -B /etc/envlogger/htpasswd <user>"
  fi
  install -m 0644 "$HERE/system/nginx-envlogger.conf" /etc/nginx/sites-available/envlogger
  ln -sf /etc/nginx/sites-available/envlogger /etc/nginx/sites-enabled/envlogger
  rm -f /etc/nginx/sites-enabled/default
  nginx -t
}

step_systemd_enable(){
  systemctl daemon-reload
  systemctl enable envlogger.service envlogger-web.service nginx.service nftables.service
  if [ "$PROFILE" = gps ]; then systemctl enable gpsd.service chrony.service envlogger-gpsconf.service
  else systemctl disable envlogger-gpsconf.service 2>/dev/null || true; fi
}

step_network_static(){
  # DHCP server for the laptop (eth0 only, no DNS). bind-dynamic lets it start before eth0 is up.
  sed "s/@IFACE@/$IFACE/" "$HERE/system/dnsmasq-envlogger.conf" > /etc/dnsmasq.d/envlogger.conf
  systemctl enable dnsmasq.service
  if systemctl is-enabled --quiet NetworkManager 2>/dev/null || systemctl is-active --quiet NetworkManager; then
    install -d -m 0755 /etc/NetworkManager/conf.d
    install -m 0644 "$HERE/system/NetworkManager-envlogger.conf" /etc/NetworkManager/conf.d/envlogger.conf
    sed "s/@IFACE@.*/$IFACE/" "$HERE/system/eth0-static.nmconnection" > /etc/NetworkManager/system-connections/envlogger-eth0.nmconnection
    chmod 0600 /etc/NetworkManager/system-connections/envlogger-eth0.nmconnection; chown root:root /etc/NetworkManager/system-connections/envlogger-eth0.nmconnection
    nmcli connection reload
    # Every other Ethernet profile (e.g. the auto-created "Wired connection 1", or one made by
    # Imager) is set to never autoconnect, so ours is the only candidate at boot.
    nmcli -t -f UUID,TYPE connection show | awk -F: '$2=="802-3-ethernet"{print $1}' | while read -r u; do
      [ "$u" = "5b1c9e2a-7f3d-4c8e-9a61-0e2f4d6b8c10" ] && continue
      nmcli connection modify uuid "$u" connection.autoconnect no || true
      log "disabled autoconnect on NM profile $u"
    done
    nmcli connection show envlogger-eth0 >/dev/null || { echo "ERROR: NetworkManager did not load envlogger-eth0"; exit 1; }
    log "NetworkManager profiles now:"; nmcli -f NAME,TYPE,DEVICE,AUTOCONNECT,AUTOCONNECT-PRIORITY connection show
    log "Static IP profile installed for $IFACE (NetworkManager). It takes effect at REBOOT (not now, so this session survives)."
  elif [ -f /etc/dhcpcd.conf ]; then
    grep -q '^# envlogger static' /etc/dhcpcd.conf || { echo '# envlogger static'; sed "s/@IFACE@/$IFACE/" "$HERE/system/dhcpcd-envlogger.conf"; } >> /etc/dhcpcd.conf
    log "Static IP configured in /etc/dhcpcd.conf (dhcpcd image). Takes effect at reboot."
  else
    echo "ERROR: neither NetworkManager nor dhcpcd found - cannot configure the static address"; exit 1
  fi
}

step_firewall(){
  sed "s/@IFACE@/$IFACE/g" "$HERE/system/nftables.conf" > /etc/nftables.conf; chmod 0755 /etc/nftables.conf
  nft -c -f /etc/nftables.conf
  install -m 0644 "$HERE/system/sysctl-envlogger.conf" /etc/sysctl.d/90-envlogger.conf
  install -m 0644 "$HERE/system/sshd-envlogger.conf" /etc/ssh/sshd_config.d/envlogger.conf
  sshd -t
}

run_step(){ log "step: $1"; "step_$1"; audit "install_step" "{\"step\":\"$1\",\"version\":\"$VERSION\"}"; }

audit "install_begin" "{\"version\":\"$VERSION\"}"
run_step install_packages
run_step create_users
run_step install_app
run_step boot_config
run_step time_services
run_step usb_automount
run_step sudoers
run_step web
run_step systemd_enable
run_step network_static
run_step firewall
audit "install_complete" "{\"version\":\"$VERSION\"}"
chown envlogger:envlogger "$AUDIT"
cat <<DONE

  ###################################################################
  #  Install complete (v$VERSION).  Now:  sudo reboot
  #  Then connect the laptop DIRECTLY to the Pi and use 192.168.7.1
  #  If 192.168.7.1 does not answer, find the Pi on your router and run
  #     sudo /opt/envlogger/scripts/netcheck.sh
  #  and read /var/log/envlogger/install.log
  ###################################################################
DONE
sync; sleep 0.3
sync; sleep 0.3
```

### `scripts/verify.sh`
```bash
#!/usr/bin/env bash
# Post-reboot verification. Prints PASS/FAIL per check; exit code = number of failures.
set -u
fails=0
PROFILE="$(python3 -c "import tomllib;print('gps' if tomllib.load(open('/etc/envlogger/envlogger.toml','rb'))['gps']['enabled'] else 'sysclock')")"
echo "Build profile: $PROFILE"
chk(){ if eval "$2" >/dev/null 2>&1; then echo "PASS  $1"; else echo "FAIL  $1"; fails=$((fails+1)); fi; }
chk "/dev/i2c-1 present (i2c-dev module)" "test -e /dev/i2c-1"
chk "lgpio usable as envlogger user" "cd /var/lib/envlogger && sudo -u envlogger python3 -c 'import lgpio; h=lgpio.gpiochip_open(0); lgpio.gpiochip_close(h)'"
i2c="$(i2cdetect -y 1 2>/dev/null)"
chk "I2C 0x68 MPU6886" "grep -qi ' 68' <<<'$i2c'"
ENV3="$(python3 -c "import tomllib;print(tomllib.load(open('/etc/envlogger/envlogger.toml','rb'))['env3']['enabled'])")"
[ "$ENV3" = True ] && for a in "44 SHT30" "70 QMP6988"; do set -- $a; chk "I2C 0x$1 $2" "grep -qi ' $1' <<<'$i2c'"; done
chk "1-Wire probe(s) present" "ls /sys/bus/w1/devices/ | grep -q '^28-'"
chk "TFT43 serial present (/dev/envlogger-tft -> $(readlink /dev/envlogger-tft 2>/dev/null || echo missing))" "test -e /dev/envlogger-tft"
if grep -q 'Raspberry Pi 4' /proc/device-tree/model 2>/dev/null; then
  chk "Pi 4: UART4 enabled for the panel (fe201800.serial)" "test -d /sys/bus/platform/devices/fe201800.serial"
fi
chk "pyserial importable" "python3 -c 'import serial'"
chk "DHT22 IIO device present" "grep -qs dht11 /sys/bus/iio/devices/iio:device*/name"
chk "DHT22 reading (may need a retry)" "for i in 1 2 3; do cat /sys/bus/iio/devices/iio:device*/in_humidityrelative_input 2>/dev/null && break; sleep 2; done"
if [ "$PROFILE" = gps ]; then
  for a in "42 GPS" "52 RTC"; do set -- $a; chk "I2C 0x$1 $2" "grep -qi ' $1' <<<'$i2c' || grep -q 'UU' <<<'$i2c'"; done
  chk "RTC device /dev/rtc0" "test -e /dev/rtc0"
  chk "RTC readable" "hwclock -r"
  chk "system clock was set from the RTC at boot" "journalctl -b -k --no-pager | grep -qi 'rtc-\(ds3231\|ds1307\|rv3028\).*setting system clock'"
  chk "RTC battery/oscillator OK" "! journalctl -b -k --no-pager | grep -qiE 'rtc-(ds3231|ds1307|rv3028).*(invalid|oscillator|low)'"
  chk "exactly one RTC (/dev/rtc0 only)" "[ \$(ls /dev/rtc[0-9]* 2>/dev/null | wc -l) -eq 1 ]"
  chk "RTC is the DS3231 on the GPIO bus" "grep -q ds3231 /sys/class/rtc/rtc0/name 2>/dev/null || grep -q ds3231 /sys/class/rtc/rtc0/device/name 2>/dev/null"
  chk "fake-hwclock absent (RTC is the clock)" "! dpkg -s fake-hwclock >/dev/null 2>&1"
  chk "chrony rtcsync configured" "grep -q '^rtcsync' /etc/chrony/conf.d/envlogger.conf"
  chk "PPS device /dev/pps0" "test -e /dev/pps0"
  chk "PPS pulses arriving (3 s)" "timeout 3 ppstest /dev/pps0 | grep -q 'assert'"
  chk "UART free of console" "! grep -q console=serial0 /boot/firmware/cmdline.txt"
else
  chk "fake-hwclock enabled (load at boot)" "systemctl is-enabled --quiet fake-hwclock-load 2>/dev/null || systemctl is-enabled --quiet fake-hwclock"
  chk "chrony absent (sysclock profile)" "! command -v chronyc"
  echo "INFO  system clock now: $(date -u '+%Y-%m-%d %H:%M:%S UTC')  <- set it from the web UI Time page before deployment"
fi
chk "Bluetooth disabled" "! systemctl is-active --quiet bluetooth"
chk "Wi-Fi absent" "! ip link show wlan0"
for s in envlogger envlogger-web nginx nftables NetworkManager; do chk "service $s active" "systemctl is-active --quiet $s"; done
if [ "$PROFILE" = gps ]; then
  for s in gpsd chrony; do chk "service $s active" "systemctl is-active --quiet $s"; done
  chk "gpsd reporting (TPV)" "timeout 5 gpspipe -w -n 10 | grep -q TPV"
  chk "chrony has sources" "chronyc sources | grep -qE 'GPS|PPS'"
  chk "receiver config service ran OK" "systemctl show envlogger-gpsconf -p Result | grep -q success"
  chk "SBAS enabled in receiver" "UBXOPTS='-P 18' timeout 20 ubxtool -w 2 -p CFG-GNSS | grep -A1 'gnssId 1 ' | grep -qi 'x0101000[1-9]\|enabled'"
  chk "SBAS corrections being applied (DGPS status)" "timeout 8 gpspipe -w -n 20 | grep -q '\"status\":2'"
  chk "GPS page API" "curl -ks -o /dev/null -w '%{http_code}' --unix-socket /run/envlogger/web.sock http://localhost/api/gps | grep -q 200"
fi
IFACE="$(ip -o link show | awk -F': ' '$2 ~ /^(eth|en)/ {print $2; exit}')"; echo "Wired interface: $IFACE"
chk "$IFACE is 192.168.7.1" "ip -4 addr show $IFACE | grep -q '192.168.7.1/24'"
chk "$IFACE has no DHCP-assigned address" "[ \$(ip -4 addr show $IFACE | grep -c 'inet ') -eq 1 ]"
chk "sshd running" "systemctl is-active --quiet ssh"
chk "no other NM ethernet profile autoconnects" "! nmcli -t -f NAME,TYPE,AUTOCONNECT con show 2>/dev/null | grep 802-3-ethernet | grep -v '^envlogger-eth0:' | grep -q ':yes\$'"
chk "dnsmasq (laptop DHCP) active" "systemctl is-active --quiet dnsmasq"
chk "nftables ruleset loaded" "nft list ruleset | grep -q 'dport { 22, 80, 443 }'"
chk "sshd: no root login" "sshd -T | grep -q 'permitrootlogin no'"
chk "control socket" "test -S /run/envlogger/control.sock"
chk "web socket" "test -S /run/envlogger/web.sock"
chk "TFT43 link up (daemon reports no E55; needs the panel powered and flashed)" "! curl -ks --unix-socket /run/envlogger/web.sock http://localhost/api/faults | grep -q '\"E55\"'"
chk "web app answers behind nginx (401 expected without login)" "curl -ks -o /dev/null -w '%{http_code}' --unix-socket /run/envlogger/web.sock http://localhost/ | grep -qE '200|302'"
chk "HTTPS answers" "curl -ks -o /dev/null -w '%{http_code}' https://192.168.7.1/ | grep -q 401"
chk "USB drive mounted (label ENVLOG)" "mountpoint -q /media/logger"
chk "audit chain intact" "PYTHONPATH=/opt/envlogger python3 -m envlogger.audit /var/log/envlogger/audit.jsonl verify"
[ "$PROFILE" = gps ] && { echo; echo "chrony tracking:"; chronyc tracking 2>/dev/null | head -4; }
echo; echo "$fails failure(s)"; exit $fails
```

### `scripts/deploy.sh`
```bash
#!/usr/bin/env bash
# Run on your LAPTOP. Copies the release tarball to the Pi, unpacks it to /opt/envlogger and
# runs the installer over SSH.   Usage: scripts/deploy.sh <pi-address> [envlogger-x.y.z.tar.gz]
# The Pi login account is always "logger" (created in Raspberry Pi Imager).
set -euo pipefail
PI_USER=logger
HOST="${1:?usage: deploy.sh <pi-address> [tarball]}"
TARGET="${PI_USER}@${HOST#*@}"
TARBALL="${2:-$(ls -t envlogger-*.tar.gz 2>/dev/null | head -1)}"
[ -f "$TARBALL" ] || { echo "tarball not found: $TARBALL"; exit 1; }
echo "==> copying $TARBALL to $TARGET"
scp "$TARBALL" "$TARGET:/tmp/envlogger.tar.gz"
echo "==> installing (you will be asked for the sudo password and, first time, a web UI user/password)"
ssh -t "$TARGET" 'set -e
  sudo mkdir -p /opt/envlogger
  sudo tar xzf /tmp/envlogger.tar.gz --strip-components=1 -C /opt/envlogger
  rm -f /tmp/envlogger.tar.gz
  cd /opt/envlogger && sudo ./scripts/install.sh'
echo "==> done. Reboot the Pi, connect directly, then: ssh logger@192.168.7.1 sudo /opt/envlogger/scripts/verify.sh"
```

### `scripts/prepare-usb.sh`
```bash
#!/usr/bin/env bash
# Format a USB stick as exFAT with the label ENVLOG (the only label the logger will mount).
# Works on the Pi or any Linux laptop with exfatprogs.   Usage: sudo scripts/prepare-usb.sh /dev/sdX
set -euo pipefail
DEV="${1:?usage: prepare-usb.sh /dev/sdX  (whole device, not a partition)}"
[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }
[ -b "$DEV" ] || { echo "$DEV is not a block device"; exit 1; }
ROOTDEV="$(findmnt -no SOURCE / | sed -E 's/p?[0-9]+$//')"
BOOTDEV="$(findmnt -no SOURCE /boot/firmware 2>/dev/null | sed -E 's/p?[0-9]+$//')"
case "$DEV" in "$ROOTDEV"|"$BOOTDEV") echo "REFUSING: $DEV holds the running system"; exit 1;; esac
lsblk -nro TRAN "$DEV" | grep -q usb || { echo "REFUSING: $DEV is not a USB device"; exit 1; }
lsblk -o NAME,SIZE,MODEL,TRAN,MOUNTPOINT "$DEV"
read -rp "ERASE EVERYTHING on $DEV and format as exFAT 'ENVLOG'? type yes: " ok; [ "$ok" = yes ] || exit 1
umount "${DEV}"* 2>/dev/null || true
wipefs -a "$DEV"
# Partition type must be "Microsoft basic data" or Windows hides the partition entirely.
parted -s "$DEV" mklabel gpt mkpart ENVLOG 1MiB 100%
sfdisk --part-type "$DEV" 1 EBD0A0A2-B9E5-4433-87C0-68B6B72699C7
sleep 1; partprobe "$DEV" || true; sleep 1
PART="$(lsblk -nrpo NAME "$DEV" | sed -n 2p)"
mkfs.exfat -L ENVLOG "$PART"
echo "Formatted $PART as exFAT, label ENVLOG. Serial: $(lsblk -nrdo SERIAL "$DEV" 2>/dev/null || echo n/a)"
echo "Record the serial in docs/DEPLOYMENT_LOG.md."
```

### `scripts/update.sh`
```bash
#!/usr/bin/env bash
# Run on the PI to apply a new release tarball copied to /home/logger with WinSCP (or scp).
# Usage: sudo scripts/update.sh [path-to-tarball]   (default: newest envlogger-*.tar.gz in /home/logger)
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }
TAR="${1:-$(ls -t /home/logger/envlogger-*.tar.gz 2>/dev/null | head -1)}"; [ -n "$TAR" ] && [ -f "$TAR" ] || { echo "no tarball found (copy envlogger-x.y.z.tar.gz to /home/logger with WinSCP)"; exit 1; }
if mount | grep -q ' / .*overlay'; then
  echo "Root filesystem is read-only (overlay). Disable it first: raspi-config -> Performance -> Overlay FS -> No, reboot."; exit 1; fi
STATE="$(PYTHONPATH=/opt/envlogger python3 -c 'import sys,json;from envlogger import control;print(control.call("/run/envlogger/control.sock","status",actor="update")["state"])' 2>/dev/null || echo UNKNOWN)"
[ "$STATE" != "LOGGING" ] || { echo "Logger is LOGGING - stop it first (button or web UI)."; exit 1; }
OLD="$(cat /opt/envlogger/VERSION 2>/dev/null || echo none)"
systemctl stop envlogger-web envlogger
rm -rf /opt/envlogger.new && mkdir -p /opt/envlogger.new
tar xzf "$TAR" --strip-components=1 -C /opt/envlogger.new
NEW="$(cat /opt/envlogger.new/VERSION)"
mv /opt/envlogger "/opt/envlogger.prev-$OLD" && mv /opt/envlogger.new /opt/envlogger
cd /opt/envlogger && ./scripts/install.sh
systemctl restart envlogger envlogger-web nginx
PYTHONPATH=/opt/envlogger python3 -m envlogger.audit /var/log/envlogger/audit.jsonl "update:$SUDO_USER" software_update "{\"from\":\"$OLD\",\"to\":\"$NEW\"}" >/dev/null
echo "Updated $OLD -> $NEW. Previous copy kept at /opt/envlogger.prev-$OLD. Add a line to docs/DEPLOYMENT_LOG.md."
```

### `scripts/netcheck.sh`
```bash
#!/usr/bin/env bash
# Network diagnosis for the fixed-IP setup. Run as root; paste the output when asking for help.
echo "== interfaces"; ip -o link show | awk -F': ' '{print $2}' | tr '\n' ' '; echo
echo "== addresses"; ip -4 -o addr show
echo "== routes"; ip -4 route
echo "== NetworkManager: $(systemctl is-active NetworkManager 2>/dev/null)   dhcpcd: $(systemctl is-active dhcpcd 2>/dev/null)   dnsmasq: $(systemctl is-active dnsmasq 2>/dev/null)   ssh: $(systemctl is-active ssh 2>/dev/null)"
if command -v nmcli >/dev/null; then
  echo "== NM devices"; nmcli device status
  echo "== NM profiles"; nmcli -f NAME,UUID,TYPE,DEVICE,AUTOCONNECT,AUTOCONNECT-PRIORITY connection show
  echo "== envlogger-eth0 profile"; nmcli -f connection.interface-name,ipv4.method,ipv4.addresses,connection.autoconnect connection show envlogger-eth0 2>&1
  echo "== NM conf.d"; cat /etc/NetworkManager/conf.d/envlogger.conf 2>&1
  echo "== keyfile perms"; ls -l /etc/NetworkManager/system-connections/ 2>&1
  echo "== NM log (last boot, errors/warnings)"; journalctl -b -u NetworkManager -p warning --no-pager 2>/dev/null | tail -20
fi
[ -f /etc/dhcpcd.conf ] && { echo "== dhcpcd.conf tail"; tail -8 /etc/dhcpcd.conf; }
echo "== nftables"; nft list ruleset 2>&1 | head -20
echo "== install log tail"; tail -15 /var/log/envlogger/install.log 2>/dev/null
```

### `tools/retime.py`
```python
#!/usr/bin/env python3
"""retime.py - apply the operator's noted wall-clock time(s) to a session recorded on a unit
with no GPS/RTC (time_profile = sysclock). Runs on the laptop; needs only Python 3.8+.

    python retime.py SESSION_DIR --start "2026-09-09 14:32:00" [--stop "2026-09-09 16:05:30"] [--tz +01:00]

--start  wall-clock time the operator noted when pressing the RUN button (session start).
--stop   optional: time noted at the STOP press. With both, the tool also corrects clock drift
         linearly between the two points (Pi crystal drifts ~2-3 s/day).
--tz     UTC offset of the noted times (default +00:00 = UTC). BST is +01:00.

Original files are never modified. Output goes to SESSION_DIR/retimed/ with corrected
`utc` and `unix_ns` columns, plus TIMING_CORRECTION.json describing the correction, and a
manifest.sha256 for the corrected files.
"""
import argparse, csv, datetime as dt, hashlib, json, os, sys

def parse_time(s, tz):
    sign = -1 if tz.startswith("-") else 1
    h, m = tz.lstrip("+-").split(":")
    off = dt.timedelta(hours=int(h), minutes=int(m)) * sign
    t = dt.datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone(off))
    return int(t.timestamp() * 1_000_000_000)

def iso(ns):
    return dt.datetime.fromtimestamp(ns // 1_000_000_000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{ns % 1_000_000_000:09d}Z"

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("session"); ap.add_argument("--start", required=True); ap.add_argument("--stop")
    ap.add_argument("--tz", default="+00:00"); ap.add_argument("--note", default="")
    a = ap.parse_args()
    meta = json.load(open(os.path.join(a.session, "meta.json")))
    if meta.get("time_profile", "sysclock") != "sysclock":
        print("This session has GPS time (time_profile=gps); retiming is not needed."); return 1
    rec_start, rec_stop = meta["start_unix_ns"], meta.get("stop_unix_ns")
    true_start = parse_time(a.start, a.tz)
    offset_start = true_start - rec_start
    scale = 1.0
    if a.stop:
        if not rec_stop: print("meta.json has no stop time; ignoring --stop"); a.stop = None
        else:
            true_stop = parse_time(a.stop, a.tz)
            scale = (true_stop - true_start) / (rec_stop - rec_start)
    def fix(ns):
        return int(true_start + (ns - rec_start) * scale)
    out = os.path.join(a.session, "retimed"); os.makedirs(out, exist_ok=True)
    done = {}
    for name in sorted(os.listdir(a.session)):
        if not name.endswith(".csv"): continue
        with open(os.path.join(a.session, name), newline="") as f, open(os.path.join(out, name), "w", newline="") as g:
            r, w = csv.reader(f), csv.writer(g)
            hdr = next(r); w.writerow(hdr)
            cols = {h: i for i, h in enumerate(hdr)}
            ns_cols = [i for h, i in cols.items() if h.startswith("unix_ns")]
            utc_cols = [(cols[u], cols[u.replace("utc", "unix_ns")]) for u in cols if u.startswith("utc") and u.replace("utc", "unix_ns") in cols]
            n = 0
            for row in r:
                for i in ns_cols:
                    if row[i]: row[i] = str(fix(int(row[i])))
                for ui, ni in utc_cols:
                    if row[ni]: row[ui] = iso(int(row[ni]))
                w.writerow(row); n += 1
        done[name] = n
    corr = {"session": os.path.basename(os.path.abspath(a.session)), "recorded_start_unix_ns": rec_start,
            "recorded_stop_unix_ns": rec_stop, "operator_start": a.start, "operator_stop": a.stop, "tz": a.tz,
            "offset_at_start_s": offset_start / 1e9, "drift_scale": scale,
            "drift_ppm": (scale - 1) * 1e6 if a.stop else None,
            "time_source_recorded": meta.get("time_at_start", {}).get("source"), "note": a.note,
            "applied_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "rows": done}
    json.dump(corr, open(os.path.join(out, "TIMING_CORRECTION.json"), "w"), indent=2)
    with open(os.path.join(out, "manifest.sha256"), "w") as m:
        for name in sorted(os.listdir(out)):
            if name == "manifest.sha256": continue
            h = hashlib.sha256(open(os.path.join(out, name), "rb").read()).hexdigest(); m.write(f"{h}  {name}\n")
    print(f"offset applied at start: {offset_start/1e9:+.1f} s" + (f", drift {corr['drift_ppm']:+.1f} ppm" if a.stop else ""))
    print(f"corrected files in {out}: {', '.join(done)}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
```

### `config/envlogger.toml`
```toml
# Environmental Data Logger - static configuration
# Installed to /etc/envlogger/envlogger.toml. Values here are defaults;
# runtime-adjustable settings (see config.py RUNTIME_KEYS) are overlaid from
# /var/lib/envlogger/settings.json, which the web UI writes via the daemon.

[logging]
auto_start_on_boot = false     # start a session as soon as USB + sensors are ready
position_logging = true        # log lat/lon/alt/speed/track (time is ALWAYS logged)
rotation_minutes = 60          # start new imu_NNN.csv every N minutes
session_prefix = "SESSION"
fsync_interval_s = 1.0

[imu]
enabled = true
address = 0x68
rate_hz = 500                  # 100 | 200 | 250 | 500 | 1000
accel_range_g = 16             # 2 | 4 | 8 | 16
gyro_range_dps = 2000          # 250 | 500 | 1000 | 2000
shock_threshold_g = 4.0        # |a| magnitude that opens a shock event
shock_window_ms = 20           # |a| is averaged over this window before comparing: 2 = single sample
                               # (sensor-board impacts), 20 = "felt" shocks, 100 = whole-body events
scale_correction = 1.0         # multiplies all accel readings; set by "Calibrate IMU at rest" so still = 1.00 g
shock_debounce_ms = 100
summary_interval_s = 1.0       # per-axis RMS/peak summary row cadence
poll_interval_ms = 20          # FIFO drain cadence

[env]
interval_s = 1.0               # env.csv row cadence (DHT22 itself updates at most every 2 s)
ds18b20_resolution_bits = 12   # 9..12 (12 = 0.0625 C, 750 ms conversion)

[dht22]
enabled = true                 # DHT22/AM2302 on a GPIO via the kernel dht11 driver
gpio = 27                      # must match dtoverlay=dht11,gpiopin=<n> in system/config-envlogger.txt

[env3]
enabled = false                # M5Stack ENV III (SHT30 + QMP6988) - NOT fitted in this build
sht30_address = 0x44
qmp6988_address = 0x70
sht30_heater = false

[gps]
# BUILD PROFILE. true = "gps" profile (MK2): Uputronics GPS/RTC HAT fitted, GPS+PPS+RTC time.
# false = "sysclock" profile (MK1): no HAT; operator notes the time at the run button (docs/SOP_TIME.md).
enabled = true
nmea_logging = true            # write raw NMEA sentences (RMC/GGA/GSA/GSV/ZDA...) to nmea.log in each session
raw_ubx_logging = false        # copy raw UBX binary stream to session (post-processing)
gpsd_host = "127.0.0.1"
gpsd_port = 2947
# Receiver configuration applied at every boot by envlogger-gpsconf.service and saved to the
# module's flash. M8: at most 3 of GPS/GALILEO/BEIDOU/GLONASS; SBAS and QZSS need GPS.
constellations = ["GPS", "GALILEO", "GLONASS", "SBAS", "QZSS"]
sbas = true                    # use SBAS differential corrections (EGNOS in the UK)
sbas_service = "auto"          # auto | egnos | waas | msas | gagan
nav_rate_hz = 1

[rtc]
# Battery-backed DS3231 module on its own bit-banged I2C bus (it is at 0x68, the same address as the
# IMU, so it cannot share bus 1). Becomes /dev/rtc0: kernel sets the clock from it at boot, chrony
# rtcsync writes GPS time back, browser-set time is written at once. Fit a CR2032 and REMOVE the
# module's charging diode (or use a LIR2032). The HAT's RV-3028 is then left unconfigured.
enabled = true
chip = "ds3231"
sda_gpio = 12                  # pin 32
scl_gpio = 13                  # pin 33

[lockout]
enabled = true                 # key switch: locks the TFT43 touch/encoder so shock and vibration cannot act on it
gpio = 16                      # pin 36, switch to GND (pin 34), internal pull-up
closed_is_locked = true        # key turned to LOCK closes the switch = LOCKED; false inverts
lock_button = false            # true: the physical start/stop button is ignored while locked as well

[display]
enabled = true                 # BigTreeTech TFT43 V3.0 touch panel running envlogger-tft43 firmware (MK2)
type = "tft43"
port = "/dev/envlogger-tft"    # udev symlink: UART4 (GPIO8/9) on a Pi 4, or a USB-to-TTL cable (99-envlogger-usb.rules)
baud = 115200                  # 8N1; protocol in docs/TFT_PROTOCOL.md
# Panel power policy (sent to the panel in `hello`; the firmware enforces it):
idle_dim_s = 300               # any state: backlight to 30 % after this long without a touch/turn
sleep_s = 60                   # while LOGGING: backlight + panel controller off after this long without input
sleep_backlight_pct = 0        # 0 = backlight fully off while asleep (LEDs still show state); e.g. 5 for a faint glow
lock_off_s = 10                # key turned to LOCK (any state): on-screen countdown, then screen fully off; a touch while locked = 10 s peek
wake_on_fault = true           # a new FAULT-class code wakes the panel for sleep_s, then it sleeps again

[gpio]
button = 17
# Four discrete LEDs, each: GPIO -> 330 R -> LED anode, cathode -> GND (active high).
led_red = 22
led_yellow = 23
led_green = 24
led_blue = 25
led_active_high = true         # GPIO high = LED on (set false if wired GPIO -> cathode, anode -> 3V3)
hold_time_s = 3.0

[storage]
mount_point = "/media/logger"
min_free_mb = 200

[health]
interval_s = 10.0

[control]
socket = "/run/envlogger/control.sock"
audit_log = "/var/log/envlogger/audit.jsonl"
```

### `system/99-envlogger-usb.rules`
```
# Auto-mount only a removable vfat/exfat partition labelled ENVLOG; ignore everything else.
ACTION=="add", SUBSYSTEM=="block", ENV{ID_FS_LABEL}=="ENVLOG", ENV{ID_FS_TYPE}=="vfat|exfat", ENV{ID_BUS}=="usb", TAG+="systemd", ENV{SYSTEMD_WANTS}+="envlogger-usb.service"
ACTION=="remove", SUBSYSTEM=="block", ENV{ID_FS_LABEL}=="ENVLOG", RUN+="/usr/bin/systemctl --no-block stop envlogger-usb.service"
# Let the envlogger group set DS18B20 resolution
SUBSYSTEM=="w1", ATTR{resolution}=="?*", RUN+="/bin/chgrp envlogger /sys%p/resolution", RUN+="/bin/chmod g+w /sys%p/resolution"
# TFT43 front panel -> stable name /dev/envlogger-tft.
# Pi 4B (MK2 build): UART4 on GPIO8/9, BCM2711 peripheral fe201800 (dtoverlay=uart4 in config-envlogger.txt).
SUBSYSTEM=="tty", KERNELS=="fe201800.serial", SYMLINK+="envlogger-tft", GROUP="dialout", MODE="0660"
# Pi 3B+ (no spare header UART) or a bench without the header lead: a 3.3 V USB-to-TTL cable instead.
# Match on vendor/product so the GPS HAT's own USB-C port (u-blox 1546:01a8), if ever plugged in,
# is never mistaken for the display. FTDI FT232R/RNL (SH-U09G), Silicon Labs CP210x, WCH CH340/CH341.
SUBSYSTEM=="tty", ATTRS{idVendor}=="0403", ATTRS{idProduct}=="6001", SYMLINK+="envlogger-tft", GROUP="dialout", MODE="0660"
SUBSYSTEM=="tty", ATTRS{idVendor}=="10c4", ATTRS{idProduct}=="ea60", SYMLINK+="envlogger-tft", GROUP="dialout", MODE="0660"
SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="7523", SYMLINK+="envlogger-tft", GROUP="dialout", MODE="0660"
```

### `system/NetworkManager-envlogger.conf`
```
# /etc/NetworkManager/conf.d/envlogger.conf
# Never auto-generate a "Wired connection 1" DHCP profile for any interface: the only Ethernet
# profile allowed is envlogger-eth0 (static 192.168.7.1). Without this, a failed activation of
# our profile silently falls back to DHCP.
[main]
no-auto-default=*
dns=none

[connectivity]
enabled=false
```

### `system/chrony-envlogger.conf`
```
# /etc/chrony/conf.d/envlogger.conf - GPS + PPS disciplined time, RTC as fallback.
# gpsd shares NMEA time via SHM 0; the kernel PPS device comes from the pps-gpio overlay.
refclock SHM 0 refid GPS precision 1e-1 offset 0.0 delay 0.2 noselect
refclock PPS /dev/pps0 lock GPS refid PPS precision 1e-7 prefer
# Allow a large step in the first 3 updates (clock may be seconds off from RTC drift)
makestep 1 3
# Keep the RV-3028 RTC updated from the disciplined system clock
rtcsync
# Never act as a server; nothing else on the isolated network needs time from us
port 0
cmdport 323
```

### `system/config-envlogger-gps.txt`
```
# --- envlogger: Uputronics GPS/RTC HAT (gps profile only) ---------------------
# Included from config.txt by install.sh when [gps] enabled = true.
[all]
# Uputronics GPS/RTC HAT: UART on GPIO14/15, PPS on GPIO18, RV-3028 RTC
enable_uart=1
dtoverlay=pps-gpio,gpiopin=18
dtoverlay=i2c-rtc,rv3028,backup-switchover-mode=1
```

### `system/config-envlogger-rtc.txt`
```
# --- envlogger: battery-backed RTC on a bit-banged I2C bus (written by install.sh from [rtc]) ----
# @CHIP@ at 0x68 on SDA GPIO@SDA@ / SCL GPIO@SCL@. Own bus because 0x68 is also the IMU on bus 1.
[all]
dtoverlay=i2c-rtc-gpio,@CHIP@,i2c_gpio_sda=@SDA@,i2c_gpio_scl=@SCL@,i2c_gpio_delay_us=2
```

### `system/config-envlogger.txt`
```
# --- envlogger boot configuration --------------------------------------------
# Installed to /boot/firmware/config.txt via the line:  include config-envlogger.txt
# (install.sh copies this file next to config.txt and adds the include line once.)
# Uses config.txt model filters so one file is correct on Pi 4B (the MK2 build) and still on 3B/3B+ and 2B.
# GPS-HAT lines live in config-envlogger-gps.txt, included only for the gps profile.

[all]
# I2C bus 1 at 400 kHz: MPU6886 (0x68); gps profile adds GPS (0x42), RTC (0x52); ENV III would add 0x44/0x70
dtparam=i2c_arm=on
dtparam=i2c_arm_baudrate=400000

# 1-Wire on GPIO4 for DS18B20 (4.7k pull-up to 3V3 required)
dtoverlay=w1-gpio,gpiopin=4


# DHT22 on GPIO27 via the kernel dht11 IIO driver (10k pull-up to 3V3 unless the module has one)
dtoverlay=dht11,gpiopin=27

# No HDMI audio needed in the field
dtparam=audio=off

# Pi 3 and Pi 4 have Bluetooth on the PL011 UART and onboard Wi-Fi: disable both so the
# GPS gets the good UART and there are no radios. (Pi 2B has neither; filters skip this.)
[pi3]
dtoverlay=disable-bt
dtoverlay=disable-wifi
[pi4]
dtoverlay=disable-bt
dtoverlay=disable-wifi
# Second PL011 (UART4, TXD GPIO8 pin 24 / RXD GPIO9 pin 21) for the TFT43 front panel.
# UART0 on GPIO14/15 stays with the GPS HAT. udev names this one /dev/envlogger-tft (fe201800.serial).
dtoverlay=uart4
[all]
```

### `system/dhcpcd-envlogger.conf`
```
# Appended to /etc/dhcpcd.conf on images that still use dhcpcd instead of NetworkManager.
interface @IFACE@
static ip_address=192.168.7.1/24
nogateway
nohook resolv.conf
```

### `system/dnsmasq-envlogger.conf`
```
# /etc/dnsmasq.d/envlogger.conf - DHCP only, eth0 only, for a directly connected laptop.
port=0                       # no DNS service
bind-dynamic                 # tolerate eth0 coming up after dnsmasq
interface=@IFACE@
except-interface=lo
dhcp-range=192.168.7.50,192.168.7.99,12h
dhcp-option=3                # no default gateway (there is no upstream)
dhcp-option=6                # no DNS servers
dhcp-authoritative
log-dhcp
```

### `system/envlogger-gpsconf.service`
```ini
[Unit]
Description=envlogger: apply and save u-blox receiver configuration (constellations, SBAS, rate)
After=gpsd.service
Wants=gpsd.service
Before=envlogger.service

[Service]
Type=oneshot
User=envlogger
Group=envlogger
Environment=PYTHONPATH=/opt/envlogger
WorkingDirectory=/var/lib/envlogger
ExecStart=/usr/bin/python3 -m envlogger.gpsconf
TimeoutStartSec=150

[Install]
WantedBy=multi-user.target
```

### `system/envlogger-usb.service`
```ini
[Unit]
Description=Mount the envlogger USB data drive (label ENVLOG) read-write for the envlogger group
# Started by udev (SYSTEMD_WANTS) when a vfat/exfat partition labelled ENVLOG appears.
DefaultDependencies=no
After=local-fs.target
StopWhenUnneeded=no

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStartPre=/usr/bin/mkdir -p /media/logger
# Ownership (numeric ids filled in by install.sh) so the unprivileged daemon can write; noexec/nosuid/nodev so nothing on
# the stick can ever be executed. No 'sync' flag - the daemon fsyncs every second itself.
ExecStart=/usr/bin/mount -t auto -o uid=@UID@,gid=@GID@,umask=007,noexec,nosuid,nodev,noatime /dev/disk/by-label/ENVLOG /media/logger
ExecStop=/usr/bin/umount /media/logger
```

### `system/envlogger-web.service`
```ini
[Unit]
Description=envlogger web interface (gunicorn)
After=envlogger.service network.target
Requires=envlogger.service

[Service]
Type=simple
User=envlogger-web
Group=envlogger
WorkingDirectory=/opt/envlogger
Environment=PYTHONPATH=/opt/envlogger ENVLOGGER_HOME=/opt/envlogger
ExecStart=/usr/bin/gunicorn --workers 2 --umask 007 --bind unix:/run/envlogger/web.sock envlogger.web.app:app
Restart=on-failure
RestartSec=3
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
NoNewPrivileges=yes
ReadOnlyPaths=/media/logger
ReadWritePaths=/run/envlogger
CapabilityBoundingSet=

[Install]
WantedBy=multi-user.target
```

### `system/envlogger.service`
```ini
[Unit]
Description=Environmental data logger daemon
Documentation=file:///opt/envlogger/docs/BUILD_GUIDE.md
# Time sources (gps profile only; absent units are ignored) must be up before we log.
# USB automount is handled by udev independently.
After=local-fs.target gpsd.service chrony.service envlogger-gpsconf.service systemd-udev-settle.service

[Service]
Type=simple
User=envlogger
Group=envlogger
SupplementaryGroups=i2c gpio dialout systemd-journal
# lgpio creates its notification pipe (.lgd-nfy*) in the CWD, so this must be writable.
WorkingDirectory=/var/lib/envlogger
Environment=PYTHONUNBUFFERED=1 PYTHONPATH=/opt/envlogger
# Everything is Debian-packaged Python (no venv, no pip).
ExecStart=/usr/bin/python3 -m envlogger.main
Restart=on-failure
RestartSec=3
RuntimeDirectory=envlogger
# envlogger-web (group) must be able to create its socket in /run/envlogger.
# NB: systemd unit files do not allow trailing comments on a value line.
RuntimeDirectoryMode=0770
RuntimeDirectoryPreserve=yes
StateDirectory=envlogger
LogsDirectory=envlogger
# Hardening. NoNewPrivileges is deliberately left off: the daemon uses sudo for the
# fixed command list in /etc/sudoers.d/envlogger (unmount, hwclock, poweroff).
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=no
ReadWritePaths=/media/logger /var/lib/envlogger /var/log/envlogger /sys/bus/w1/devices
DeviceAllow=/dev/i2c-1 rw
DeviceAllow=/dev/gpiochip0 rw
DeviceAllow=/dev/gpiochip4 rw
DeviceAllow=/dev/gpiomem rw
# TFT43 front panel: UART4 on a Pi 4 (ttyAMA), or a USB-to-TTL cable (FTDI/CP210x/CH34x -> ttyUSB, CDC -> ttyACM)
DeviceAllow=char-ttyAMA rw
DeviceAllow=char-ttyUSB rw
DeviceAllow=char-ttyACM rw
DeviceAllow=/dev/vcio rw
DeviceAllow=/dev/vcio_gencmd rw
DevicePolicy=closed
# No CapabilityBoundingSet= here: an empty set also strips the sudo helpers (date -s, mount,
# poweroff, hwclock) of the capabilities they need. Privilege is limited by the sudoers whitelist.

[Install]
WantedBy=multi-user.target
```

### `system/eth0-static.nmconnection`
```ini
# /etc/NetworkManager/system-connections/envlogger-eth0.nmconnection  (mode 0600, owner root)
# Plain static address, no DHCP client, no default route. A laptop plugged in directly gets
# an address from the separate dnsmasq DHCP server (system/dnsmasq-envlogger.conf).
[connection]
id=envlogger-eth0
uuid=5b1c9e2a-7f3d-4c8e-9a61-0e2f4d6b8c10
type=ethernet
interface-name=@IFACE@   # replaced by install.sh with the detected wired interface
autoconnect=true
autoconnect-priority=999

[ethernet]

[ipv4]
method=manual
address1=192.168.7.1/24
never-default=true
ignore-auto-dns=true
ignore-auto-routes=true

[ipv6]
method=disabled
```

### `system/gpsd.default`
```bash
# /etc/default/gpsd
START_DAEMON="true"
DEVICES="/dev/ttyAMA0 /dev/pps0"
# -n: poll receiver even with no clients (so chrony always has time)
# -r: use PPS/time even without a fix (RTC-quality still better than nothing)
GPSD_OPTIONS="-n -r"
USBAUTO="false"
```

### `system/modules-envlogger.conf`
```
# /etc/modules-load.d/envlogger.conf - /dev/i2c-1 needs i2c-dev; 1-Wire modules come with the overlay
i2c-dev
```

### `system/nftables.conf`
```
#!/usr/sbin/nft -f
# /etc/nftables.conf - default deny. Only HTTPS (+80 redirect), SSH and DHCP on eth0.
flush ruleset
table inet filter {
    chain input {
        type filter hook input priority 0; policy drop;
        iif lo accept
        ct state established,related accept
        ct state invalid drop
        ip protocol icmp accept
        iifname "@IFACE@" tcp dport { 22, 80, 443 } ct state new accept
        iifname "@IFACE@" udp dport 67 accept
    }
    chain forward { type filter hook forward priority 0; policy drop; }
    chain output  { type filter hook output priority 0; policy accept; }
}
```

### `system/nginx-envlogger.conf`
```
# /etc/nginx/sites-available/envlogger  - TLS + basic auth in front of gunicorn
server {
    # Listen on all addresses: binding 192.168.7.1 explicitly makes nginx fail at boot if it
    # starts before the address exists. nftables restricts who can reach it.
    listen 443 ssl;
    server_name envlogger;
    ssl_certificate     /etc/envlogger/tls/cert.pem;
    ssl_certificate_key /etc/envlogger/tls/key.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_prefer_server_ciphers on;
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Frame-Options DENY always;
    client_max_body_size 64k;

    auth_basic "envlogger";
    auth_basic_user_file /etc/envlogger/htpasswd;

    location / {
        proxy_pass http://unix:/run/envlogger/web.sock;
        proxy_set_header X-Remote-User $remote_user;
        proxy_set_header Host $host;
        proxy_read_timeout 60s;
    }
}
server {
    listen 80;
    return 301 https://$host$request_uri;
}
```

### `system/sshd-envlogger.conf`
```
# /etc/ssh/sshd_config.d/envlogger.conf
# Password login is allowed for the 'logger' account (operational simplicity; the unit lives on an
# isolated point-to-point link). Root login and forwarding stay off. Use a strong password.
# No ListenAddress here on purpose: sshd must start whatever address the Pi ends up with, so the
# unit is always reachable for diagnosis. Reachability is limited by nftables instead.
PasswordAuthentication yes
PermitRootLogin no
X11Forwarding no
AllowTcpForwarding no
MaxAuthTries 4
```

### `system/sudoers-envlogger`
```
# /etc/sudoers.d/envlogger - the ONLY privileged operations the daemon can perform.
# Arguments are fixed; no wildcards. Keep in sync with envlogger/priv.py.
Cmnd_Alias ENVLOG_USB     = /usr/bin/systemctl stop envlogger-usb.service
Cmnd_Alias ENVLOG_POWER   = /usr/bin/systemctl poweroff
Cmnd_Alias ENVLOG_RTC     = /usr/sbin/hwclock -r --utc, /usr/sbin/hwclock -w --utc
Cmnd_Alias ENVLOG_CHRONY  = /usr/bin/chronyc makestep, /usr/bin/chronyc burst 4/4
# sysclock profile: set the clock from the operator's laptop. The argument is a single
# validated integer built by priv.set_clock(); nothing user-typed reaches this command line.
Cmnd_Alias ENVLOG_CLOCK   = /usr/bin/date -u -s @[0-9]*, /usr/sbin/fake-hwclock save
envlogger ALL=(root) NOPASSWD: ENVLOG_USB, ENVLOG_POWER, ENVLOG_RTC, ENVLOG_CHRONY, ENVLOG_CLOCK
```

### `system/sysctl-envlogger.conf`
```
# /etc/sysctl.d/90-envlogger.conf
net.ipv4.ip_forward = 0
net.ipv6.conf.all.disable_ipv6 = 1
net.ipv6.conf.default.disable_ipv6 = 1
net.ipv4.conf.all.accept_redirects = 0
net.ipv4.conf.all.send_redirects = 0
net.ipv4.conf.all.accept_source_route = 0
kernel.kptr_restrict = 2
kernel.dmesg_restrict = 1
```

