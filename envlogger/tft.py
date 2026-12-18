"""Serial link to the BigTreeTech TFT43 front panel (docs/TFT_PROTOCOL.md, proto 1).

The Pi is the source of truth and only *publishes*: one JSON object per line over a USB-to-TTL
adapter at 115200 8N1. The TFT renders what it is sent and may ask for `start`, `stop` or
`shutdown`; each request is executed through the same code path as the physical button and is
audited as actor `tft`.

The link never influences logging. If the adapter is missing, the port errors, or the TFT stops
pinging for 10 s, `error` is set (fault E55, WARN) and the LEDs remain authoritative. The port is
reopened every 5 s.
"""
import json, logging, os, subprocess, threading, time
from datetime import datetime, timezone

log = logging.getLogger("envlogger.tft")

PROTO = 1
SCREENS = ["HOME", "TIME", "GPS", "SKY", "ENV", "MOTION", "USB", "FAULTS", "SYSTEM"]
MAX_LINE = 1536
LINK_TIMEOUT_S = 10.0
REOPEN_S = 5.0
GNSS_INITIAL = {"GPS": "G", "Galileo": "E", "GLONASS": "R", "BeiDou": "C", "SBAS": "S", "QZSS": "J"}
HINTS = {"1": "check USB stick", "2": "check sensor wiring", "3": "set clock (web) or wait for GPS",
         "4": "check GPS HAT / antenna", "5": "see web Faults page"}
# message type -> period in seconds (status/motion 2 Hz; usb/faults/system 0.2 Hz, faults also on change)
PERIODS = {"status": 0.5, "motion": 0.5, "time": 1.0, "gps": 1.0, "sky": 1.0, "env": 1.0,
           "usb": 5.0, "faults": 5.0, "system": 5.0}


def _fmt(v, spec, unit=""):
    return "—" if v is None else f"{v:{spec}}{unit}"


