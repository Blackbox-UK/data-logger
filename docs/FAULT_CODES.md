# envlogger — Fault codes

*Firmware 0.10.1 · generated from `envlogger/faults.py`; do not edit by hand.*

Shown on the TFT front panel, the web **Faults** page, `events.log` and the audit log. The first digit is the category
(1 storage · 2 sensors · 3 time · 4 GPS · 5 system). The red FAULT LED is lit whenever a FAULT-class code is
active - it says *read the display or the Faults page*, nothing more.
**FAULT** in categories 1, 2 and 5 blocks starting a session; a category-4 FAULT does not (time stays
RTC-quality). **WARN** and **INFO** never stop logging.

| Code | Display text | Class | Meaning |
|---|---|---|---|
| E10 | NO USB STICK | FAULT | nothing mounted at the data mount point |
| E11 | STICK NOT ENVLOG | FAULT | a USB drive is present but not labelled ENVLOG / exFAT-FAT32 |
| E12 | STICK FULL | FAULT | below the minimum free space; logging stopped cleanly |
| E13 | STICK WRITE ERROR | FAULT | I/O error writing a session file |
| E14 | STICK UNMOUNT FAILED | WARN | session closed but the drive did not unmount - do not remove yet |
| E20 | I2C BUS MISSING | FAULT | /dev/i2c-1 absent (i2c-dev module / boot config) |
| E21 | IMU NOT FOUND | FAULT | MPU6886 not answering at 0x68 - check Grove lead (SDA/SCL swap) |
| E22 | IMU SELF-CHECK | WARN | rest check not ~1.00 g at session start - unit moving, or scale/frame error |
| E23 | IMU DATA LOSS | WARN | IMU FIFO overflowed during this session |
| E24 | NO TEMP PROBE | WARN | no DS18B20 found on the 1-Wire bus |
| E25 | DHT22 NOT FOUND | WARN | DHT22 IIO device missing or not reading |
| E30 | CLOCK NOT SET | WARN | no GPS lock, not set from a browser, no RTC - timestamps need the run sheet |
| E31 | RTC MISSING | WARN | /dev/rtc0 absent although an RTC is configured |
| E32 | RTC BATTERY | WARN | kernel reported RTC oscillator stop / low voltage - replace the CR2032 |
| E33 | PPS NOT PULSING | INFO | GPS locked but no time pulse yet (normal for up to 12 min from cold) |
| E40 | GPSD NOT RUNNING | FAULT | gps profile but no connection to gpsd |
| E41 | RECEIVER SILENT | FAULT | gpsd running but nothing from the receiver (UART / HAT seating) |
| E42 | NO GPS FIX | INFO | receiver alive, no position fix yet |
| E43 | SBAS NOT APPLIED | INFO | fix held but differential corrections not in use yet |
| E44 | RECEIVER CONFIG FAILED | WARN | boot-time receiver configuration could not be applied/verified |
| E50 | UNDER-VOLTAGE | WARN | firmware under-voltage flag - power supply or lead |
| E51 | CPU THROTTLED | WARN | thermal or frequency cap active |
| E52 | SD CARD NEARLY FULL | WARN | root filesystem below 200 MB free |
| E53 | INTERNAL ERROR | FAULT | unhandled exception in a daemon thread - see journal |
| E54 | GPIO UNAVAILABLE | FAULT | LED/button GPIO backend failed |
| E55 | DISPLAY LINK DOWN | WARN | TFT43 panel not responding - adapter, cable or firmware (web/LED still show state) |
| E56 | WEB SERVICE DOWN | WARN | web interface socket absent |
| E57 | PANEL LOCKED | INFO | key in LOCK - panel off, touch/encoder wake it for a look only |

## What to do, by category
| Category | First thing to check |
|---|---|
| 1 Storage | stick in? labelled ENVLOG, exFAT? not full? |
| 2 Sensors | IMU Grove lead (white=SDA, yellow=SCL), then `i2cdetect -y 1` |
| 3 Time | set the clock from the browser, or give the GPS sky |
| 4 GPS | HAT seated, antenna connected, `journalctl -u gpsd -b` |
| 5 System | power supply; web Faults page; `journalctl -u envlogger -b` |
