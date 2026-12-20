# envlogger — Standard Operating Procedure

*MK2 · Raspberry Pi 4B with GPS/RTC HAT and TFT43 front panel · Issue 2, 2026-12-20.*
*Applies to operators running the logger and to whoever retrieves and processes the data.*

## 0. Where the time comes from
One rule for every unit: **GPS time when the receiver is locked, otherwise set it from the browser.**
The yellow light means neither has happened since power-on; green means one has. A unit with the
GPS HAT goes green on its own outdoors (about a minute); indoors, or on a unit without the HAT, use
the web page's *Set clock from this browser's time*. Keep writing the start/stop time on the run sheet
until you have seen the GPS page show `GPS+PPS` for that unit in that location — after that the note is
a backup.

## 0a. MK1 or MK2?
**MK2** units have the GPS HAT (antenna lead, SMA on the box). Their clock sets itself from GPS;
the yellow light means *no GPS lock yet* and clears on its own outdoors. §2 step 5 and §4 step 3 are
then optional — but keep writing the time down until the GPS page has shown `GPS+PPS` for the unit
at least once in that location. **MK1** units (no antenna) need the full time procedure below.

## 1. What the unit is
A sealed box containing a small computer that records, continuously while logging:
- **air temperature and humidity** (the white DHT22 sensor on a lead),
- **temperature at a probe** (the stainless-steel DS18B20 probe on a lead),
- **shock and vibration** in three axes, 500 times a second (the small IMU board on a lead),
- the unit's own health (processor temperature, free space).

Data goes onto a removable USB memory stick as plain spreadsheet files. Every reading carries a
time stamp from the unit's internal clock. **The unit has no battery-backed clock**, so the
operator writes down the real time at the start and end of each run — see §4 and §7.

Controls: one **push button** (labelled RUN / STOP) and four **lights** (§1.1). A laptop can be
connected by Ethernet cable for set-up and checks; there is no Wi-Fi.

### 1.1 The lights — full reference
Panel labels, left to right: **FAULT** (red) · **CLOCK NOT SET** (yellow) · **READY** (green) · **LOGGING** (blue).

| State | Lights | Meaning | Operator action |
|---|---|---|---|
| Starting | all four flashing | Software starting and checking sensors (10–15 s) | Wait |
| Ready | READY steady | Stick mounted, sensors OK, clock set since power-on | Press to start |
| Ready, clock unset | CLOCK NOT SET steady | As Ready, but the internal clock was restored from its last saved value and is wrong by however long the unit was unpowered | Fine to log; write the real time on the run sheet. Or connect a laptop and set the clock (→ READY) |
| Logging | LOGGING heartbeat (blink once a second) | Recording all channels | Hands off. Don't pull the stick or the power |
| Logging, clock unset | LOGGING heartbeat followed by a short CLOCK NOT SET blink | As Logging | Written times are essential for this run |
| Stopping | FAULT + LOGGING flashing together | Files being flushed, checksums written, stick unmounted (a few seconds) | Wait — pulling the stick now can lose the last second and the manifest |
| Safe to remove | READY + LOGGING flashing together | Stick unmounted | Remove the stick. Inserting a stick returns to Ready |
| Shutting down | all four steady | Clean shutdown in progress after a 3 s hold | Wait 20 s, then remove power |
| Fault | FAULT steady | A FAULT-class code is active (storage E1x, sensor E2x, system E5x block logging; GPS E4x does not) | Read the code on the front panel or the web **Faults** page; `FAULT_CODES.md` says what to check |
| Internal fault | FAULT slow blink | Software error before the fault registry started | Power-cycle; if it repeats, maintainer |

The front panel and the web Status page show the same state in words, with the fault **code** — e.g. `E21 IMU NOT
FOUND` — and the full code list is `FAULT_CODES.md` (web: *Fault codes*). Warnings (E2x sensor, E3x time, E5x
power) scroll on the panel's HOME ticker while READY or LOGGING and never stop logging.

### 1.2 The front panel (touch screen)
**Battery.** While LOGGING the panel switches itself off after 60 s without a touch (the blue LED
is the running indication). Touch it or turn the knob to look — that first touch only wakes it. It
wakes by itself when a session stops or a FAULT appears.

**Key switch.** Turn the key to **LOCK** once the logger is configured and running: the panel counts
down 10 s and switches **off** (fully dark, not dimmed), and touch and knob do nothing but wake it
for a 10 s look (padlock in the header; `E57 PANEL LOCKED` in the ticker), so knocks and vibration
cannot stop a session and the panel draws nothing from the battery. Turn to **SET** to operate it. The web page
always works, key or no key.

