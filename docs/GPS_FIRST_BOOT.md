# MK2 — fitting the Uputronics GPS/RTC HAT: first-boot checklist

*envlogger 0.6.0 · Uputronics board V6.x · Pi 4B (or 3B+). Bench, laptop attached, antenna with sky view.*

## 1. Mechanical
1. Power off. Stack: **Pi → pass-through breakout (sensors, button, LEDs, TFT power) → GPS HAT** on the
   20 mm standoffs from the HAT box, logo up, LEDs visible. Mate the HAT with the header carrying
   the embossed **S**. Nothing else on pins 8, 10, 12 (UART and time pulse are now in use).
2. Active 3 V antenna on the SMA.

## 2. Software
A fresh MK2 install already has `[gps] enabled = true`. Upgrading an MK1 unit:
```
sudo nano /etc/envlogger/envlogger.toml      # [gps] enabled = true
cd /opt/envlogger && sudo ./scripts/install.sh   # needs internet once (gpsd, chrony, pps-tools)
sudo reboot
```
The installer prints `Build profile: gps`, removes `fake-hwclock` (the RV-3028 replaces it),
installs the UART/PPS/RTC overlays, drops the serial console, and enables
`envlogger-gpsconf.service`, which at every boot applies and saves the receiver configuration
from the config file (constellations, SBAS, rate) and records the result in the audit log.

## 2a. The clock
MK2 has no `fake-hwclock`: the battery-backed **DS3231** (own I2C bus, GPIO12/13) is `/dev/rtc0`; the
kernel sets the system clock from it at boot, chrony writes GPS time back every 11 minutes
(`rtcsync`), and a browser-set time is written at once. `verify.sh` proves each of these and that it
is the *only* RTC — the HAT's supercap RV-3028 is deliberately not bound. Holdover is the CR2032:
years. If the kernel ever logs an oscillator-stop / low-voltage message the cell is flat.

## 3. What to expect at power-up
| When | What | Light |
|---|---|---|
| 0–15 s | boot; kernel sets system time from the RV-3028 | all four flash |
| ~15 s | READY; chrony not yet locked → `time_source = RTC` | **yellow** |
| ~20–60 s | gpsconf applies constellations/SBAS (once the receiver answers) | — |
| < 1 min, sky view | fix; chrony locks to GPS serial time (`GPS`) | **green** |
| 1–3 min | EGNOS corrections start being used → fix quality `DGPS/SBAS` | green |
| up to 12.5 min from cold | receiver releases the time pulse (needs leap-second data); chrony locks PPS (`GPS+PPS`) | green |

Yellow now means "no GPS lock yet". The RTC keeps time to ±1 ppm meanwhile, so the run-sheet
note becomes a backup rather than a requirement.

## 4. Verify
`sudo /opt/envlogger/scripts/verify.sh` — new lines: I2C 0x42/0x52 (RTC shows `UU`), `/dev/rtc0`,
`/dev/pps0`, PPS pulses, UART free of console, gpsd/chrony active, gpsd TPV, chrony sources,
**receiver config service ran OK**, **SBAS enabled in receiver**, **SBAS corrections being applied**,
GPS page API. PPS and SBAS lines need the times in §3 — re-run after 15 minutes outdoors.

Then the web **GPS** page: receiver `/dev/ttyAMA0 @ 115200`, fix 3D, Corrections `DGPS/SBAS`,
PPS *Pulsing*, satellites on the sky view with SBAS (orange) among them, and under *Receiver*
the module name and `SBAS Enabled`. **Time** page: source `GPS+PPS`, then *Write system time to RTC* once.

## 5. If something is wrong
| Symptom | Check | Likely cause |
|---|---|---|
| no `42`/`52` in `i2cdetect` | HAT seated? breakout passes pins 3/5? | mechanical |
| `/dev/ttyAMA0` missing / gpsd no data | `grep -c envlogger-gps /boot/firmware/config.txt`; `cat /boot/firmware/cmdline.txt` | gps overlay not included, or `console=serial0` still there |
| gpsd garbage | `gpsmon /dev/ttyAMA0` | baud: V6 boards 115200, older 9600 → `-s` in `/etc/default/gpsd` |
| gpsconf `failed` in audit | `journalctl -u envlogger-gpsconf -b` | receiver not answering in 90 s; `sudo systemctl start envlogger-gpsconf` to retry |
| Corrections never `DGPS/SBAS` | GPS page → SBAS satellite visible? | EGNOS sats are geostationary, low in the south from the UK — needs a southern sky view; takes 1–3 min after fix |
| RTC `oscillator stop` / `low` in dmesg | CR2032 flat or missing | fit/replace the cell; set time from GPS or browser |
| chrony never shows PPS | `ppstest /dev/pps0`; 12.5 min elapsed? | leap-second wait, or antenna |

## 6. Record it
Deployment log: HAT fitted, firmware 0.6.0, profile gps, antenna type/lead, gpsconf result.
