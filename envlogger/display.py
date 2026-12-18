"""3.12" 256x64 SSD1322 OLED (4-wire SPI) status display.

Runs in its own thread at 2 Hz and reads daemon state; it never influences logging. If the
display cannot be opened or stops responding, `error` is set (fault E55), the LEDs remain the
authoritative indication, and the daemon carries on.

Screens
  BOOT      envlogger + version + "starting"            (until READY)
  READY     big UTC clock | time source | fix/sats | USB | "PRESS TO START"
  LOGGING   session name | elapsed | rows | peak g (1 s) | temps | time source
  STOPPING  "SAVING - DO NOT REMOVE STICK"
  SAFE      "SAFE TO REMOVE STICK"
  SHUTDOWN  "SHUTTING DOWN - wait 20 s"
  FAULT     code + text (cycles through active codes), what to do
Any WARN/INFO codes active while READY/LOGGING are shown as a ticker on the bottom line.

Burn-in care: contrast drops after `dim_after_s` of no state change; the whole frame shifts by
one pixel every minute.
"""
import logging, threading, time
from datetime import datetime, timezone

log = logging.getLogger("envlogger.display")

class Display(threading.Thread):
    W, H = 256, 64

    def __init__(self, cfg, daemon):
        super().__init__(name="display", daemon=True)
        self.cfg, self.d = cfg, daemon
        self.error = None
        self.dev = None
        self._stop = threading.Event()
        self._last_state_change = time.monotonic()
        self._last_state = None
        self._fonts = {}
        try:
            from luma.core.interface.serial import spi
            from luma.oled.device import ssd1322
            serial = spi(port=int(cfg["spi_port"]), device=int(cfg["spi_device"]),
                         gpio_DC=int(cfg["gpio_dc"]), gpio_RST=int(cfg["gpio_rst"]), bus_speed_hz=8_000_000)
            self.dev = ssd1322(serial, width=self.W, height=self.H, rotate=0, mode="1")
            self.dev.contrast(255)
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"
            log.error("DISPLAY DISABLED: %s", self.error)

    # ---------------------------------------------------------------- fonts
    def font(self, size):
        if size not in self._fonts:
            from PIL import ImageFont
            for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
                         "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"):
                try:
                    self._fonts[size] = ImageFont.truetype(path, size); break
                except OSError:
                    continue
            else:
                self._fonts[size] = ImageFont.load_default()
        return self._fonts[size]

    def stop(self): self._stop.set()

    # ---------------------------------------------------------------- content
    def _lines(self):
        """Return (screen_name, list of (x, y, text, size)) for the current state."""
        d = self.d; st = d.state
        now = datetime.now(timezone.utc)
        clock = now.strftime("%H:%M:%S"); date = now.strftime("%Y-%m-%d")
        tsrc = d.timemon.status()["source"]
        active = d.faults.active()
        ticker = "  ".join(f"{f['code']} {f['text']}" for f in active if f["class"] != "FAULT")
        if st == "INIT":
            return "BOOT", [(4, 2, "envlogger", 22), (4, 30, f"v{__import__('envlogger').__version__}", 14), (4, 48, "starting - checking sensors", 12)]
        if st == "ERROR":
            blocking = [f for f in active if f["class"] == "FAULT"] or active
            if blocking:
                i = int(time.monotonic() // 3) % len(blocking); f = blocking[i]
                hint = {"1": "check USB stick", "2": "check sensor wiring", "3": "set clock (web) or wait for GPS",
                        "4": "check GPS HAT / antenna", "5": "see web Status page"}[f["code"][1]]
                return "FAULT", [(4, 0, f"FAULT {f['code']}", 20), (4, 24, f["text"], 16), (4, 46, hint, 12),
                                 (180, 50, f"{i+1}/{len(blocking)}" if len(blocking) > 1 else "", 10)]
            return "FAULT", [(4, 4, "FAULT", 22), (4, 36, (d.error or "")[:34], 12)]
        if st == "LOGGING" and d.session is not None:
            rc = d.session.row_counts(); el = int(time.time() - d.session.meta["start_unix_ns"] / 1e9)
            peak = getattr(d, "last_peak_g", None)
            return "LOGGING", [(4, 0, "LOGGING", 14), (90, 0, clock, 14), (190, 0, tsrc, 11),
                               (4, 18, f"{d.session.dir.rsplit('/', 1)[-1][-15:]}  {el // 3600:02d}:{el % 3600 // 60:02d}:{el % 60:02d}", 12),
                               (4, 32, f"imu {rc.get('imu', 0):,}  env {rc.get('env', 0)}" + (f"  peak {peak:.1f} g" if peak else ""), 12),
                               (4, 46, ticker[:42] if ticker else "press to stop", 11)]
        if st == "STOPPING":
            return "STOPPING", [(4, 6, "SAVING...", 22), (4, 38, "DO NOT REMOVE THE STICK", 13)]
        if st == "SAFE_REMOVE":
            return "SAFE", [(4, 6, "SAFE TO REMOVE", 22), (4, 38, "stick unmounted - insert to continue", 11)]
        if st == "SHUTDOWN":
            return "SHUTDOWN", [(4, 6, "SHUTTING DOWN", 22), (4, 38, "wait 20 s before removing power", 11)]
        # READY
        g = d.gps.snapshot(include_position=False) if d.cfg["gps"]["enabled"] else None
        fix = f"GPS {g['fix']} {g['sats_used']}/{g['sats_seen']}" if g else "no GPS"
        usb = "USB ok" if d.readiness() is None else "no USB"
        return "READY", [(4, 0, clock, 30), (150, 4, date, 12), (150, 20, tsrc, 12),
                         (4, 34, f"READY  {fix}  {usb}", 12),
                         (4, 48, ticker[:42] if ticker else "PRESS BUTTON TO START", 12)]

    # ---------------------------------------------------------------- loop
    def run(self):
        if self.dev is None: return
        from luma.core.render import canvas
        shift = 0
        while not self._stop.is_set():
            try:
                screen, items = self._lines()
                if screen != self._last_state:
                    self._last_state = screen; self._last_state_change = time.monotonic(); self.dev.contrast(255)
                elif time.monotonic() - self._last_state_change > self.cfg.get("dim_after_s", 300):
                    self.dev.contrast(40)
                shift = (int(time.monotonic() // 60) % 3) - 1
                with canvas(self.dev) as draw:
                    for x, y, text, size in items:
                        if text: draw.text((x + shift, y + shift), text, font=self.font(size), fill="white")
                self.error = None
            except Exception as e:  # noqa: BLE001
                if not self.error: log.error("display write failed: %s", e)
                self.error = f"{type(e).__name__}: {e}"
                time.sleep(5)
            self._stop.wait(0.5)
        try: self.dev.hide()
        except Exception: pass
