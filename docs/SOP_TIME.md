# SOP — Time-stamping runs on a unit without GPS/RTC

**Applies to** builds with `[gps] enabled = false` (Pi 3B+ without the GPS HAT). The Pi has no
real-time clock: on power-up it restores the time last saved by `fake-hwclock` (hourly and at
shutdown), so absolute time is wrong by however long the unit was unpowered, and it drifts by
about 2–3 s/day while running. **Relative timing inside a session is accurate**; absolute time
must be pinned by the operator.

## Rule
Every session needs at least one operator-noted wall-clock time. Without it the data cannot be
placed on a calendar.

## Before deployment (bench, laptop connected)
1. Check the laptop's clock: Windows → Settings → Time & language → *Sync now*, or compare with
   a reference (GPS watch, phone with network time, speaking clock).
2. Web UI → **Time & GPS** → **Set Pi clock from this laptop's clock**. The LED changes from yellow to green: `time_source` becomes `SYSCLOCK-SET`.
3. Keep the unit powered from now on if you can. If it is power-cycled before the run, the
   clock reverts to the last saved value and the yellow LED comes back on. This is still fine —
   the run sheet is what matters — but the web step is cheap insurance.

## At the run (operator)
1. Have a reference clock to hand (GPS watch / phone with automatic time). Note which one.
2. Prepare to press the button **on a whole minute** if practical; otherwise note seconds.
3. Press **RUN**; at the same moment note the time. Write on the run sheet:
   `Unit ID · Reference used · START local time (hh:mm:ss) · date · LED lit (green/yellow)`
4. At the end press **STOP** and note the time the same way. The stop note lets the tool remove
   drift; it matters on runs longer than a few hours.
5. Note the timezone in use (UK: GMT = +00:00, BST = +01:00).

## Pulling the data (laptop)
1. Copy the session folder (`SESSION_…`) off the stick.
2. Open `meta.json`, confirm `time_profile` is `sysclock` and read `time_at_start.source`.
3. Run, from the repository's `tools/` folder (Python 3 on the laptop):
   ```
   python retime.py "D:\SESSION_20260909_131502Z" --start "2026-09-09 14:32:00" --stop "2026-09-09 16:05:30" --tz +01:00 --note "ref: Garmin GPS watch, operator JS"
   ```
4. Use the files in `SESSION_…/retimed/`. `TIMING_CORRECTION.json` records the offset, drift and
   your note; keep it with the data. Originals are untouched.
5. Log the run in `docs/DEPLOYMENT_LOG.md` (unit, session name, noted times, reference, offset applied).

## Sanity checks
- Offset should roughly equal the time the unit was unpowered since the last laptop sync. A
  surprising value means a mis-read note — check before trusting the data.
- Drift beyond ±100 ppm suggests a wrong note rather than the crystal.
- `SYSCLOCK-SET` in `time_source` with a small offset = clock was set that day; `SYSCLOCK-UNSET`
  = expect a large offset.

## Run sheet (print and keep with the unit)
| Date | Unit ID | Session (from meta.json, later) | START local | STOP local | TZ | Reference clock | LED at start (G/Y) | Operator | Offset applied (s) |
|------|---------|-------------------------------|-------------|------------|----|-----------------|--------------|----------|--------------------|
|      |         |                               |             |            |    |                 |              |          |                    |

## Upgrade path
If absolute time to the second without operator notes is needed later: fit an RV-3028 RTC
breakout (I2C 0x52 — not a DS3231/PCF8523, both use 0x68 which the IMU occupies), or the GPS HAT
and switch `[gps] enabled = true`.
