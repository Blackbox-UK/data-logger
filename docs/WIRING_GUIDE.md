# envlogger MK2 — Wiring Guide

*Firmware 0.10.0 · generated 2026-12-19 00:25 UTC from `config/envlogger.toml`. Regenerated on every release;
do not edit by hand. Pin numbers are the Pi's physical 40-pin header; GPIO numbers are BCM.*

## 1. The stack
```
   ┌──────────────────────────────┐
   │  Uputronics GPS/RTC HAT      │  logo up, LEDs + SMA visible; embossed-S header
   ├──────────────────────────────┤  20 mm standoffs (in the HAT box)
   │  Pass-through breakout       │  female 2×20 below, male 2×20 above, screw terminals
   │  (all wiring below lands here)│
   ├──────────────────────────────┤
   │  Raspberry Pi 3B+            │
   └──────────────────────────────┘
```
Only the HAT uses pins 8, 10 and 12 (UART, time pulse). Everything else is wired to the breakout's terminals.

## 2. Header map — every pin that carries something
| Pin | GPIO | Function | Wire to |
|---:|---:|---|---|
| 1 | 3V3 | power | DS18B20 red · 1-Wire 4.7 kΩ pull-up · DHT22 VCC (+ its 10 kΩ pull-up) |
| 2 | 5V | power | IMU Grove red |
| 4 | 5V | power | TFT43 +5V (RS232 header) — ~250 mA with backlight |
| 3 | 2 | I2C1 SDA | IMU Grove white · (HAT GPS 0x42 / RV-3028 0x52 via header) |
| 5 | 3 | I2C1 SCL | IMU Grove yellow |
| 6 | GND | ground | DS18B20 black |
| 7 | 4 | 1-Wire | DS18B20 yellow (data) |
| 8 | 14 | UART TX | **HAT only** — leave free on the breakout |
| 9 | GND | ground | push button (other side) |
| 10 | 15 | UART RX | **HAT only** — leave free |
| 11 | 17 | input, pull-up | push button RUN/STOP |
| 12 | 18 | PPS | **HAT only** — leave free |
| 13 | 27 | DHT22 data | DHT22 DATA |
| 14 | GND | ground | IMU Grove black |
| 15 | 22 | output | 330 Ω → red LED anode (FAULT) |
| 16 | 23 | output | 330 Ω → yellow LED anode (CLOCK NOT SET) |
| 17 | 3V3 | power | DS3231 module VCC |
| 18 | 24 | output | 330 Ω → green LED anode (READY) |
| 20 | GND | ground | all four LED cathodes |
| 22 | 25 | output | 330 Ω → blue LED anode (LOGGING) |
| 25 | GND | ground | DHT22 GND |
| 27, 28 | 0, 1 | HAT EEPROM | **nothing** |
| 32 | 12 | bit-bang I2C SDA | DS3231 module SDA |
| 33 | 13 | bit-bang I2C SCL | DS3231 module SCL |
| 34 | GND | ground | DS3231 module GND · lock-out key switch (other side) |
| 36 | 16 | input, pull-up | lock-out key switch (closed = LOCKED) |
| 39 | GND | ground | TFT43 GND (RS232 header) |
| 19, 21, 23, 24, 26, 29, 30, 31, 35, 37, 38, 40 | — | spare | — |

Spare GPIOs for future use: 5, 6, 7, 8, 9, 10, 11, 19, 20, 21, 26. (SPI0 and GPIO16/20/21 were freed when the OLED and encoder were dropped in 0.9.0.)

## 3. Module by module

### 3.1 DS18B20 waterproof probe (1-Wire)
| Probe wire | To |
|---|---|
| red (VDD) | pin 1 (3V3) |
| black (GND) | pin 6 |
| yellow (DATA) | pin 7 (GPIO4) **and** 4.7 kΩ to 3V3 |
Lead ≤ 3 m plain, longer if shielded. Any number of probes can share the pin; each has its own ROM id in `env.csv`.

