"""3.12" 256x64 SSD1322 OLED (4-wire SPI) with a rotary encoder to move between screens.

Screens (turn the encoder; wraps): HOME · TIME · GPS · SKY · ENV · MOTION · USB · FAULTS · SYSTEM.
SKY = constellation plot (left) and per-satellite C/N0 bars (right), used satellites filled.
Rules: 30 s after the last turn the display returns to HOME unless the screen is pinned (press
to pin/unpin); a newly raised FAULT jumps to the FAULT view; turning away is allowed. A thin bar
along the bottom of HOME shows USB stick fill 0-100 %.

The display never influences logging. If it cannot be opened or stops responding, `error` is
set (fault E55) and the LEDs remain authoritative.
"""
import logging, os, socket, subprocess, threading, time
from datetime import datetime, timezone

log = logging.getLogger("envlogger.display")
SCREENS = ["HOME", "TIME", "GPS", "SKY", "ENV", "MOTION", "USB", "FAULTS", "SYSTEM"]
AUTO_HOME_S = 30
SHORT_SRC = {"SYSCLOCK-UNSET": "UNSET", "BROWSER-SET": "BROWSER"}   # time_source labels that fit the header

class Display(threading.Thread):
    W, H = 256, 64

    def __init__(self, cfg, daemon):
        super().__init__(name="display", daemon=True)
        self.cfg, self.d = cfg, daemon
        self.error = None
        self.dev = None
        self._stop = threading.Event()
        self._fonts = {}
        self.index, self.pinned = 0, False
        self._last_turn = 0.0
        self._last_fault_codes = set()
        self._contrast_state = None
        self._last_activity = time.monotonic()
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

    # ---------------------------------------------------------------- encoder hooks
    def turn(self, step):
        self.index = (self.index + step) % len(SCREENS)
        self._last_turn = self._last_activity = time.monotonic()

    def press(self):
        self.pinned = not self.pinned
        self._last_turn = self._last_activity = time.monotonic()

    def show(self, name):
        self.index = SCREENS.index(name)

    # ---------------------------------------------------------------- helpers
    def font(self, size):
        if size not in self._fonts:
            from PIL import ImageFont
            for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
                         "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"):
                try: self._fonts[size] = ImageFont.truetype(path, size); break
                except OSError: continue
            else:
                self._fonts[size] = ImageFont.load_default()
        return self._fonts[size]

    def stop(self): self._stop.set()

    @staticmethod
    def _ip():
        try:
            out = subprocess.run(["ip", "-4", "-o", "addr", "show", "scope", "global"], capture_output=True, text=True, timeout=2).stdout
            return out.split()[3].split("/")[0] if out else "no IP"
        except (OSError, IndexError, subprocess.TimeoutExpired): return "?"

    def _header(self, title, items):
        """Screen title top-left, position dots top-right; returns y offset for body."""
        dots = "".join("●" if i == self.index else "·" for i in range(len(SCREENS)))
        pin = " PIN" if self.pinned else ""
        items.append((2, 0, title, 11)); items.append((150, 0, dots + pin, 10))
        return 13

    # ---------------------------------------------------------------- screens
    def s_home(self, I):
        d = self.d; st = d.state; now = datetime.now(timezone.utc)
        clock, date = now.strftime("%H:%M:%S"), now.strftime("%Y-%m-%d")
        tsrc = d.timemon.status()["source"]
        active = d.faults.active()
        ticker = "  ".join(f"{f['code']} {f['text']}" for f in active if f["class"] != "FAULT")
        if st == "STOPPING": I += [(4, 6, "SAVING...", 22), (4, 38, "DO NOT REMOVE THE STICK", 13)]; return
        if st == "SAFE_REMOVE": I += [(4, 6, "SAFE TO REMOVE", 22), (4, 38, "stick unmounted - insert to continue", 11)]; return
        if st == "SHUTDOWN": I += [(4, 6, "SHUTTING DOWN", 22), (4, 38, "wait 20 s before removing power", 11)]; return
        if st == "LOGGING" and d.session is not None:
            rc = d.session.row_counts(); el = int(time.time() - d.session.meta["start_unix_ns"] / 1e9)
            peak = getattr(d, "last_peak_g", None)
            I += [(4, 0, "LOGGING", 14), (90, 0, clock, 14), (186, 1, SHORT_SRC.get(tsrc, tsrc)[:9], 11),
                  (4, 17, f"{d.session.dir.rsplit('/', 1)[-1][-15:]}  {el // 3600:02d}:{el % 3600 // 60:02d}:{el % 60:02d}", 12),
                  (4, 30, f"imu {rc.get('imu', 0):,}  env {rc.get('env', 0)}" + (f"  peak {peak:.1f} g" if peak else ""), 12),
                  (4, 43, ticker[:42] if ticker else "press to stop", 11)]   # bar sits below at y=59
        else:
            g = d.gps.snapshot(include_position=False) if d.cfg["gps"]["enabled"] else None
            fix = f"GPS {g['fix']} {g['sats_used']}/{g['sats_seen']}" if g else "no GPS"
            usb = "USB ok" if d.readiness() is None else "no USB"
            I += [(4, 0, clock, 30), (150, 4, date, 12), (150, 20, tsrc, 12),
                  (4, 32, f"READY  {fix}  {usb}", 12), (4, 45, ticker[:42] if ticker else "PRESS BUTTON TO START", 11)]
        u = self.d.usb_status()
        if u["mounted"]: I.append(("bar", 0, 59, 256, 4, u["percent"] / 100.0))   # USB fill 0-100 % along the bottom edge

    def s_time(self, I):
        y = self._header("TIME", I); d = self.d; st = d.timemon.status(); tr = st.get("tracking", {})
        utc = datetime.now(timezone.utc); loc = datetime.now().astimezone()
        pps = d.gps.pps() if d.cfg["gps"]["enabled"] else {"present": False, "pulsing": False}
        off = tr.get("offset_s"); offs = f"{off * 1e6:+.0f} µs" if off is not None and abs(off) < 1 else (f"{off:+.2f} s" if off is not None else "—")
        I += [(2, y, f"UTC {utc.strftime('%H:%M:%S')}   local {loc.strftime('%H:%M:%S %Z')}", 13),
              (2, y + 16, f"source {st['source']}   offset {offs}", 12),
              (2, y + 30, f"RTC {'present' if st['rtc_device'] else 'absent'}   PPS {'pulsing' if pps.get('pulsing') else ('present' if pps.get('present') else 'absent')}   {utc.strftime('%Y-%m-%d')}", 11)]

    def s_gps(self, I):
        y = self._header("GPS", I); d = self.d
        if not d.cfg["gps"]["enabled"]: I.append((2, y + 10, "GPS not fitted on this build", 12)); return
        g = d.gps.detail()
        pos = f"{g['lat']:.5f} {g['lon']:.5f}" if g.get("lat") is not None else "no position"
        I += [(2, y, f"{g['fix']}  {g['sats_used']}/{g['sats_seen']} sats  HDOP {g['hdop'] if g['hdop'] is not None else '—'}  {g['fix_quality'] or ''}", 12),
              (2, y + 14, pos, 14),
              (2, y + 31, f"alt {g['alt_m']:.0f} m  " if g.get("alt_m") is not None else "alt —  ", 11)]
        spd = g.get("speed_mps"); trk = g.get("track_deg")
        I.append((80, y + 31, (f"{spd * 1.94384:.1f} kn  " if spd is not None else "") + (f"{trk:.0f}°  " if trk is not None else "") + ("SBAS" if g["status_code"] == 2 else "no SBAS"), 11))

    def s_sky(self, I):
        """Sky view (azimuth/elevation polar plot) and signal bars. Items use the drawing primitives
        handled in run(): ("ellipse", x0, y0, x1, y1, fill), ("line", x0, y0, x1, y1), ("bar", ...)."""
        import math as _m
        y = self._header("SKY", I); d = self.d
        if not d.cfg["gps"]["enabled"]: I.append((2, y + 10, "GPS not fitted on this build", 12)); return
        g = d.gps.detail(); sats = g["satellites"]
        cx, cy, R = 30, 38, 25                       # plot centre and horizon radius (fits 64 px)
        for r in (R, int(R * 2 / 3), int(R / 3)):
            I.append(("ellipse", cx - r, cy - r, cx + r, cy + r, None))
        I += [("line", cx - R, cy, cx + R, cy), ("line", cx, cy - R, cx, cy + R), (cx - 3, cy - R - 10, "N", 8)]
        for sat in sats:
            if sat["el"] is None or sat["az"] is None: continue
            rr = R * (90 - sat["el"]) / 90.0; a = _m.radians(sat["az"] - 90)
            x, yy = cx + rr * _m.cos(a), cy + rr * _m.sin(a)
            I.append(("ellipse", x - 2, yy - 2, x + 2, yy + 2, "white" if sat["used"] else None))
        # signal bars: sorted by constellation then SNR, up to 26 bars of 6 px in the right-hand area
        order = {"GPS": 0, "Galileo": 1, "GLONASS": 2, "BeiDou": 3, "SBAS": 4, "QZSS": 5}
        bars = sorted(sats, key=lambda t: (order.get(t["constellation"], 9), -(t["snr"] or 0)))[:26]
        x0, base, hmax = 66, 55, 30
        I.append((x0, y, f"{g['sats_used']}/{g['sats_seen']} sats  {g['fix']}  {g['fix_quality'] or ''}  C/N0", 10))
        for i, sat in enumerate(bars):
            h = int(min(1.0, (sat["snr"] or 0) / 50.0) * hmax); bx = x0 + i * 7
            if h > 0:
                if sat["used"]: I.append(("rect", bx, base - h, bx + 5, base, "white"))
                else: I.append(("rect", bx, base - h, bx + 5, base, None))
            else:
                I.append(("line", bx, base, bx + 5, base))
        # constellation initials under the bars where a group starts
        last = None
        for i, sat in enumerate(bars):
            c = sat["constellation"]
            if c != last: I.append((x0 + i * 7, 56, {"GPS": "G", "Galileo": "E", "GLONASS": "R", "BeiDou": "C", "SBAS": "S", "QZSS": "J"}.get(c, "?"), 8)); last = c

    def s_env(self, I):
        y = self._header("ENVIRONMENT", I); e = self.d.sample_env()
        if not e: I.append((2, y + 10, "no environmental sensors read yet", 12)); return
        t, rh = e.get("dht22_temp_c"), e.get("dht22_rh_pct")
        I.append((2, y, f"air {t:.1f} °C  {rh:.0f} %RH" if t is not None else "DHT22 —", 15))
        probes = [(k, v) for k, v in e.items() if k.startswith("ds18b20_")]
        I.append((2, y + 18, "  ".join(f"probe {v:.2f} °C" for _, v in probes if v is not None) or "no DS18B20 probe", 13))
        it = e.get("imu_temp_c"); I.append((2, y + 34, f"IMU die {it:.1f} °C" if it is not None else "", 11))

    def s_motion(self, I):
        y = self._header("MOTION", I); m = self.d.sample_motion()
        if not m: I.append((2, y + 10, "IMU not available", 12)); return
        I += [(2, y, f"|a| peak {m['peak']:.2f} g   rms {m['rms']:.3f} g", 14),
              (2, y + 17, f"x {m['ax']:+.2f}  y {m['ay']:+.2f}  z {m['az']:+.2f} g   gyro {m['gyro']:.0f} dps", 11),
              (2, y + 31, (f"last shock {m['shock_g']:.1f} g, {m['shock_age']}" if m.get("shock_g") else "no shock this session"), 11)]

    def s_usb(self, I):
        y = self._header("USB STICK", I); u = self.d.usb_status(); d = self.d
        if not u["mounted"]: I.append((2, y + 8, "no stick mounted (label ENVLOG, exFAT)", 12)); return
        I += [(2, y, f"{u['used_gb']:.1f} of {u['total_gb']:.1f} GB used   {u['free_gb']:.1f} GB free", 12),
              (2, y + 14, f"{u['percent']:.0f}% full   ~{u['hours_left']:.0f} h left at this rate" if u["hours_left"] is not None else f"{u['percent']:.0f}% full", 12)]
        if d.session is not None:
            rc = d.session.row_counts(); I.append((2, y + 28, f"session {u['session_mb']:.0f} MB   imu {rc.get('imu', 0):,}   env {rc.get('env', 0):,}", 10))
        I.append(("bar", 2, 55, 252, 7, u["percent"] / 100.0))

    def s_faults(self, I):
        y = self._header("FAULTS", I); act = self.d.faults.active()
        if not act: I.append((2, y + 10, "no faults", 14)); return
        for i, f in enumerate(act[:4]):
            I.append((2, y + i * 12, f"{f['code']} {f['class'][0]} {f['text']}"[:40], 11))
        if len(act) > 4: I.append((200, 52, f"+{len(act) - 4} more", 10))

    def s_system(self, I):
        y = self._header("SYSTEM", I); d = self.d
        import envlogger as pkg
        try:
            with open("/proc/uptime") as f: up = int(float(f.read().split()[0]))
        except OSError: up = 0
        try: st = os.statvfs("/"); sdfree = st.f_bavail * st.f_frsize / 1e9
        except OSError: sdfree = 0
        from .main import cpu_temp_c, throttled_hex
        web = os.path.exists(os.path.join(os.path.dirname(d.cfg["control"]["socket"]), "web.sock"))
        I += [(2, y, f"v{pkg.__version__}   {self._ip()}   up {up // 3600}h{up % 3600 // 60:02d}", 12),
              (2, y + 14, f"CPU {cpu_temp_c()} °C   throttle {throttled_hex() or '—'}   SD free {sdfree:.1f} GB", 11),
              (2, y + 27, f"web {'up' if web else 'DOWN'}   gpsd {'up' if d.gps.connected else 'down'}   state {d.state}", 11)]

    # ---------------------------------------------------------------- frame
    def _frame(self):
        d = self.d; items = []
        if d.state == "INIT":
            import envlogger as pkg
            return "BOOT", [(4, 2, "envlogger", 22), (4, 30, f"v{pkg.__version__}", 14), (4, 48, "starting - checking sensors", 12)]
        # fault override: a newly raised FAULT jumps to the FAULT view
        codes = {f["code"] for f in d.faults.active() if f["class"] == "FAULT"}
        if codes - self._last_fault_codes:
            self.index, self.pinned = SCREENS.index("FAULTS"), False; self._last_turn = time.monotonic()
        self._last_fault_codes = codes
        if not self.pinned and self.index != 0 and time.monotonic() - self._last_turn > AUTO_HOME_S:
            self.index = 0
        name = SCREENS[self.index]
        if name == "HOME" and d.state == "ERROR":
            blocking = [f for f in d.faults.active() if f["class"] == "FAULT"]
            if blocking:
                i = int(time.monotonic() // 3) % len(blocking); f = blocking[i]
                hint = {"1": "check USB stick", "2": "check sensor wiring", "3": "set clock (web) or wait for GPS",
                        "4": "check GPS HAT / antenna", "5": "see web Faults page"}[f["code"][1]]
                return "FAULT", [(4, 0, f"FAULT {f['code']}", 20), (4, 24, f["text"], 16), (4, 46, hint, 12),
                                 (180, 50, f"{i + 1}/{len(blocking)}" if len(blocking) > 1 else "", 10)]
        getattr(self, "s_" + name.lower())(items)
        return name, items

    def run(self):
        if self.dev is None: return
        from luma.core.render import canvas
        last_screen = None
        while not self._stop.is_set():
            try:
                screen, items = self._frame()
                if screen != last_screen: last_screen = screen; self._last_activity = time.monotonic()
                want = 40 if time.monotonic() - self._last_activity > self.cfg.get("dim_after_s", 300) else 255
                if want != self._contrast_state: self.dev.contrast(want); self._contrast_state = want
                shift = (int(time.monotonic() // 60) % 3) - 1
                with canvas(self.dev) as draw:
                    for it in items:
                        if it[0] == "bar":
                            _, x, y, w, h, frac = it; frac = max(0.0, min(1.0, frac))
                            draw.rectangle((x + shift, y + shift, x + w - 1 + shift, y + h - 1 + shift), outline="white", fill="black")
                            if frac > 0: draw.rectangle((x + shift, y + shift, x + shift + int((w - 1) * frac), y + h - 1 + shift), fill="white")
                        elif it[0] == "ellipse":
                            _, x0, y0, x1, y1, fill = it
                            draw.ellipse((x0 + shift, y0 + shift, x1 + shift, y1 + shift), outline="white", fill=fill)
                        elif it[0] == "rect":
                            _, x0, y0, x1, y1, fill = it
                            draw.rectangle((x0 + shift, y0 + shift, x1 + shift, y1 + shift), outline="white", fill=fill)
                        elif it[0] == "line":
                            _, x0, y0, x1, y1 = it
                            draw.line((x0 + shift, y0 + shift, x1 + shift, y1 + shift), fill="white")
                        else:
                            x, y, text, size = it
                            if text: draw.text((x + shift, y + shift), text, font=self.font(size), fill="white")
                self.error = None
            except Exception as e:  # noqa: BLE001
                if not self.error: log.error("display write failed: %s", e)
                self.error = f"{type(e).__name__}: {e}"
                time.sleep(5)
            self._stop.wait(0.5)
        try: self.dev.hide()
        except Exception: pass