Tabs along the bottom edge select the view (or turn the knob; press = activate, hold = pin): **HOME** (clock, time source, state line, warnings, USB-fill
bar), **TIME** (is my timestamp good?), **GPS**, **SKY** (satellite positions and signal strength — filled
= in use; G GPS, E Galileo, R GLONASS, S SBAS), **ENV** (live sensor readings — works before logging, so
use it to check the probes), **MOTION** (live |a|, axes, last shock — use it to check mounting), **USB**
(stick size, fill, hours left), **FAULTS**, **SYSTEM** (version, IP, CPU, services).
HOME has **START** / **STOP** buttons that do exactly what the physical button does (STOP asks you to
confirm); the panel never does anything else to the logger. Auto-returns to HOME after 30 s; touch
**PIN** (or hold the knob) to hold a view. A new fault jumps to FAULTS and a red band with the code stays on every view
until it clears. **NO LINK TO LOGGER** on the panel means the daemon is not talking to it — the
LEDs and the web page are still correct; check the USB adapter (E55 on the web Faults page).

## 2. Before leaving base (set-up, 10 minutes)
1. **Stick**: use a stick formatted exFAT with the volume label `ENVLOG` (§8). Take a spare.
   Check it's empty or that earlier sessions have been copied off.
2. **Power on** the unit with the stick in. Wait for **yellow** (about 15 s).
3. **Connect the laptop** with an Ethernet lead directly to the unit. Browser →
   https://192.168.7.1 → accept the certificate warning → log in (`logger` + web password).
4. **Status page**: it should say READY, USB mounted, and list no sensor warnings. If it lists
   one, click *Probe sensors*; if it persists, see §9.
5. **Set the clock**: first make sure the laptop's own clock is right (Windows → Settings →
   Time → *Sync now*). Then **Time** page → *Set clock from this browser's time*. The light
   turns **green**.
6. **Calibrate the IMU** (once per unit, or after re-mounting): with the unit still on a level
   surface, Status page → *Calibrate IMU at rest*. This makes a stationary reading exactly 1.00 g
   and is recorded in the audit log. It refuses if the unit is moving.
7. **Settings** page (only if the test needs something different from the defaults):
   - `imu.rate_hz` — samples per second for shock/vibration (500 default; 1000 for high-frequency
     vibration; 250 for long runs to save space).
   - `imu.shock_threshold_g` — how hard a knock must be to be listed in the shock file (4 g default;
     2 g suits vehicles).
   - `imu.shock_window_ms` — over how long the knock is averaged before comparing: 20 ms (default)
     for "felt" shocks; 2 for raw sensor-board impacts; 100 for whole-body events.
   - `logging.auto_start_on_boot` — start logging by itself at power-on (for unattended deployments).
   Changes are refused while logging and are recorded in the audit log with your name.
8. **Unplug the laptop.** Leave the unit powered if you can — the clock only stays set while
   it's powered. If it will be powered off before the run, that's fine: the light will be yellow
   at the site and your written times take over.
9. **Print a run sheet** (§10) or have the notebook ready.

## 3. Installing at the test site
- Mount the **IMU board rigidly** to the thing whose shock/vibration you're measuring — bolt or
  hard double-sided tape, not loose in the box. What it's fixed to is what it measures.
- Put the **DHT22** where the air matters, shaded and away from heat sources (including the
  unit itself).
- Put the **DS18B20 probe** where the temperature matters; it's waterproof.
- Route leads so they can't tug the sensors. Keep the IMU lead under 1 m.
- Power: 5 V supply to the unit's micro-USB (2.5 A rated). Use a short, thick lead.
- Wait for **yellow or green**. Red flashing means the stick isn't in or isn't labelled ENVLOG.

## 4. Starting a run
1. Have a trustworthy clock ready: a phone with automatic time, or a GPS watch.
2. Note on the run sheet: date, unit ID, which clock you're using, what's being tested.
3. If practical, wait for the next whole minute. **Press the button and write down the time**
   (hours:minutes:seconds) at that moment. Note whether the light was green or yellow.
4. Light goes to **blue heartbeat**. Stay hands-off for the first few seconds (the unit takes a
   stillness reading of the IMU to check itself).
5. Check the blue heartbeat is still going before you leave.

