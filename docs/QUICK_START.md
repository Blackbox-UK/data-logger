# envlogger — Quick Start (one page)

*Firmware 0.5.19 · Pi 3B+ · no GPS. Keep this card with the unit. Full procedure: SOP.md.*

## The four lights (panel labels: FAULT · CLOCK NOT SET · READY · LOGGING)

**Single lights**
| Light | What it means | What to do |
|---|---|---|
| **READY** (green) steady | Ready to log; clock has been set since power-on | Press the button to start |
| **CLOCK NOT SET** (yellow) steady | MK2: no GPS lock yet. MK1: clock not set since power-on | MK2: wait outdoors (1 min for green, up to 12 for PPS). MK1: fine to log — **write the time on the run sheet** |
| **LOGGING** (blue) heartbeat — a blink every second | Recording | Leave it alone. Do not remove the stick or the power |
| **LOGGING** (blue) heartbeat with a yellow blink after each | Recording, clock not set | As above — your written times matter |
| **FAULT** (red) 1 flash, pause | Storage: no stick, wrong label, full, write error | The display shows the exact code (E1x); insert / reformat / swap the stick |
| **FAULT** (red) 2 flashes | Sensor: IMU not found / I2C bus missing | Check the IMU lead; display shows E2x |
| **FAULT** (red) 3 flashes | Time | Set the clock from the browser or wait for GPS |
| **FAULT** (red) 4 flashes | GPS: gpsd or receiver not responding (logging still allowed) | Check HAT seating / antenna; display shows E4x |
| **FAULT** (red) 5 flashes | System: power, GPIO, internal error | Display shows E5x; see the web Status page |
| **FAULT** (red) slow steady blink | Internal software fault | Power-cycle once; if it repeats, maintainer |

**Combinations** (two or more lights together)
| Lights | What it means | What to do |
|---|---|---|
| **All four flashing** | Starting up (about 10–15 s after power-on) | Wait |
| **FAULT + LOGGING flashing together** (red + blue) | Stopping: writing and checking files, unmounting the stick | **Do not remove the stick** — wait for the next state |
| **READY + LOGGING flashing together** (green + blue) | Stick unmounted | Safe to remove the stick. Inserting a stick returns to READY / CLOCK NOT SET |
| **All four steady** | Shutting down | Wait 20 s, then remove power |

Rule of thumb: a **steady** light is a state you can act on; a **flashing** light is the unit busy or unhappy — wait or read the count.

**The display says it in words.** MK2 has a small screen: READY shows the clock and time source; a fault shows
`FAULT E21 IMU NOT FOUND` and what to check; warnings that don't stop logging scroll along the bottom line.
The full list of codes is in `FAULT_CODES.md` (also on the web page under *Fault codes*).

## The button
Panel label: **RUN / STOP — hold 3 s to shut down**
- **Short press** → start logging (LOGGING heartbeat) / stop logging (FAULT+LOGGING flash, then READY+LOGGING flash).
- **Hold 3 seconds** → clean shutdown (all four steady). Wait 20 s before removing power.
- Presses are ignored while the unit is starting up or stopping.

## A run, start to finish
1. Power on. Wait for yellow or green (red flashing = put the stick in).
2. Look at a clock (phone or GPS watch). **Write down the time.** Press the button → blue.
3. When finished: **write down the time**, press the button → red+blue → green+blue.
4. Pull the stick. Hold the button 3 s to shut down if you're finished with the unit.

## Getting the data
Stick into a Windows laptop → folder `SESSION_<date>_<time>` → open the CSV files in Excel.
The date/time in the folder name is the **unit's** clock, which is only right if it was set that
day — use your written times (SOP §7).

## Connecting a laptop (setup, download over the network, checks)
Ethernet lead straight between laptop and unit → browser → **https://192.168.7.1** → accept the
certificate warning → user `logger` and the web password.

## If something's wrong
Red flashing with the stick in → stick not labelled ENVLOG, or not exFAT. Any other problem:
note the light pattern and see SOP §9.