### 3.2 DHT22 / AM2302 (kernel `dht11` driver)
| Sensor pin | To |
|---|---|
| VCC (+) | pin 1 (3V3) |
| DATA | pin 13 (GPIO27) — bare 4-pin sensor: add 10 kΩ DATA→3V3; 3-pin module: already fitted |
| NC (4-pin sensor only) | nothing |
| GND (−) | pin 25 |
Lead ≤ 1 m. Mount **outside** the enclosure, shaded: inside it reads the Pi's heat.

### 3.3 MPU6886 IMU (M5Stack Grove, I2C 0x68 on bus 1)
| Grove wire | To |
|---|---|
| red | pin 2 (5V) |
| black | pin 14 (GND) |
| white (SDA) | pin 3 (GPIO2) |
| yellow (SCL) | pin 5 (GPIO3) |
Lead ≤ 1 m. **The common fault is white/yellow swapped** — `sudo i2cdetect -y 1` must show `68`. Bolt or hard-tape the unit to the test article, not to the box.

### 3.4 DS3231 RTC module (ZS-042 type, I2C 0x68 — own bit-banged bus)
| Module pin | To |
|---|---|
| VCC | pin 17 (**3V3**, not 5 V — its pull-ups must sit at 3.3 V) |
| GND | pin 34 |
| SDA | pin 32 (GPIO12) |
| SCL | pin 33 (GPIO13) |
| SQW, 32K | nothing |
It cannot share bus 1: the IMU is also 0x68. **Remove the charging diode before fitting a CR2032**
(small SMD diode beside the 200 Ω resistor at the battery holder), or use a LIR2032 and leave it.
Leave the A0–A2 EEPROM pads alone. Check: `ls /dev/i2c-*` then `sudo i2cdetect -y <that bus>` →
`UU` at 0x68 (kernel owns the RTC) and `57` (EEPROM).

### 3.5 Push button (RUN / STOP)
Momentary, normally open, **C + NO** terminals. One side pin 11 (GPIO17), other side pin 9 (GND).
No resistor. Test: hold it and `pinctrl get 17` reads `lo`.

### 3.6 Status LEDs (panel order FAULT · CLOCK NOT SET · READY · LOGGING)
| LED | GPIO (pin) | Wiring |
|---|---|---|
| red — FAULT | 22 (15) | GPIO → 330 Ω → anode; cathode → pin 20 |
| yellow — CLOCK NOT SET | 23 (16) | same |
| green — READY | 24 (18) | same |
| blue — LOGGING | 25 (22) | same; 150 Ω if dim |
Long leg = anode. Active high.

### 3.7 Front panel — BigTreeTech TFT43 V3.0 touch screen (envlogger-tft43 firmware)
The panel runs envlogger's own firmware from this repository (`tft43-firmware/`, built by GitHub
Actions; flash it from the panel's SD card as `BIGTREE_TFT43_V3.0.envlogger-<ver>.bin` — see
`tft43-firmware/flashing/FLASH_TFT43.md`). The panel and logger versions must match. It talks
to the daemon over the 5-pin **"RS232"** header, which is **3.3 V TTL despite the label — never
connect a real RS-232 (±12 V) adapter.**

Header, left to right as printed on the board (check the silkscreen on your panel):
`RST · RX2 · TX2 · GND · +5V` (RX2 = PA3, TX2 = PA2).

The Pi 3B+ has no free hardware UART — the HAT holds pins 8/10 — so the panel goes through a
**USB-to-TTL adapter with 3.3 V logic** — the fitted part is a DSD TECH SH-U09G cable (FTDI FT232RNL,
3.3 V TTL fixed, wires: TXD, RXD, GND, VCC 5 V, CTS, RTS) — plugged into any Pi USB-A port. Power for
the panel comes from the Pi header, **not** the adapter:

| TFT43 RS232 pin | To |
|---|---|
| +5V | pin 4 (5 V) via the breakout |
| GND | pin 39 (and the adapter's GND — common ground is required) |
| RX2 | adapter **TXD** |
| TX2 | adapter **RXD** |
| RST | unconnected |

Adapter VCC (red, **5 V bus power**), CTS and RTS: leave unconnected (the panel is powered from pin 4). udev names the adapter
`/dev/envlogger-tft` (FTDI 0403:6001, CP210x 10c4:ea60, CH340 1a86:7523); any other chip needs one
line added to `system/99-envlogger-usb.rules`. If the panel shows **NO LINK TO LOGGER** with the
daemon running, swap RX2/TX2 — crossing them is harmless. The panel's own USB-A socket is a host
port for its firmware SD-card alternative and is **not** the link. Panel current is about 250 mA; the
Pi 3B+'s 5 V rail copes, but count it in the supply budget.

**Rotary encoder.** The TFT43 assembly's encoder sits on the board's `ENC` pads (ENA PA8, ENB PC9,
BTN PC8) and is read by the panel firmware — nothing to wire to the Pi. Turn = change tab, press =
activate, long press = pin. Touch and encoder are equivalent.

### 3.7a Lock-out key switch
A two-position key switch (key removable in both positions, e.g. a 19 mm panel-mount "on/off" key
switch) stops shock and vibration operating the panel once the logger is set up and running:

| Key switch terminal | To |
|---|---|
| one side | pin 36 (GPIO16, internal pull-up) |
| other side | pin 34 (GND) |

Key turned to **LOCK closes the contacts = LOCKED**: the panel counts down 10 s and goes fully dark;
touch and encoder only wake it for a 10 s look and do nothing else, the daemon refuses START/STOP/SHUTDOWN from the panel, and a padlock shows in the panel
header and on the web Status page; `E57 PANEL LOCKED` (INFO) sits in the HOME ticker as a reminder.
Key to **UNLOCK opens = unlocked** (screen back on at once). The web interface is never locked (it is how you recover if the
key is lost), and the physical button stays live unless `lockout.lock_button = true`. Mount the switch
on the enclosure next to the panel; no debounce parts needed (100 ms in software). If the switch is
wired the other way round or you prefer open = locked, set `lockout.closed_is_locked = false` rather
than rewiring. A broken wire reads open, i.e. **unlocked** — the key is a convenience guard, not a
safety interlock.

### 3.8 Uputronics GPS/RTC HAT
Plugs onto the breakout's top pins; takes 3V3, 5V, I2C1 (0x42 GPS, 0x52 RTC — unused), UART pins 8/10,
PPS pin 12. Active 3 V antenna on the SMA. Its RV-3028 RTC is **not** used — the DS3231 is the system RTC.

### 3.9 Power
Micro-USB 5 V, 2.5 A minimum, short thick lead; or a 5.1 V/3 A buck from vehicle supply to the same
connector. The Pi's own power switch sits on the supply. The button is start/stop only (hold 3 s = clean shutdown).

## 4. Bus and address summary
| Bus | Pins | Devices |
|---|---|---|
| I2C1 (hardware) | 3/5 | IMU 0x68 · HAT GPS 0x42 · HAT RTC 0x52 (unbound) |
| I2C bit-bang | 32/33 | DS3231 0x68 · AT24C32 0x57 |
| UART0 | 8/10 | GPS receiver (115200) |
| USB | any Pi USB-A | USB-to-TTL adapter → TFT43 front panel (115200, `/dev/envlogger-tft`) |
| 1-Wire | 7 | DS18B20(s) |
| GPIO | 11, 13, 15, 16, 18, 22, 36 | button, DHT22, LEDs, lock-out key |

## 5. Bench check order (before closing the box)
1. `sudo i2cdetect -y 1` → `68` (IMU), `42` (GPS), `UU`/`52` (HAT RTC, unused).
2. `ls /dev/i2c-*`; `sudo i2cdetect -y <bit-bang bus>` → `UU` at 68, `57`.
3. `ls /sys/bus/w1/devices` → `28-…`. `cat /sys/bus/iio/devices/iio:device*/name` → `dht11`.
4. Hold the button: `pinctrl get 17` → `lo`.
5. `sudo /opt/envlogger/scripts/verify.sh` — all PASS except the ones that need sky (PPS, SBAS).
