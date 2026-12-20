# envlogger ↔ TFT43 serial protocol (version 1)

The MK2 front panel is a BigTreeTech TFT43 V3.0 (480×272 touch screen, STM32F207) running
envlogger's own firmware. The Pi daemon is the **source of truth**; the TFT only **renders** what
it is sent and **asks** for actions. Nothing the TFT does can affect logging except the three
commands below, every one of which is audited on the Pi as actor `tft`.

This document is the contract between `envlogger/tft.py` (Pi) and `tft43-firmware/src/proto.c`
(panel), both in this repository and released under one version number; a breaking change bumps `proto`.

## 1. Link

| | |
|---|---|
| Physical | TFT43 "RS232" header (3.3 V TTL, **not** RS-232 levels) → Pi 4 UART4, GPIO8 TXD (pin 24) / GPIO9 RXD (pin 21); on a 3B+ a 3.3 V USB-to-TTL cable |
| Pi device | `/dev/envlogger-tft` (udev symlink, see `system/99-envlogger-usb.rules`) |
| Settings | 115200 baud, 8N1, no flow control |
| Framing | one JSON object per line, `\n` terminated, UTF-8, no pretty-printing |
| Line limit | ≤ 1536 bytes either direction; a longer line is discarded by the receiver |
| Field order | not significant; unknown fields and unknown `t` values are **ignored**, never an error |

Every message has `"t"` (type). Numbers are plain JSON numbers; `null` means "not known".
Strings sent for display are already formatted by the Pi (units, rounding) so the firmware never
has to do locale, time or unit arithmetic — it prints what it is given.

### Link supervision

* TFT sends `ping` every 3 s. Pi marks the link **down** after 10 s without any TFT message
  (fault **E55 DISPLAY LINK DOWN**, WARN class — logging is unaffected) and **up** again on the next
  message.
* TFT shows **NO LINK TO LOGGER** after 5 s without a `status` message, and keeps the last data
  greyed out.
* Pi reopens the port every 5 s if it is absent or errors (adapter unplugged).
* Either side may send `hello` at any time; the other answers with its own `hello` and the Pi
  follows with a full set of all periodic messages so a freshly booted TFT is populated at once.

## 2. Pi → TFT

| `t` | Rate | Purpose |
|---|---|---|
| `hello` | on open / on request | identity and capabilities |
| `status` | 2 Hz, **and at once** on state or lock change | state machine, clock, session summary — drives HOME |
| `time` | 1 Hz | TIME screen |
| `gps` | 1 Hz | GPS screen |
| `sky` | 1 Hz | SKY screen (satellite list) |
| `env` | 1 Hz | ENV screen |
| `motion` | 2 Hz | MOTION screen |
| `usb` | 0.2 Hz + on change | USB screen and HOME fill bar |
| `faults` | on change + 0.2 Hz | FAULTS screen, red banner, fault jump |
| `system` | 0.2 Hz | SYSTEM screen |
| `ack` | reply to `cmd` | result |
| `pong` | reply to `ping` | — |

### `hello`
```json
{"t":"hello","who":"envlogger","ver":"0.9.2","proto":1,
 "screens":["HOME","TIME","GPS","SKY","ENV","MOTION","USB","FAULTS","SYSTEM"],"gps":true,
 "power":{"idle_dim_s":300,"sleep_s":60,"sleep_backlight_pct":0,"lock_off_s":10,"wake_on_fault":true}}
```
`gps:false` → firmware hides GPS and SKY tabs. `power` is the panel power policy (§4); the Pi's
`envlogger.toml` is the single place it is configured.