## 5. During a run
- Blue heartbeat = logging. Nothing to do.
- Don't remove the stick. Don't cut the power if you can avoid it (the data written up to a
  second before a power cut survives; the session just won't be marked as closed).
- Red 2 flashes = stick full: the unit has stopped and closed its files. Swap the stick and
  press the button to start a new session — write down the time again.
- Space: about **4 GB per 24 hours** at the default 500 Hz; a 32 GB stick lasts a week. The USB STICK
  screen (and the bar on HOME) shows how full it is and the hours left at the current write rate.

## 6. Stopping a run and collecting the stick
1. **Write down the time**, then press the button.
2. **Red + blue flashing** = writing and checking files. Wait — don't pull the stick.
3. **Green + blue flashing** = safe. Remove the stick.
4. Finished with the unit? **Hold the button 3 s** → all four lights steady → wait 20 s → remove
   power. (Just pulling the power is survivable but not ideal.)
5. Fill in the run sheet: stop time, stick identifier, any events (knocks, power cuts, weather).

## 7. Handling the data (back at base)
1. Stick into a Windows laptop. Copy the whole `SESSION_<date>_<time>` folder to the project
   drive **before** opening anything. The folder name is the unit's clock at the start.
2. Inside the folder:
   | File | Contents |
   |---|---|
   | `env.csv` | one row per second: DHT22 temp/humidity, probe temp, IMU internal temp |
   | `imu_000.csv`, `imu_001.csv` … | raw motion, 500 rows/s, new file every hour (large) |
   | `imu_summary.csv` | one row per second: vibration level (RMS), per-axis peaks, and |a| peak three ways: raw single sample (`amag_peak`), 20 ms average (`amag_peak_20ms`, the "felt" figure), 100 ms average — start here |
   | `shocks.csv` | one row per knock above the threshold: time, duration, peak g |
   | `health.csv` | unit health every 10 s |
   | `events.log` | plain-English log: start, IMU self-check, shocks, stop |
   | `meta.json` | settings, firmware version, sensors present, start/stop |
   | `manifest.sha256` | checksums — present only if the session closed cleanly |
3. **Correct the time stamps** using your written times. On a laptop with Python installed:
   ```
   python retime.py "D:\SESSION_20260911_133012Z" --start "2026-09-11 14:32:00" --stop "2026-09-11 16:05:30" --tz +01:00 --note "ref: phone, operator JS"
   ```
   (`--tz +00:00` in winter/GMT, `+01:00` in summer/BST.) This writes corrected copies into a
   `retimed` sub-folder and a `TIMING_CORRECTION.json` recording what was applied. The originals
   are never changed. If the light was green at the start the correction will be small (seconds);
   if it was yellow it can be hours or days — both are normal.
4. Sanity checks in `events.log`: `imu rest check … OK` near the top, and `session stopped` at the
   bottom. If the rest check says SUSPECT, the unit was moving during the first second or there is
   a fault — treat IMU data with caution and tell the maintainer.
5. Record the run in the deployment log (unit, session folder, times used, offset applied).

## 8. Preparing a memory stick
Windows: This PC → right-click the drive → **Format** → File system **exFAT** → Volume label
**ENVLOG** (capitals) → Quick Format. Don't use NTFS. If a stick refuses to format cleanly (e.g.
it was a bootable installer), connect the laptop to the unit and ask the maintainer to run
`prepare-usb.sh` on it. Label the stick physically with a number and record it on the run sheet.

## 9. Fault finding (operator level)
| Symptom | Likely cause | Action |
|---|---|---|
| No lights at all | No power | Check supply and lead; the unit draws ~0.5 A |
| All four keep flashing for over a minute | Software failed to start | Power-cycle once; if it repeats, maintainer |
| Red flashing, stick is in | Wrong label / format, or stick faulty | Reformat exFAT `ENVLOG`; try the spare |
| Red 3 flashes | IMU not answering | Check its lead is clicked in at both ends, not damaged. White/yellow wires swapped is the classic fault |
| Yellow at the site | Clock not set since power-on | Normal. Log anyway; written times matter |
| Button does nothing | Wiring or dead switch | Use the laptop: Status page → *Start logging* |
| Stops by itself, red 2 flashes | Stick full | Swap stick, restart |
| Laptop can't reach 192.168.7.1 | Laptop Ethernet not on DHCP / wrong lead | Set laptop to obtain address automatically, or 192.168.7.2 manually; wait 30 s after plugging in |
| Browser shows "502 Bad Gateway" | Web service not up yet | Wait 30 s and refresh; if persistent, maintainer |
| Stick folder has no `manifest.sha256` | Session didn't close (power cut) | Data up to the cut is valid; note it on the run sheet |

Anything else: note the light pattern and time, and hand the unit to the maintainer with the
run sheet. The unit keeps its own audit log of every start, stop and setting change.

## 10. Run sheet
| Date | Unit | Test / location | Clock used | START time | Light at start (G/Y) | STOP time | Stick no. | Events | Operator |
|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | |

## 11. Glossary
- **DHT22** — the air temperature/humidity sensor (±0.5 °C, ±2–5 %RH; updates every 2 s).
- **DS18B20** — the stainless probe temperature sensor (±0.5 °C).
- **IMU** — inertial measurement unit: the small board sensing acceleration (shock, vibration)
  and rotation rate in three axes.
- **g** — acceleration relative to gravity; 1 g = 9.81 m/s². Sitting still reads 1 g (gravity).
  Single-sample peaks are dominated by the sensor board's own impacts and can read 3–10 g for a
  tap; the 20 ms-averaged figure is what a person or structure "feels". **Mount the IMU rigidly** —
  a loose sensor measures itself bouncing, not the object.
- **RMS** — root mean square: the "average energy" of vibration over each second; the figure to
  compare between runs.
- **Hz** — samples per second.
- **Session** — one logging run from button-press to button-press; one folder on the stick.
- **exFAT / ENVLOG** — the stick's format and label; the unit only mounts sticks labelled ENVLOG.
- **Time source `BROWSER-SET` / `SYSCLOCK-UNSET`** — column in every file: whether the unit's clock had
  been set from a laptop since power-on (READY) or not (CLOCK NOT SET).
- **Heartbeat** — the LOGGING light's once-a-second blink; if it stops, so has the logging.
- **retime.py** — the laptop tool that applies your written times to a session.
- **Audit log** — the unit's tamper-evident record of every action, visible in the web page.
- **Maintainer** — whoever holds the build guide and the `logger` password.