class TFTLink(threading.Thread):
    def __init__(self, cfg, daemon):
        super().__init__(name="tft", daemon=True)
        self.cfg, self.d = cfg, daemon
        self.port = cfg.get("port", "/dev/envlogger-tft")
        self.baud = int(cfg.get("baud", 115200))
        self.error = "not opened yet"
        self.remote = {}                 # last hello from the TFT (fw, hw, proto)
        self.last_rx = 0.0
        self.screen = None               # what the TFT says it is showing (informational)
        self._ser = None
        self._quit = threading.Event()
        self._next = {k: 0.0 for k in PERIODS}
        self._last_faults = None
        self._last_usb = None
        self._wlock = threading.Lock()
        self._rxbuf = b""
        self.low_power = False           # panel asleep: it asked for the slow schedule
        self._last_state = None

    def stop(self): self._quit.set()

    # ------------------------------------------------------------------ port
    def _open(self):
        try:
            import serial
        except ImportError as e:
            self.error = f"pyserial missing: {e}"; return False
        try:
            self._ser = serial.Serial(self.port, self.baud, timeout=0.05, write_timeout=1.0)
            self._ser.reset_input_buffer()
            self.error = "waiting for TFT"
            log.info("TFT port %s open at %d", self.port, self.baud)
            self._send_hello_and_snapshot()
            return True
        except (OSError, ValueError) as e:
            self._ser = None
            self.error = f"no adapter at {self.port}" if not os.path.exists(self.port) else f"port {self.port}: {e}"
            return False

    def _close(self):
        try:
            if self._ser: self._ser.close()
        except Exception: pass
        self._ser = None

    def send(self, obj):
        """Serialise and write one line. Never raises; a write failure drops the port."""
        if self._ser is None: return
        line = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8") + b"\n"
        if len(line) > MAX_LINE:
            log.warning("TFT message %s too long (%d B), dropped", obj.get("t"), len(line)); return
        with self._wlock:
            try:
                self._ser.write(line)
            except Exception as e:  # noqa: BLE001 - serial raises a zoo of types
                log.warning("TFT write failed: %s", e); self.error = f"write failed: {e}"; self._close()

    # ------------------------------------------------------------------ messages
    def m_hello(self):
        from . import __version__
        c = self.cfg
        return {"t": "hello", "who": "envlogger", "ver": __version__, "proto": PROTO, "screens": SCREENS,
                "gps": bool(self.d.cfg["gps"]["enabled"]),
                "power": {"idle_dim_s": int(c.get("idle_dim_s", 300)), "sleep_s": int(c.get("sleep_s", 60)),
                          "sleep_backlight_pct": int(c.get("sleep_backlight_pct", 0)), "lock_off_s": int(c.get("lock_off_s", 10)),
                          "wake_on_fault": bool(c.get("wake_on_fault", True))}}

    def m_status(self):
        d = self.d; now = datetime.now(timezone.utc); st = d.state
        tsrc = d.timemon.status()["source"]
        active = d.faults.active()
        worst = active[0]["class"] if active else None
        ticker = "  ".join(f"{f['code']} {f['text']}" for f in active if f["class"] != "FAULT")
        blocking = [f for f in active if f["class"] == "FAULT"]
        m = {"t": "status", "state": st, "utc": now.strftime("%H:%M:%S"), "date": now.strftime("%Y-%m-%d"),
             "tsrc": tsrc, "session": None, "elapsed": None, "imu": 0, "env": 0, "peak_g": None,
             "ready": not blocking and st in ("READY", "ERROR", "SAFE_REMOVE"),
             "reason": f"{blocking[0]['code']} {blocking[0]['text']}" if blocking else None,
             "worst": worst, "nfaults": len(active), "ticker": ticker, "locked": d.panel_locked()}
        if st == "LOGGING" and d.session is not None:
            rc = d.session.row_counts(); el = int(time.time() - d.session.meta["start_unix_ns"] / 1e9)
            peak = getattr(d, "last_peak_g", None)
            m.update({"session": d.session.dir.rsplit("/", 1)[-1], "elapsed": f"{el // 3600:02d}:{el % 3600 // 60:02d}:{el % 60:02d}",
                      "imu": rc.get("imu", 0), "env": rc.get("env", 0), "peak_g": round(peak, 2) if peak else None,
                      "hint": "press STOP to end the session"})
        elif st == "STOPPING": m["hint"] = "saving - do not remove the stick"
        elif st == "SAFE_REMOVE": m["hint"] = "stick unmounted - insert to continue"
        elif st == "SHUTDOWN": m["hint"] = "wait 20 s before removing power"
        elif st == "INIT": m["hint"] = "starting - checking sensors"
        elif blocking: m["hint"] = HINTS[blocking[0]["code"][1]]
        else: m["hint"] = "press START (or the button) to log"
        return m

    def m_time(self):
        d = self.d; st = d.timemon.status(); tr = st.get("tracking", {})
        utc = datetime.now(timezone.utc); loc = datetime.now().astimezone()
        pps = d.gps.pps() if d.cfg["gps"]["enabled"] else {"present": False, "pulsing": False}
        off = tr.get("offset_s")
        offs = "—" if off is None else (f"{off * 1e6:+.0f} µs" if abs(off) < 1 else f"{off:+.2f} s")
        return {"t": "time", "utc": utc.strftime("%H:%M:%S"), "local": loc.strftime("%H:%M:%S %Z"),
                "date": utc.strftime("%Y-%m-%d"), "src": st["source"], "offset": offs,
                "rtc": "present" if st.get("rtc_device") else "absent",
                "pps": "pulsing" if pps.get("pulsing") else ("present" if pps.get("present") else "absent"),
                "gps_synced": bool(st.get("gps_synced"))}

    def m_gps(self):
        d = self.d
        if not d.cfg["gps"]["enabled"]: return {"t": "gps", "fix": "not fitted"}
        g = d.gps.detail(); spd = g.get("speed_mps")
        return {"t": "gps", "fix": g["fix"], "used": g["sats_used"], "seen": g["sats_seen"],
                "hdop": _fmt(g["hdop"], ".1f"), "qual": g["fix_quality"] or "",
                "lat": _fmt(g.get("lat"), ".5f"), "lon": _fmt(g.get("lon"), ".5f"), "alt": _fmt(g.get("alt_m"), ".0f", " m"),
                "spd": "—" if spd is None else f"{spd * 1.94384:.1f} kn", "trk": _fmt(g.get("track_deg"), ".0f", "°"),
                "sbas": g["status_code"] == 2, "gpsd": bool(d.gps.connected)}

    def m_sky(self):
        d = self.d
        if not d.cfg["gps"]["enabled"]: return {"t": "sky", "sats": []}
        g = d.gps.detail()
        order = {"GPS": 0, "Galileo": 1, "GLONASS": 2, "BeiDou": 3, "SBAS": 4, "QZSS": 5}
        sats = sorted(g["satellites"], key=lambda s: (order.get(s["constellation"], 9), -(s["snr"] or 0)))[:32]
        rows = [[GNSS_INITIAL.get(s["constellation"], "?"), s.get("svid") or s.get("prn"), s["az"], s["el"],
                 int(s["snr"] or 0), 1 if s["used"] else 0] for s in sats]
        return {"t": "sky", "used": g["sats_used"], "seen": g["sats_seen"], "fix": g["fix"], "sats": rows}

    def m_env(self):
        e = self.d.sample_env()
        probes = [f"{v:.2f} °C" for k, v in e.items() if k.startswith("ds18b20_") and v is not None]
        return {"t": "env", "air": _fmt(e.get("dht22_temp_c"), ".1f", " °C") if e.get("dht22_temp_c") is not None else None,
                "rh": _fmt(e.get("dht22_rh_pct"), ".0f", " %") if e.get("dht22_rh_pct") is not None else None,
                "probes": probes, "imu": _fmt(e.get("imu_temp_c"), ".1f", " °C") if e.get("imu_temp_c") is not None else None}

    def m_motion(self):
        m = self.d.sample_motion()
        if not m: return {"t": "motion", "peak": None}
        return {"t": "motion", "peak": f"{m['peak']:.2f} g", "rms": f"{m['rms']:.3f} g",
                "ax": f"{m['ax']:+.2f}", "ay": f"{m['ay']:+.2f}", "az": f"{m['az']:+.2f}", "gyro": f"{m['gyro']:.0f} dps",
                "shock": f"{m['shock_g']:.1f} g, {m['shock_age']}" if m.get("shock_g") else None}

    def m_usb(self):
        u = self.d.usb_status()
        if not u["mounted"]: return {"t": "usb", "mounted": False, "pct": 0}
        return {"t": "usb", "mounted": True, "pct": round(u["percent"], 1), "total": f"{u['total_gb']:.1f} GB",
                "used": f"{u['used_gb']:.1f} GB", "free": f"{u['free_gb']:.1f} GB",
                "left": f"~{u['hours_left']:.0f} h left" if u["hours_left"] is not None else None,
                "session": f"{u['session_mb']:.0f} MB" if self.d.session is not None else None}

    def m_faults(self):
        act = self.d.faults.active()
        rows = [[f["code"], f["class"], f["text"], HINTS[f["code"][1]] if f["class"] == "FAULT" else ""] for f in act]
        return {"t": "faults", "blocking": bool(self.d.faults.blocking()), "list": rows}

    def m_system(self):
        from . import __version__
        from .main import cpu_temp_c, throttled_hex
        d = self.d
        try:
            with open("/proc/uptime") as f: up = int(float(f.read().split()[0]))
        except OSError: up = 0
        try: st = os.statvfs("/"); sdfree = st.f_bavail * st.f_frsize / 1e9
        except OSError: sdfree = 0.0
        web = os.path.exists(os.path.join(os.path.dirname(d.cfg["control"]["socket"]), "web.sock"))
        return {"t": "system", "ver": __version__, "ip": self._ip(), "up": f"{up // 3600}h{up % 3600 // 60:02d}",
                "cpu": f"{cpu_temp_c() or chr(8212)} °C", "throttled": throttled_hex() or "—", "sd_free": f"{sdfree:.1f} GB",
                "web": web, "gpsd": bool(d.gps.connected), "state": d.state, "host": os.uname().nodename,
                "tft_fw": self.remote.get("fw"), "tft_proto": self.remote.get("proto")}

    @staticmethod
    def _ip():
        try:
            out = subprocess.run(["ip", "-4", "-o", "addr", "show", "scope", "global"], capture_output=True, text=True, timeout=2).stdout
            return out.split()[3].split("/")[0] if out else "no IP"
        except (OSError, IndexError, subprocess.TimeoutExpired): return "?"

    def push_status(self):
        """Send `status` now, bypassing the schedule (lock change, state change)."""
        if self._ser is not None: self.send(self.m_status()); self._next["status"] = time.monotonic() + PERIODS["status"]

    def _send_hello_and_snapshot(self):
        self.send(self.m_hello())
        for k in PERIODS: self._next[k] = 0.0          # everything goes out on the next tick
        self._last_faults = self._last_usb = None

    # ------------------------------------------------------------------ inbound
    def _on_message(self, msg):
        t = msg.get("t")
        if t == "ping": self.send({"t": "pong"})
        elif t == "hello":
            self.remote = {"fw": str(msg.get("fw", "?"))[:32], "hw": str(msg.get("hw", "?"))[:32], "proto": msg.get("proto")}
            log.info("TFT hello: %s", self.remote)
            if self.remote.get("proto") != PROTO: log.warning("TFT proto %s != ours %s", self.remote.get("proto"), PROTO)
            self._send_hello_and_snapshot()
        elif t == "screen": self.screen = str(msg.get("name", ""))[:16]
        elif t == "power":
            low = msg.get("mode") == "low"
            if low != self.low_power:
                self.low_power = low; log.info("TFT power mode %s", "low" if low else "full")
                if not low: self._send_hello_and_snapshot()      # waking panel gets everything fresh
        elif t == "cmd": self._command(msg)
        # unknown types are ignored by contract

    def _command(self, msg):
        cid = msg.get("id"); cmd = msg.get("cmd"); d = self.d
        if d.panel_locked():
            d.audit.record("tft", "cmd_refused", {"cmd": str(cmd)[:16], "reason": "panel locked"})
            self.send({"t": "ack", "id": cid, "ok": False, "msg": "LOCKED - turn the key to operate"}); return
        try:
            if cmd == "start":
                r = d.start_logging("tft"); ok = d.state == "LOGGING"
            elif cmd == "stop":
                r = d.stop_logging("tft"); ok = d.state != "LOGGING"
            elif cmd == "shutdown":
                threading.Thread(target=d.request_shutdown, args=("tft",), daemon=True).start(); r, ok = "shutting down", True
            else:
                r, ok = "unknown command", False
        except Exception as e:  # noqa: BLE001
            r, ok = f"{type(e).__name__}: {e}", False
        self.send({"t": "ack", "id": cid, "ok": ok, "msg": str(r)[:120]})
        self._next["status"] = 0.0                        # reflect the new state at once

    def _read(self):
        try:
            data = self._ser.read(256)
        except Exception as e:  # noqa: BLE001
            log.warning("TFT read failed: %s", e); self.error = f"read failed: {e}"; self._close(); return
        if not data: return
        self._rxbuf += data
        while b"\n" in self._rxbuf:
            line, self._rxbuf = self._rxbuf.split(b"\n", 1)
            if not line.strip(): continue
            if len(line) > MAX_LINE: log.warning("TFT line too long, dropped"); continue
            try: msg = json.loads(line.decode("utf-8", "replace"))
            except ValueError: log.debug("TFT bad JSON: %r", line[:60]); continue
            if isinstance(msg, dict):
                self.last_rx = time.monotonic(); self._on_message(msg)
        if len(self._rxbuf) > MAX_LINE: self._rxbuf = b""

    # ------------------------------------------------------------------ main loop
    def _tick(self):
        now = time.monotonic()
        for k, period in PERIODS.items():
            if self.low_power:
                # asleep: only a 0.2 Hz status heartbeat (keeps the panel's link watchdog quiet and
                # its clock/state current for the instant it wakes); faults still push on change below
                if k != "status": continue
                period = 5.0
            if now < self._next[k]: continue
            self._next[k] = now + period
            if k == "faults":
                m = self.m_faults(); self.send(m); self._last_faults = m["list"]
            elif k == "usb":
                m = self.m_usb(); self.send(m); self._last_usb = m["mounted"]
            else:
                self.send(getattr(self, "m_" + k)())
        # on-change pushes between the slow periods (matter most while the panel is asleep)
        if self.d.state != self._last_state:
            self._last_state = self.d.state; self.push_status()
        fl = self.m_faults()["list"]
        if fl != self._last_faults: self.send(self.m_faults()); self._last_faults = fl; self._next["faults"] = now + PERIODS["faults"]
        mounted = self.d.usb_status()["mounted"]
        if mounted != self._last_usb: self.send(self.m_usb()); self._last_usb = mounted; self._next["usb"] = now + PERIODS["usb"]

    def run(self):
        next_open = 0.0
        while not self._quit.is_set():
            if self._ser is None:
                if time.monotonic() >= next_open:
                    next_open = time.monotonic() + REOPEN_S
                    self._open()
                self._quit.wait(0.5); continue
            try:
                self._read()
                if self._ser is None: continue
                self._tick()
                if self.last_rx and time.monotonic() - self.last_rx > LINK_TIMEOUT_S:
                    if self.error is None: log.warning("TFT silent for %.0f s", LINK_TIMEOUT_S)
                    self.error = "TFT not responding (no ping)"
                elif self.last_rx: self.error = None
            except Exception as e:  # noqa: BLE001
                log.exception("TFT loop error"); self.error = f"{type(e).__name__}: {e}"; time.sleep(1)
            self._quit.wait(0.05)
        self._close()