### `status`
```json
{"t":"status","state":"LOGGING","utc":"21:54:03","date":"2026-12-18","tsrc":"GPS+PPS",
 "session":"20261218_2140","elapsed":"00:14:03","imu":84240,"env":168,"peak_g":1.4,
 "ready":true,"reason":null,"worst":"WARN","nfaults":1,"ticker":"E43 SBAS NOT APPLIED",
 "hint":"press STOP to end the session","locked":false}
```
* `state`: `INIT · READY · LOGGING · STOPPING · SAFE_REMOVE · ERROR · SHUTDOWN`
* `ready`: a session may be started now; `reason` is the blocking fault text otherwise.
* `worst`: `null · "INFO" · "WARN" · "FAULT"` — `"FAULT"` means the red LED is on.
* `ticker`: non-blocking faults, already joined; may be `""`.
* `hint`: one line for the bottom of HOME (what the operator should do next).
* `locked`: the lock-out key switch (on the Pi, GPIO16) is in RUN. The firmware shows a padlock in
  the header, greys START/STOP/SHUTDOWN, and **ignores touch and encoder input** apart from a 2 s
  "LOCKED — turn the key" toast when something is pressed. Screens keep updating. The Pi refuses
  every `cmd` while locked regardless of what the panel believes (`ack ok:false msg:"LOCKED …"`).

### `time`
```json
{"t":"time","utc":"21:54:03","local":"21:54:03 GMT","date":"2026-12-18","src":"GPS+PPS",
 "offset":"+3 µs","rtc":"present","pps":"pulsing","gps_synced":true}
```

### `gps`
```json
{"t":"gps","fix":"3D","used":11,"seen":19,"hdop":"0.8","qual":"DGPS","lat":"53.84912",
 "lon":"-1.83471","alt":"142 m","spd":"0.1 kn","trk":"—","sbas":true,"ant":"ok"}
```
Position strings are `"—"` when unknown.

### `sky`
```json
{"t":"sky","used":11,"seen":19,"fix":"3D",
 "sats":[["G",12,215,44,47,1],["E",7,60,31,39,1],["S",123,180,28,35,0]]}
```
`sats[i] = [gnss, prn, az_deg, el_deg, cn0_dBHz, used]` with `gnss` one of
`G` GPS · `E` Galileo · `R` GLONASS · `C` BeiDou · `S` SBAS · `J` QZSS · `?`.
`az`/`el` may be `null`. Sorted by constellation then C/N0 descending; at most 32 entries.

### `env`
```json
{"t":"env","air":"21.4 °C","rh":"47 %","probes":["21.62 °C","21.58 °C"],"imu":"24.1 °C"}
```
Missing sensor → `null` field / empty list.

### `motion`
```json
{"t":"motion","peak":"1.02 g","rms":"0.998 g","ax":"+0.01","ay":"-0.02","az":"+1.00",
 "gyro":"1 dps","shock":"2.3 g, 40 s ago"}
```
`shock` is `null` until a shock has been detected this session.

### `usb`
```json
{"t":"usb","mounted":true,"pct":37.2,"total":"29.1 GB","used":"10.8 GB","free":"18.3 GB",
 "left":"~212 h left","session":"18 MB"}
```

### `faults`
```json
{"t":"faults","blocking":true,
 "list":[["E10","FAULT","NO USB STICK","check USB stick"],["E43","WARN","SBAS NOT APPLIED",""]]}
```
`list[i] = [code, class, text, hint]`, FAULT class first. The firmware jumps to the FAULTS screen
when a **new FAULT-class code appears** that was not in the previous `faults` message, and may
leave again.

### `system`
```json
{"t":"system","ver":"0.9.0","ip":"192.168.7.1","up":"3h12","cpu":"52 °C","throttled":"—",
 "sd_free":"24.1 GB","web":true,"gpsd":true,"state":"READY","host":"envlogger"}
```

### `ack`
```json
{"t":"ack","id":7,"ok":false,"msg":"E10 NO USB STICK"}
```

## 3. TFT → Pi

| `t` | When | Fields |
|---|---|---|
| `hello` | boot, and whenever it sees the Pi's `hello` | `fw` firmware version, `hw` `"TFT43 V3.0"`, `proto` |
| `ping` | every 3 s | — |
| `cmd` | operator confirmed an action | `id` (1…65535, wraps), `cmd` |
| `screen` | screen changed | `name` — informational only, Pi logs it at debug level |
| `power` | panel enters/leaves sleep | `mode`: `"low"` or `"full"` — Pi drops to a 0.2 Hz `status` heartbeat (+ `faults` on change) while low, and resends `hello` + a full snapshot on `"full"` |

