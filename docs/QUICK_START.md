# envlogger — Quick Start (one page)

*Firmware 0.5.19 · Pi 3B+ · no GPS. Keep this card with the unit. Full procedure: SOP.md.*

## The four lights (panel labels: FAULT · CLOCK NOT SET · READY · LOGGING)

**Single lights**
| Light | What it means | What to do |
|---|---|---|
| **READY** (green) steady | Ready to log; clock has been set since power-on | Press the button to start |
| **CLOCK NOT SET** (yellow) steady | Ready to log, but the clock has not been set since power-on | Fine to log — **write the time on the run sheet**. Or set the clock from a laptop, which turns this into READY |
| **LOGGING** (blue) heartbeat — a blink every second | Recording | Leave it alone. Do not remove the stick or the power |
| **LOGGING** (blue) heartbeat with a yellow blink after each | Recording, clock not set | As above — your written times matter |
| **FAULT** (red) 1 flash, pause | No memory stick found | Insert a stick labelled ENVLOG (exFAT) |
| **FAULT** (red) 2 flashes, pause | Stick full — logging has stopped and closed its files | Swap the stick; press to start again (note the time) |
| **FAULT** (red) 3 flashes, pause | Motion sensor (IMU) not answering | Check the IMU lead at both ends; see SOP §9 |
| **FAULT** (red) 4 flashes, pause | Cannot write to the stick | Swap the stick |
| **FAULT** (red) slow steady blink | Internal software fault | Power-cycle once; if it repeats, maintainer |

**Combinations** (two or more lights together)
| Lights | What it means | What to do |
|---|---|---|
| **All four flashing** | Starting up (about 10–15 s after power-on) | Wait |
| **FAULT + LOGGING flashing together** (red + blue) | Stopping: writing and checking files, unmounting the stick | **Do not remove the stick** — wait for the next state |
| **READY + LOGGING flashing together** (green + blue) | Stick unmounted | Safe to remove the stick. Inserting a stick returns to READY / CLOCK NOT SET |
| **All four steady** | Shutting down | Wait 20 s, then remove power |

Rule of thumb: a **steady** light is a state you can act on; a **flashing** light is the unit busy or unhappy — wait or read the count.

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
