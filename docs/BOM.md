# Bill of materials

## Confirmed hardware (this build)
| # | Item | Notes |
|---|------|-------|
| 1 | Raspberry Pi 3B+ (the software also runs on a 4B or a 2B) | micro-USB 5 V 2.5 A supply |
| 2 | Waterproof DS18B20 probe + 4.7 kΩ resistor ("extras" kit) | 1-Wire on GPIO4 |
| 3 | DHT22 / AM2302 humidity-temperature sensor (3-pin module with pull-up, or bare sensor + 10 kΩ) | GPIO27 via kernel dht11 driver |
| 4 | M5Stack 6-Axis IMU Unit (MPU6886) | I2C 0x68, Grove |
| 5 | **MK2** Uputronics GPS/RTC Expansion Board (V6.x) | u-blox M8, RV-3028 RTC, PPS on GPIO18; stacks on the pass-through breakout with the 20 mm standoffs supplied. Needs #6 and #16 |
| 5a | **MK2** DS3231 + AT24C32 RTC module (ZS-042 type) + CR2032 | Own bit-banged I2C bus on GPIO12/13 (0x68 clashes with the IMU). **Remove the charging diode** for a CR2032, or use a LIR2032. Years of holdover; the HAT's RV-3028 is left unused |
| 5b | **MK2** BigTreeTech TFT43 V3.0 4.3" 480×272 touch panel (STM32F207, SSD1963, XPT2046) | Front panel with its rotary encoder on the board's ENC pads, running the `tft43-firmware` build from this repo, flashed from its SD slot. Needs 5 V (pin 4), GND and the serial link via #5c. 4 wires total |
| 5c | **MK2** USB-to-TTL serial cable, **3.3 V logic**: DSD TECH SH-U09G (FTDI FT232RNL, 1.8 m, 6 Dupont wires). Alternatives: FT232RL board on 3.3 V, CP2102, CH340 | Pi has no spare hardware UART (the HAT owns pins 8/10). Plugs into a Pi USB-A port; TXD/RXD/GND to the panel's "RS232" header (TTL, not RS-232). udev names it `/dev/envlogger-tft` | 1 |
| 5d | **MK2** Key switch, 2-position, key removable in both positions, panel mount (e.g. 19 mm ON/OFF keylock, 2 terminals) + 2 keys | Panel lock-out on GPIO16 (pin 36) to GND. LOCK = closed = locked, screen off. Keep the spare key with the laptop, not the logger | 1 |
| 5a | *(optional, not fitted)* M5Stack ENV III Unit (SHT30 + QMP6988) | `[env3] enabled = true` adds humidity/pressure on I2C 0x44/0x70 |

## Extra parts needed
| # | Item | Why | Qty |
|---|------|-----|-----|
| 6 | **MK2** Active GPS antenna, 3 V, SMA (e.g. 28 dB, 5 m) | HAT has no onboard antenna | 1 |
| 7 | Industrial / high-endurance USB flash drive, 32–128 GB | Log storage; formatted exFAT, label `ENVLOG`. Buy two so one is always ready | 2 |
| 8 | **Pass-through** terminal-block breakout (female 2×20 below, male 2×20 above, screw terminals) | Sits between Pi and GPS HAT; carries sensors, button, LEDs, TFT 5 V | 1 |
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