### `cmd`
```json
{"t":"cmd","id":7,"cmd":"start"}
```
| `cmd` | Pi action | Audited as |
|---|---|---|
| `start` | `start_logging("tft")` — refused with the blocking fault if not ready | `tft start` |
| `stop` | `stop_logging("tft")` — same as the button: flush, unmount, SAFE_REMOVE | `tft stop` |
| `shutdown` | orderly shutdown — same as holding the button | `tft shutdown` |

**The firmware must require a second touch (confirm) for `stop` and `shutdown`.** `start` is one
touch, like the button. Anything else returns `ack ok:false msg:"unknown command"`. The Pi
answers every `cmd` with an `ack` carrying the same `id` within 2 s; the firmware shows `msg` for
3 s when `ok` is false.

## 4. Firmware behaviour that is part of the contract

* **Input devices.** Touch (XPT2046) and the rotary encoder on the TFT43's `ENC` pads (ENA PA8,
  ENB PC9, BTN PC8) are equivalent: turn = previous/next tab, press = activate the highlighted
  control on the current screen (HOME: START or STOP; the STOP/SHUTDOWN confirm dialog is
  navigated by turning to YES/CANCEL and pressing). A long press (≥ 1 s) toggles PIN. Encoder
  detents are debounced in firmware (quadrature state table, 4 transitions per detent).
* **Lock-out.** While `status.locked` is true, touch and encoder generate no actions (see §2
  `status`). The lock state arrives from the Pi; the panel has no key input of its own, so a
  panel that has lost the link keeps the last known state and, because it has also lost the
  link, cannot command anything anyway.
* Screens are tabs along the bottom edge; the active one is highlighted. Touch anywhere else is
  ignored unless the screen shows a button.
* 30 s after the last touch the display returns to HOME unless the operator pressed **PIN**.
* **Power policy** (values from `hello.power`):
  * Any state: backlight to 30 % after `idle_dim_s` without touch/turn; any input restores it.
  * **LOGGING: sleep.** After `sleep_s` without input the panel sets the backlight to
    `sleep_backlight_pct` (0 = off), puts the SSD1963 to sleep (DISPLAY OFF + SLP IN), stops
    rendering, sends `power:"low"`, and only keeps the link alive (`ping` every 3 s, parse `status`
    for state changes). Panel draw drops from ~250 mA to roughly 30 mA. The logger's blue LED is
    the running indication while the panel is dark.
  * **Wake**: any touch or encoder movement — the waking input is **swallowed**, it never acts —
    or `state` leaving LOGGING (STOPPING/SAFE_REMOVE/ERROR/SHUTDOWN always wake and stay awake), or,
    with `wake_on_fault`, a new FAULT-class code (wakes for `sleep_s`, then sleeps again with the
    red band still shown on wake). On wake the panel sends `power:"full"`, re-inits the controller,
    and redraws from the snapshot the Pi sends.
  * **LOCK → screen off.** When `status.locked` goes true (any state), the panel shows a full-width
    banner **"LOCKED — screen off in 10"** counting down `lock_off_s` seconds over the current
    screen, then goes **fully dark**: backlight 0 % regardless of `sleep_backlight_pct`, SSD1963
    DISPLAY OFF + SLP IN, rendering stopped, `power:"low"` sent. While locked, a touch or turn is a
    **peek**: the panel wakes, shows the current screen with the padlock and LOCKED toast, and
    restarts the `lock_off_s` countdown; it never acts. `wake_on_fault` and state changes away from
    LOGGING also peek for `lock_off_s` (so SAVING / SAFE TO REMOVE are seen, then it darkens again).
    `status.locked` going false wakes the panel **at once** (the Pi pushes `status` immediately on
    a key change and on every state change, so a sleeping panel is not waiting on the 5 s
    heartbeat) and returns it to the normal idle/sleep rules.
* The HOME bottom edge carries the USB fill bar 0–100 % whenever `usb.mounted`.
* With `worst == "FAULT"` a red band with the first FAULT code is drawn on **every** screen.
* While `state` is `STOPPING` the TFT shows **SAVING — DO NOT REMOVE THE STICK** full-screen and
  ignores touches.

## 5. Versioning

`proto` is an integer. Additive changes (new fields, new message types) do not bump it. A
removed or re-typed field does. Each side prints the other's `proto` on its SYSTEM screen /
status page; a mismatch is shown, not fatal.
