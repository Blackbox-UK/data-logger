# envlogger MK2 — Wiring Guide

*Firmware 0.8.0 · generated 2026-12-18 20:25 UTC from `config/envlogger.toml`. Regenerated on every release;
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
| 4 | 5V | power | OLED VCC (module needs 5 V in; its own regulator feeds the panel) |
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
| 19 | 10 | SPI0 MOSI | OLED SDIN / MOSI / D1 |
| 20 | GND | ground | all four LED cathodes |
| 22 | 25 | output | 330 Ω → blue LED anode (LOGGING) |
| 23 | 11 | SPI0 SCLK | OLED SCLK / D0 |
| 24 | 8 | SPI0 CE0 | OLED CS |
| 25 | GND | ground | DHT22 GND |
| 27, 28 | 0, 1 | HAT EEPROM | **nothing** |
| 29 | 5 | output | OLED DC (data/command) |
| 31 | 6 | output | OLED RES (reset) |
| 32 | 12 | bit-bang I2C SDA | DS3231 module SDA |
| 33 | 13 | bit-bang I2C SCL | DS3231 module SCL |
| 30 | GND | ground | rotary encoder GND |
| 34 | GND | ground | DS3231 module GND |
| 36 | 16 | input, pull-up | rotary encoder CLK (A) |
| 38 | 20 | input, pull-up | rotary encoder DT (B) |
| 39 | GND | ground | OLED GND |
| 40 | 21 | input, pull-up | rotary encoder SW (push) |
| 21, 26, 35, 37 | — | spare | — |

Spare GPIOs for future use: 19, 26 (pins 35, 37).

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

### 3.7 OLED 3.12" 256×64, SSD1322, 4-wire SPI (driver in 0.7.0)
**Set the interface first.** Four 0 Ω links (R5–R8, above the FPC connector on the back, board marked
"M312-25664-16 SPI Ver 1.0") select the mode; the table is printed on the board:

| Mode | Links fitted |
|---|---|
| 3SPI | R5 + R7 |
| **4SPI — required** | **R5 + R8** |
| 80XX (often as shipped) | R6 + R8 |
| 68XX | R6 + R7 |

R5/R8 pull the BS bits to 0, R6/R7 to 1. Confirm with a magnifier or meter that exactly R5 and R8 are
fitted before powering; if R6 is fitted, move it to R5. In a parallel mode the pins below mean something else.

16-pin connector (pin 1 is marked on the board):
| OLED pin | Label | To |
|---:|---|---|
| 1 | GND | pin 39 |
| 2 | VCC | pin 4 (**5 V** — the board does not run from 3.3 V; it regulates internally) |
| 4 | CLK / D0 | pin 23 (GPIO11, SPI0 SCLK) |
| 5 | SDA / D1 | pin 19 (GPIO10, SPI0 MOSI) |
| 14 | DC | pin 29 (GPIO5) |
| 15 | RES | pin 31 (GPIO6) |
| 16 | CS | pin 24 (GPIO8, SPI0 CE0) |
| 3, 6–13 | parallel data / R/W / E | **unconnected** |
Logic is 3.3 V from the Pi into a 5 V-powered board: safe, because the interface is one-way (no data-out line)
and the SSD1322's inputs are 3.3 V-compatible. Keep the seven wires under 20 cm.

### 3.7a Rotary encoder (KY-040 type) — display screen selector
| Encoder pin | To |
|---|---|
| + / VCC | pin 17 (3V3) |
| GND | pin 30 |
| CLK (A) | pin 36 (GPIO16) |
| DT (B) | pin 38 (GPIO20) |
| SW | pin 40 (GPIO21) |
KY-040 boards have 10 kΩ pull-ups on CLK/DT; the Pi's internal pull-up covers SW. A bare encoder
(no board) works too — all three lines use internal pull-ups. Turn = next/previous screen, press =
pin the screen. If turning goes the wrong way, swap CLK and DT.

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
| SPI0 CE0 | 19/23/24 (+29, 31) | OLED |
| UART0 | 8/10 | GPS receiver (115200) |
| 1-Wire | 7 | DS18B20(s) |
| GPIO | 11, 13, 15, 16, 18, 22, 36, 38, 40 | button, DHT22, LEDs, encoder |

## 5. Bench check order (before closing the box)
1. `sudo i2cdetect -y 1` → `68` (IMU), `42` (GPS), `UU`/`52` (HAT RTC, unused).
2. `ls /dev/i2c-*`; `sudo i2cdetect -y <bit-bang bus>` → `UU` at 68, `57`.
3. `ls /sys/bus/w1/devices` → `28-…`. `cat /sys/bus/iio/devices/iio:device*/name` → `dht11`.
4. Hold the button: `pinctrl get 17` → `lo`.
5. `sudo /opt/envlogger/scripts/verify.sh` — all PASS except the ones that need sky (PPS, SBAS).
