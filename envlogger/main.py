"""envlogger daemon: state machine, sensor threads, button/LED, control API.

States: INIT -> READY | ERROR -> LOGGING -> STOPPING -> READY ; any -> SHUTDOWN
"""
import logging, math, os, queue, signal, socket, subprocess, sys, threading, time

from . import __version__, config as cfgmod, priv, storage, timesync, ubx, faults
from .audit import Audit
from .button import ControlButton
from .control import ControlServer
from .led import StatusLED
from .sensors.gps import GPSClient

log = logging.getLogger("envlogger")

def utc_iso(ns=None):
    ns = time.time_ns() if ns is None else ns
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ns // 1_000_000_000)) + f".{ns % 1_000_000_000:09d}Z"

def cpu_temp_c():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f: return int(f.read()) / 1000.0
    except (OSError, ValueError): return ""

def throttled_hex():
    """Firmware throttle flags as hex (0x0 = fine; bit0 under-voltage now, bit16 since boot, etc.).
    Falls back to the rpi_volt hwmon under-voltage alarm ("uv_alarm=0/1") if the firmware file is
    not readable by the service user."""
    import glob
    # NB: never use a recursive glob under /sys - its symlink loops make that hang forever.
    for p in ("/sys/devices/platform/soc/soc:firmware/get_throttled",
              "/sys/devices/platform/firmware/get_throttled",
              "/sys/devices/platform/soc/firmware/get_throttled"):
        try:
            with open(p) as f: v = f.read().strip()
            return v if v.startswith("0x") else "0x" + v
        except OSError: pass
    for n in glob.glob("/sys/class/hwmon/hwmon*/name"):
        try:
            with open(n) as f:
                if f.read().strip() != "rpi_volt": continue
            with open(n.replace("name", "in0_lcrit_alarm")) as f: return "uv_alarm=" + f.read().strip()
        except OSError: pass
    try:
        out = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=2).stdout
        return out.strip().split("=")[-1] if "=" in out else ""
    except (OSError, subprocess.TimeoutExpired): return ""

class Daemon:
    def __init__(self):
        self.cfg = cfgmod.load()
        self.state = "INIT"
        self.error = None
        self.session = None
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.audit = Audit(self.cfg["control"]["audit_log"])
        self.faults = faults.FaultRegistry(on_change=self._fault_changed)
        self.timemon = timesync.TimeMonitor()
        g = self.cfg["gpio"]
        self.led = StatusLED(g["led_red"], g["led_yellow"], g["led_green"], g["led_blue"], g["led_active_high"]); self.led.start()
        self.button = ControlButton(g["button"], self.toggle_logging, self.request_shutdown, g["hold_time_s"])
        self.keylock = None
        lk = self.cfg.get("lockout", {})
        if lk.get("enabled"):
            from .lockout import PanelLock
            self.keylock = PanelLock(lk["gpio"], lk.get("closed_is_locked", True), self._lock_changed)
            self.faults.set("E57", self.keylock.locked)
        self.gps = GPSClient(self.cfg["gps"]["gpsd_host"], self.cfg["gps"]["gpsd_port"])
        if self.cfg["gps"]["enabled"]: self.gps.start()
        self.bus = None
        self.sensors = {}
        self.sensor_errors = {}
        self.threads = []
        self.control = ControlServer(self.cfg["control"]["socket"], self.dispatch)
        self.display = None
        if self.cfg.get("display", {}).get("enabled"):
            from .tft import TFTLink
            self.display = TFTLink(self.cfg["display"], self); self.display.start()
        self.last_env, self._last_env_t = {}, 0.0
        self.last_motion = {}
        self.last_shock = None
        self._session_size_samples = []
        gpio_err = self.led.error or self.button.error or (self.keylock.error if self.keylock else None)
        self.faults.set("E54", bool(gpio_err), gpio_err or "")
        self.audit.record("daemon", "start", {"version": __version__, "host": socket.gethostname()})

    # ---------------- sensors ----------------
    def open_sensors(self):
        """(Re)initialise I2C/1-Wire sensors. Returns list of failures."""
        from smbus2 import SMBus
        from .sensors.ds18b20 import DS18B20
        from .sensors.dht22 import DHT22
        from .sensors.env3 import SHT30, QMP6988
        from .sensors.mpu6886 import MPU6886
        fails = []
        if self.bus is None:
            try: self.bus = SMBus(1)
            except OSError as e: return [f"i2c bus: {e}"]
        c = self.cfg
        try:
            self.sensors["ds18b20"] = DS18B20(c["env"]["ds18b20_resolution_bits"])
            if not self.sensors["ds18b20"].devices: fails.append("ds18b20: no probes found on 1-Wire bus")
        except Exception as e: fails.append(f"ds18b20: {e}")
        if c["dht22"]["enabled"]:
            try: self.sensors["dht22"] = DHT22()
            except Exception as e: fails.append(f"dht22: {e}")
        if c["env3"]["enabled"]:
            try:
                self.sensors["sht30"] = SHT30(self.bus, c["env3"]["sht30_address"])
                self.sensors["sht30"].heater(c["env3"]["sht30_heater"])
            except Exception as e: fails.append(f"sht30: {e}")
            try: self.sensors["qmp6988"] = QMP6988(self.bus, c["env3"]["qmp6988_address"])
            except Exception as e: fails.append(f"qmp6988: {e}")
        if c["imu"]["enabled"]:
            try:
                self.sensors["imu"] = MPU6886(self.bus, c["imu"]["address"], c["imu"]["rate_hz"],
                                              c["imu"]["accel_range_g"], c["imu"]["gyro_range_dps"],
                                              c["imu"].get("scale_correction", 1.0))
            except Exception as e: fails.append(f"imu: {e}")
        self._map_sensor_faults(fails)
        return fails

    def _map_sensor_faults(self, fails):
        f = " | ".join(fails)
        self.faults.set("E20", "i2c bus" in f, f if "i2c bus" in f else "")
        self.faults.set("E21", self.cfg["imu"]["enabled"] and "imu" in f and "i2c bus" not in f, f)
        self.faults.set("E24", "ds18b20" in f)
        self.faults.set("E25", self.cfg["dht22"]["enabled"] and "dht22" in f)

    # ---------------- state helpers ----------------
    def set_state(self, state, error=None):
        with self.lock:
            self.state, self.error = state, error
        self.update_led()
        log.info("state=%s %s", state, error or "")

    def time_ok(self):
        src = self.timemon.status()["source"]
        return src.startswith("GPS") or src == "BROWSER-SET"

    def update_led(self):
        s = self.state
        if s == "READY": self.led.set("ready" if self.time_ok() else "ready_nofix")
        elif s == "LOGGING": self.led.set("logging" if self.time_ok() else "logging_nofix")
        elif s == "STOPPING": self.led.set("stopping")
        elif s == "SAFE_REMOVE": self.led.set("safe_remove")
        elif s == "SHUTDOWN": self.led.set("shutdown")
        elif s == "ERROR": self.led.set(self.error_code or "err_internal")
        else: self.led.set("boot")

    @property
    def error_code(self):
        w = self.faults.worst()
        return "fault" if (w and w["class"] == faults.FAULT) else "err_internal"

    def _fault_changed(self, action, code, detail):
        text = faults.FAULTS[code][0]
        log.warning("fault %s %s %s %s", action, code, text, detail)
        if self.session is not None:
            try: self.session.event(f"fault {action}: {code} {text} {detail}".rstrip())
            except Exception: pass
        if faults.FAULTS[code][1] != faults.INFO:
            self.audit.record("daemon", f"fault_{action}", {"code": code, "text": text, "detail": detail[:200]})

    def usb_status(self):
        mp = self.cfg["storage"]["mount_point"]
        if not storage.usb_mounted(mp):
            return {"mounted": False, "percent": 0.0, "total_gb": 0, "used_gb": 0, "free_gb": 0, "hours_left": None, "session_mb": 0}
        try: st = os.statvfs(mp)
        except OSError: return {"mounted": False, "percent": 0.0, "total_gb": 0, "used_gb": 0, "free_gb": 0, "hours_left": None, "session_mb": 0}
        total = st.f_blocks * st.f_frsize; free = st.f_bavail * st.f_frsize; used = total - free
        # write rate: measured from session growth when logging > 60 s, else estimated from the IMU rate
        rate_bph = None; session_mb = 0.0
        if self.session is not None:
            try: session_mb = sum(os.path.getsize(os.path.join(self.session.dir, f)) for f in os.listdir(self.session.dir)) / 1e6
            except OSError: pass
            samples = self._session_size_samples
            if len(samples) >= 2 and samples[-1][0] - samples[0][0] > 60:
                rate_bph = (samples[-1][1] - samples[0][1]) / (samples[-1][0] - samples[0][0]) * 3600
        if not rate_bph:
            rate_bph = self.cfg["imu"]["rate_hz"] * 95 * 3600 + 400 * 3600
        return {"mounted": True, "percent": 100.0 * used / total if total else 0.0, "total_gb": total / 1e9,
                "used_gb": used / 1e9, "free_gb": free / 1e9, "hours_left": free / rate_bph if rate_bph else None,
                "session_mb": session_mb}

    def sample_env(self):
        """Latest environmental readings. While logging these come from env_loop; when idle the
        display may trigger a read at most every 5 s (sysfs sensors + one IMU temperature read)."""
        if self.state == "LOGGING" or time.monotonic() - self._last_env_t < 5.0:
            return self.last_env
        with self.lock:
            sn = self.sensors; out = {}
            try:
                if "dht22" in sn: t, rh = sn["dht22"].read(); out["dht22_temp_c"], out["dht22_rh_pct"] = t, rh
            except Exception: out["dht22_temp_c"] = out["dht22_rh_pct"] = None
            try:
                if "ds18b20" in sn:
                    for k, v in sn["ds18b20"].read_all().items(): out[f"ds18b20_{k}"] = v
            except Exception: pass
            try:
                if "imu" in sn: out["imu_temp_c"] = sn["imu"].temperature_c()
            except Exception: out["imu_temp_c"] = None
            self.last_env, self._last_env_t = out, time.monotonic()
        return out

    def sample_motion(self):
        """Latest motion summary. While logging imu_loop maintains it; when idle, drain the FIFO
        and summarise the batch so the MOTION screen is live during mounting/alignment."""
        if self.state == "LOGGING": return self.last_motion
        imu = self.sensors.get("imu")
        if imu is None: return {}
        with self.lock:
            try:
                samples, _ = imu.read_fifo()
                if len(samples) > 1100 or not samples: imu.reset_fifo(); time.sleep(0.1); samples, _ = imu.read_fifo()
            except Exception: return self.last_motion
        if not samples: return self.last_motion
        n = len(samples)
        mags = [math.sqrt(a * a + b * b + c * c) for a, b, c, *_ in samples]
        m = {"peak": max(mags), "rms": math.sqrt(sum(x * x for x in mags) / n),
             "ax": sum(s[0] for s in samples) / n, "ay": sum(s[1] for s in samples) / n, "az": sum(s[2] for s in samples) / n,
             "gyro": math.sqrt(sum(s[3] ** 2 + s[4] ** 2 + s[5] ** 2 for s in samples) / n)}
        if self.last_shock: m.update(self._shock_fields())
        self.last_motion = m
        return m

    def _shock_fields(self):
        if not self.last_shock: return {}
        age = int(time.time() - self.last_shock[0])
        return {"shock_g": self.last_shock[1], "shock_age": f"{age} s ago" if age < 120 else f"{age // 60} min ago"}

    def readiness(self):
        """Evaluate storage faults; return None if ready to log, else a reason string."""
        mp = self.cfg["storage"]["mount_point"]
        mounted = storage.usb_mounted(mp)
        unlabelled = (not mounted) and any(os.path.exists(f"/sys/block/{d}") for d in ("sda", "sdb")) \
            and not os.path.exists("/dev/disk/by-label/ENVLOG")
        self.faults.set("E11", unlabelled, "USB drive present but no ENVLOG partition")
        self.faults.set("E10", not mounted and not unlabelled)
        full = mounted and storage.free_mb(mp) < self.cfg["storage"]["min_free_mb"]
        self.faults.set("E12", full)
        if mounted: self.faults.clear("E13")
        b = self.faults.blocking()
        return f"{b[0]['code']} {b[0]['text']}" if b else None

    # ---------------- logging control ----------------
    def panel_locked(self):
        return bool(self.keylock and self.keylock.locked)

    def _lock_changed(self, locked):
        self.faults.set("E57", locked)
        self.audit.record("key", "panel_locked" if locked else "panel_unlocked")
        if self.display is not None: self.display.push_status()      # panel must see UNLOCK at once, even asleep

    def toggle_logging(self):
        if self.panel_locked() and self.cfg.get("lockout", {}).get("lock_button"):
            self.audit.record("button", "press_ignored", {"reason": "panel locked"}); return
        with self.lock:
            if self.state == "LOGGING": self.stop_logging("button")
            elif self.state in ("READY", "ERROR", "SAFE_REMOVE"): self.start_logging("button")

    def start_logging(self, actor):
        with self.lock:
            if self.state == "LOGGING": return "already logging"
            self.cfg = cfgmod.load()
            reason = self.readiness()
            if reason:
                self.set_state("ERROR", reason); self.audit.record(actor, "start_logging", {"reason": reason}, "refused")
                return reason
            fails = self.open_sensors()
            self.sensor_errors = fails
            b = self.faults.blocking()
            if b:
                self.set_state("ERROR", f"{b[0]['code']} {b[0]['text']}")
                self.audit.record(actor, "start_logging", {"fails": fails, "faults": [x["code"] for x in b]}, "refused"); return self.error
            self.faults.clear("E22"); self.faults.clear("E23")
            ids = self.sensors["ds18b20"].devices if "ds18b20" in self.sensors else []
            env_cols = self.env_columns()
            meta = {"version": __version__, "hostname": socket.gethostname(), "sensor_warnings": fails,
                    "ds18b20_ids": ids, "env_columns": env_cols, "time_at_start": self.timemon.status(), "started_by": actor,
                    "time_profile": "gps" if self.cfg["gps"]["enabled"] else "sysclock",
                    "operator_note": "If time_profile is sysclock: apply the wall-clock time noted by the operator at the run button with tools/retime.py",
                    "position_logging": self.cfg["logging"]["position_logging"]}
            try:
                self.session = storage.Session(self.cfg["storage"]["mount_point"], self.cfg, meta, env_cols,
                                               self.cfg["logging"]["session_prefix"])
            except OSError as e:
                self.faults.raise_("E13", str(e)); self.set_state("ERROR", f"write failure creating session: {e}")
                self.audit.record(actor, "start_logging", {"error": str(e)}, "failed"); return self.error
            self.stop_event.clear()
            self.write_queue = queue.Queue()
            loops = [("writer", self.writer_loop), ("env", self.env_loop), ("gps", self.gps_loop),
                     ("health", self.health_loop), ("flush", self.flush_loop)]
            if "imu" in self.sensors: loops.insert(1, ("imu", self.imu_loop))
            self.threads = [threading.Thread(target=self._guarded(t, n), name=n, daemon=True) for n, t in loops]
            if self.cfg["gps"]["enabled"] and self.cfg["gps"].get("nmea_logging", False):
                self.threads.append(threading.Thread(target=self.nmea_loop, name="nmea", daemon=True))
            if self.cfg["gps"]["raw_ubx_logging"]:
                self.threads.append(threading.Thread(target=self.raw_loop, name="raw", daemon=True))
            for t in self.threads: t.start()
            self.set_state("LOGGING")
            self.audit.record(actor, "start_logging", {"session": os.path.basename(self.session.dir),
                                                       "position_logging": self.cfg["logging"]["position_logging"],
                                                       "sensor_warnings": fails})
            return os.path.basename(self.session.dir)

    def stop_logging(self, actor, unmount=True):
        with self.lock:
            if self.state != "LOGGING": return "not logging"
            self.set_state("STOPPING")
            self.stop_event.set()
        for t in self.threads:
            if t.name != "writer": t.join(timeout=5)
        self.write_queue.put(None)                      # sentinel: writer drains everything then exits
        for t in self.threads:
            if t.name == "writer": t.join(timeout=30)
        name = os.path.basename(self.session.dir)
        try:
            self.session.close({"time_at_stop": self.timemon.status(), "stopped_by": actor,
                                "row_counts": self.session.row_counts()})
        except OSError as e:
            self.set_state("ERROR", f"write failure closing session: {e}")
            self.audit.record(actor, "stop_logging", {"session": name, "error": str(e)}, "failed"); return self.error
        finally:
            self.session = None
        self.audit.record(actor, "stop_logging", {"session": name})
        if unmount:
            rc, out = priv.run("usb_unmount")
            self.audit.record(actor, "usb_unmount", {"rc": rc, "out": out[-200:]}, "ok" if rc == 0 else "failed")
            self.faults.set("E14", rc != 0, out[-120:])
            self.set_state("SAFE_REMOVE" if rc == 0 else "READY")
        else:
            self.set_state("READY")
        return name

    def request_shutdown(self, actor="button"):
        self.audit.record(actor, "shutdown_requested")
        if self.state == "LOGGING": self.stop_logging(actor)
        self.set_state("SHUTDOWN")
        priv.run("poweroff")

    # ---------------- sensor loops ----------------
    def _ts(self):
        return time.time_ns(), time.monotonic_ns()

    def _guarded(self, fn, name):
        def run():
            try: fn()
            except Exception as e:  # noqa: BLE001
                log.exception("thread %s crashed", name)
                self.faults.raise_("E53", f"{name}: {type(e).__name__}: {e}")
                self.set_state("ERROR", f"E53 INTERNAL ERROR ({name})"); self.stop_event.set()
        return run

    def writer_loop(self):
        """The only thread that touches the IMU files. The IMU thread never waits on the disk, so a
        stalling USB stick (periodic internal housekeeping is normal) cannot cause FIFO overflow."""
        q = self.write_queue
        while True:
            try:
                item = q.get(timeout=0.5)
            except queue.Empty:
                if self.stop_event.is_set(): return
                continue
            if item is None: return
            name, rows = item
            try:
                self.session.write_many(name, rows)
            except OSError as e:
                self.faults.raise_("E13", str(e)); self.set_state("ERROR", f"write failure: {e}"); self.stop_event.set(); return

    def imu_loop(self):
        imu, c = self.sensors["imu"], self.cfg["imu"]
        period_ns = int(1e9 / c["rate_hz"])
        # never let the poll interval exceed a third of the FIFO's capacity in time
        poll = min(c["poll_interval_ms"] / 1000.0, imu.seconds_of_fifo() / 3.0)
        mean_g, sd_g, nchk = imu.rest_check()
        self.session.event(f"imu rest check: |a| mean {mean_g:.3f} g sd {sd_g:.3f} g over {nchk} samples "
                           f"({'OK' if 0.9 < mean_g < 1.1 and sd_g < 0.1 else 'SUSPECT - unit moving, or frame/scale error'})")
        self.session.meta["imu_rest_check"] = {"mean_g": mean_g, "sd_g": sd_g, "n": nchk}
        self.faults.set("E22", not (0.9 < mean_g < 1.1 and sd_g < 0.1), f"mean {mean_g:.3f} g sd {sd_g:.3f}")
        thr, debounce_ns = c["shock_threshold_g"], c["shock_debounce_ms"] * 1_000_000
        imu.reset_fifo()
        sums = [0.0] * 6; peaks = [0.0] * 3; amag_peak = 0.0; n = 0; overflow_flag = 0
        from collections import deque
        w20 = max(1, round(c["rate_hz"] * 0.020)); w100 = max(1, round(c["rate_hz"] * 0.100))
        wshock = max(1, round(c["rate_hz"] * c.get("shock_window_ms", 20) / 1000.0))
        buf20, buf100, bufs = deque(maxlen=w20), deque(maxlen=w100), deque(maxlen=wshock)
        s20 = s100 = ss = 0.0; peak20 = peak100 = 0.0
        last_summary = time.monotonic()
        shock = None   # dict while an event is open
        overflows = 0; last_ov_report = time.monotonic()
        while not self.stop_event.is_set():
            time.sleep(poll)
            try:
                samples, overflow = imu.read_fifo()
            except OSError as e:
                self.session.event(f"imu read error: {e}"); continue
            if overflow:
                overflow_flag = 1; overflows += 1
                if overflows == 1: self.session.event("imu FIFO overflow - samples lost (further overflows are counted per minute)")
                self.faults.raise_("E23")
            if not samples: continue
            now_ns, mono_ns = self._ts()
            k = len(samples)
            rows = []
            for i, (ax, ay, az, gx, gy, gz, _t) in enumerate(samples):
                off = (k - 1 - i) * period_ns
                u, m = now_ns - off, mono_ns - off
                rows.append((u, m, f"{ax:.5f}", f"{ay:.5f}", f"{az:.5f}", f"{gx:.3f}", f"{gy:.3f}", f"{gz:.3f}"))
                for j, v in enumerate((ax, ay, az, gx, gy, gz)): sums[j] += v * v
                for j, v in enumerate((ax, ay, az)): peaks[j] = max(peaks[j], abs(v))
                amag = math.sqrt(ax * ax + ay * ay + az * az)
                amag_peak = max(amag_peak, amag)
                # running means over 20 ms / 100 ms / the shock window
                if len(buf20) == w20: s20 -= buf20[0]
                buf20.append(amag); s20 += amag; peak20 = max(peak20, s20 / len(buf20))
                if len(buf100) == w100: s100 -= buf100[0]
                buf100.append(amag); s100 += amag; peak100 = max(peak100, s100 / len(buf100))
                if len(bufs) == wshock: ss -= bufs[0]
                bufs.append(amag); ss += amag; amag_w = ss / len(bufs)
                # shock detection on the windowed magnitude
                if amag_w >= thr:
                    if shock is None:
                        shock = {"start": u, "last": u, "peak": amag_w, "vec": (ax, ay, az)}
                    else:
                        shock["last"] = u
                        if amag_w > shock["peak"]: shock["peak"], shock["vec"] = amag_w, (ax, ay, az)
                elif shock is not None and u - shock["last"] > debounce_ns:
                    self.write_queue.put(("shocks", [(utc_iso(shock["start"]), shock["start"], shock["last"],
                                                     (shock["last"] - shock["start"]) / 1e6, f"{shock['peak']:.3f}",
                                                     *(f"{v:.3f}" for v in shock["vec"]))]))
                    self.session.event(f"shock {shock['peak']:.2f} g")
                    self.last_shock = (time.time(), shock["peak"])
                    shock = None
            n += k
            self.write_queue.put(("imu", rows))
            if time.monotonic() - last_ov_report >= 60 and overflows:
                self.session.event(f"imu FIFO overflows in last minute: {overflows}"); overflows = 0; last_ov_report = time.monotonic()
            if time.monotonic() - last_summary >= c["summary_interval_s"] and n:
                ts = self.timemon.status()["source"]
                rms = [math.sqrt(s / n) for s in sums]
                self.last_peak_g = peak20
                self.last_motion = {"peak": peak20, "rms": math.sqrt(sum(rms[i] ** 2 for i in range(3))),
                                    "ax": rms[0], "ay": rms[1], "az": rms[2], "gyro": math.sqrt(sum(rms[i] ** 2 for i in range(3, 6))), **self._shock_fields()}
                self.write_queue.put(("imu_summary", [(utc_iso(now_ns), now_ns, ts, n, *(f"{v:.5f}" for v in rms[:3]),
                                                      *(f"{v:.4f}" for v in peaks), f"{amag_peak:.4f}", f"{peak20:.4f}", f"{peak100:.4f}",
                                                      *(f"{v:.3f}" for v in rms[3:]), overflow_flag)]))
                sums = [0.0] * 6; peaks = [0.0] * 3; amag_peak = 0.0; n = 0; overflow_flag = 0; peak20 = peak100 = 0.0
                last_summary = time.monotonic()

    def env_columns(self):
        cols = []
        if "dht22" in self.sensors: cols += ["dht22_temp_c", "dht22_rh_pct"]
        if "sht30" in self.sensors: cols += ["sht30_temp_c", "sht30_rh_pct"]
        if "qmp6988" in self.sensors: cols += ["qmp_pressure_pa", "qmp_temp_c", "baro_alt_m"]
        if "imu" in self.sensors: cols += ["imu_temp_c"]
        if "ds18b20" in self.sensors: cols += [f"ds18b20_{i}" for i in self.sensors["ds18b20"].devices]
        return cols

    def env_loop(self):
        c = self.cfg["env"]
        sn = self.sensors
        if "qmp6988" in sn:
            from .sensors.env3 import altitude_m
        fmt = lambda v, d=3: "" if v in ("", None) else f"{v:.{d}f}"
        while not self.stop_event.is_set():
            t0 = time.monotonic()
            now_ns, mono_ns = self._ts()
            row = [utc_iso(now_ns), now_ns, mono_ns, self.timemon.status()["source"]]
            def safe(fn, n):
                try: return fn()
                except Exception as e:  # noqa: BLE001
                    self.session.event(f"env read error: {e}"); return ("",) * n if n > 1 else ""
            if "dht22" in sn:
                t, rh = safe(sn["dht22"].read, 2); row += [fmt(t, 1), fmt(rh, 1)]
            if "sht30" in sn:
                t, rh = safe(sn["sht30"].read, 2); row += [fmt(t, 2), fmt(rh, 2)]
            if "qmp6988" in sn:
                p, qt = safe(sn["qmp6988"].read, 2); row += [fmt(p, 1), fmt(qt, 2), fmt(altitude_m(p), 1) if p != "" else ""]
            if "imu" in sn:
                row += [fmt(safe(sn["imu"].temperature_c, 1), 2)]
            if "ds18b20" in sn:
                temps = sn["ds18b20"].read_all()     # blocks ~750 ms
                row += [fmt(temps[k], 4) for k in sn["ds18b20"].devices]
            try: self.session.write("env", row)
            except OSError as e:
                self.faults.raise_("E13", str(e)); self.set_state("ERROR", f"write failure: {e}"); self.stop_event.set(); return
            cols = self.env_columns()
            vals = row[4:]
            self.last_env = {k: (float(v) if v not in ("", None) else None) for k, v in zip(cols, vals)}
            self.stop_event.wait(max(0.0, c["interval_s"] - (time.monotonic() - t0)))

    def gps_loop(self):
        pos = self.cfg["logging"]["position_logging"]
        while not self.stop_event.is_set():
            now_ns, _ = self._ts()
            snap = self.gps.snapshot(include_position=pos)
            row = [utc_iso(now_ns), now_ns, self.timemon.status()["source"]] + [snap[k] for k in storage.HEADERS["gps.csv"][3:]]
            try: self.session.write("gps", row)
            except OSError as e:
                self.faults.raise_("E13", str(e)); self.set_state("ERROR", f"write failure: {e}"); self.stop_event.set(); return
            self.stop_event.wait(1.0)

    def evaluate_faults(self):
        """Time / GPS / system faults. Called from the idle loop and the health loop."""
        st = self.timemon.status(); src = st["source"]
        rtc_expected = self.cfg["gps"]["enabled"] or self.cfg.get("rtc", {}).get("enabled")
        self.faults.set("E30", src == "SYSCLOCK-UNSET")
        self.faults.set("E31", bool(rtc_expected) and not st["rtc_device"])
        thr = throttled_hex()
        try: tv = int(thr, 16) if thr.startswith("0x") else 0
        except ValueError: tv = 0
        self.faults.set("E50", bool(tv & 0x1) or thr == "uv_alarm=1", thr)
        self.faults.set("E51", bool(tv & 0xE), thr)
        try:
            stv = os.statvfs("/"); self.faults.set("E52", stv.f_bavail * stv.f_frsize < 200 * 1024 * 1024)
        except OSError: pass
        self.faults.set("E56", not os.path.exists(os.path.join(os.path.dirname(self.cfg["control"]["socket"]), "web.sock")))
        if self.display is not None: self.faults.set("E55", bool(self.display.error), self.display.error or "")
        if self.cfg["gps"]["enabled"]:
            g = self.gps
            self.faults.set("E40", not g.connected)
            self.faults.set("E41", g.connected and g.stale() and time.monotonic() > 120)
            mode = g.tpv.get("mode", 0)
            self.faults.set("E42", g.connected and not g.stale() and mode < 2)
            self.faults.set("E43", mode >= 2 and self.cfg["gps"]["sbas"] and g.tpv.get("status", 0) != 2)
            self.faults.set("E33", src == "GPS" and not g.pps().get("pulsing"))
            try:
                import json as _json
                with open(os.path.join(os.path.dirname(self.cfg["control"]["socket"]), "gpsconf.json")) as f: gc = _json.load(f)
                self.faults.set("E44", not gc.get("ok", True), gc.get("detail", ""))
            except (OSError, ValueError): pass
        if not hasattr(self, "_rtc_checked") and st["rtc_device"]:
            self._rtc_checked = True
            try:
                out = subprocess.run(["journalctl", "-b", "-k", "--no-pager", "-q"], capture_output=True, text=True, timeout=10).stdout
                bad = [l for l in out.splitlines() if "rtc" in l.lower() and any(k in l.lower() for k in ("invalid", "oscillator", "low"))]
                self.faults.set("E32", bool(bad), bad[0][-120:] if bad else "")
            except (OSError, subprocess.TimeoutExpired): pass

    def health_loop(self):
        self._session_size_samples = []
        while not self.stop_event.is_set():
            self.evaluate_faults()
            try:
                size = sum(os.path.getsize(os.path.join(self.session.dir, f)) for f in os.listdir(self.session.dir))
                self._session_size_samples = (self._session_size_samples + [(time.monotonic(), size)])[-30:]
            except OSError: pass
            now_ns, _ = self._ts()
            st = self.timemon.status(); tr = st.get("tracking", {})
            rc = self.session.row_counts()
            self.session.write("health", (utc_iso(now_ns), now_ns, st["source"], cpu_temp_c(), throttled_hex(),
                                          storage.free_mb(self.cfg["storage"]["mount_point"]),
                                          tr.get("offset_s", ""), tr.get("ref_id", ""), rc.get("imu", 0), rc.get("env", 0)))
            if storage.free_mb(self.cfg["storage"]["mount_point"]) < self.cfg["storage"]["min_free_mb"]:
                self.session.event("USB drive below minimum free space - stopping")
                threading.Thread(target=self.stop_logging, args=("auto:disk_full",), daemon=True).start(); return
            self.update_led()
            self.stop_event.wait(self.cfg["health"]["interval_s"])

    def flush_loop(self):
        while not self.stop_event.wait(self.cfg["logging"]["fsync_interval_s"]):
            try: self.session.flush()
            except OSError as e:
                self.faults.raise_("E13", str(e)); self.set_state("ERROR", f"write failure during flush: {e}"); self.stop_event.set(); return

    def nmea_loop(self):
        """Copy the NMEA sentence stream from gpsd into nmea.log, one sentence per line, prefixed
        with the system time (unix_ns) at which it arrived: '<unix_ns>\t$GPRMC,...'."""
        try:
            sock = socket.create_connection((self.cfg["gps"]["gpsd_host"], self.cfg["gps"]["gpsd_port"]), timeout=5)
            sock.sendall(b'?WATCH={"enable":true,"nmea":true};\n')
            sock.settimeout(1.0)
            buf = b""
            while not self.stop_event.is_set():
                try: data = sock.recv(4096)
                except socket.timeout: continue
                if not data: break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.strip()
                    if line.startswith(b"$") or line.startswith(b"!"):
                        self.session.write_text("nmea", f"{time.time_ns()}\t{line.decode('ascii', 'replace')}\n")
            sock.close()
        except OSError as e:
            self.session.event(f"nmea stream unavailable: {e}")

    def raw_loop(self):
        """Copy the raw receiver stream from gpsd (?WATCH raw) into raw_ubx.bin."""
        try:
            s = socket.create_connection((self.cfg["gps"]["gpsd_host"], self.cfg["gps"]["gpsd_port"]), timeout=5)
            s.sendall(b'?WATCH={"enable":true,"raw":2};\n')
            s.settimeout(1.0)
            while not self.stop_event.is_set():
                try: data = s.recv(4096)
                except socket.timeout: continue
                if not data: break
                self.session.write_raw(data)
            s.close()
        except OSError as e:
            self.session.event(f"raw stream unavailable: {e}")

    # ---------------- control API ----------------
    def status(self):
        mp = self.cfg["storage"]["mount_point"]
        return {"version": __version__, "state": self.state, "error": self.error,
                "session": os.path.basename(self.session.dir) if self.session else None,
                "row_counts": self.session.row_counts() if self.session else {},
                "usb_mounted": storage.usb_mounted(mp), "free_mb": storage.free_mb(mp),
                "time": self.timemon.status(), "gps": self.gps.snapshot(include_position=self.cfg["logging"]["position_logging"]),
                "gps_connected": self.gps.connected, "gps_enabled": self.cfg["gps"]["enabled"], "led_error": self.led.error, "button_error": self.button.error, "sensor_errors": self.sensor_errors,
                "settings": cfgmod.runtime_snapshot(self.cfg), "cpu_temp_c": cpu_temp_c(), "throttled": throttled_hex(),
                "faults": self.faults.active(), "usb": self.usb_status(),
                "panel_locked": self.panel_locked(), "lockout_error": self.keylock.error if self.keylock else None,
                "display": {"link_ok": self.display.error is None, "error": self.display.error, "port": self.display.port,
                            "tft": self.display.remote, "screen": self.display.screen} if self.display else None,
                "uptime_s": time.monotonic()}

    def dispatch(self, cmd, args, actor):
        if cmd == "status": return self.status()
        if cmd == "faults": return {"active": self.faults.active(), "table": {c: {"text": t, "class": k, "meaning": m} for c, (t, k, m) in faults.FAULTS.items()}}
        if cmd == "start": return self.start_logging(actor)
        if cmd == "stop": return self.stop_logging(actor)
        if cmd == "shutdown": threading.Thread(target=self.request_shutdown, args=(actor,), daemon=True).start(); return "shutting down"
        if cmd == "set_setting":
            if self.state == "LOGGING": raise RuntimeError("stop logging before changing settings")
            key, val = args["key"], args["value"]
            old = cfgmod.get(self.cfg, key)
            new = cfgmod.set_runtime(key, val)
            self.cfg = cfgmod.load()
            self.audit.record(actor, "set_setting", {"key": key, "old": old, "new": new})
            return {"key": key, "value": new}
        if cmd == "sessions": return storage.list_sessions(self.cfg["storage"]["mount_point"], self.cfg["logging"]["session_prefix"])
        if cmd == "sensor_check":
            if self.state == "LOGGING": raise RuntimeError("cannot probe sensors while logging")
            fails = self.open_sensors(); self.sensor_errors = fails
            found = {k: True for k in self.sensors}
            if "ds18b20" in self.sensors: found["ds18b20_ids"] = self.sensors["ds18b20"].devices
            self.audit.record(actor, "sensor_check", {"fails": fails})
            return {"found": found, "fails": fails}
        if cmd == "time_status":
            st = self.timemon.status()
            rc, rtc = priv.run("rtc_read")
            return {**st, "sources": timesync.chrony_sources(), "rtc": rtc if rc == 0 else f"unavailable ({rtc})"}
        if cmd == "time_action":
            action = args["action"]
            if action not in ("rtc_write", "chrony_makestep", "chrony_burst"): raise ValueError("unknown time action")
            rc, out = priv.run(action)
            self.audit.record(actor, "time_action", {"action": action, "rc": rc, "out": out[-300:]}, "ok" if rc == 0 else "failed")
            return {"rc": rc, "out": out}
        if cmd == "gps_action":
            if self.state == "LOGGING": raise RuntimeError("stop logging before reconfiguring the receiver")
            preset = args["preset"]
            rc, out = priv.ubxtool(preset)
            self.audit.record(actor, "gps_action", {"preset": preset, "rc": rc}, "ok" if rc == 0 else "failed")
            return {"rc": rc, "out": out}
        if cmd == "ubx_presets": return sorted(priv.UBX_PRESETS)
        if cmd == "gps_detail":
            d = self.gps.detail(); d["enabled"] = self.cfg["gps"]["enabled"]
            d["time"] = self.timemon.status(); d["rtc_present"] = timesync.rtc_present()
            d["desired"] = {k: cfgmod.get(self.cfg, f"gps.{k}") for k in ("constellations", "sbas", "sbas_service", "nav_rate_hz")}
            return d
        if cmd == "gps_receiver":
            if not self.cfg["gps"]["enabled"]: raise RuntimeError("gps profile disabled")
            return ubx.receiver_summary()
        if cmd == "gps_apply":
            if self.state == "LOGGING": raise RuntimeError("stop logging before reconfiguring the receiver")
            if not self.cfg["gps"]["enabled"]: raise RuntimeError("gps profile disabled")
            changes = {}
            for key in ("gps.constellations", "gps.sbas", "gps.sbas_service", "gps.nav_rate_hz"):
                short = key.split(".", 1)[1]
                if short in args:
                    changes[key] = cfgmod.set_runtime(key, args[short])
            self.cfg = cfgmod.load()
            ok, detail = ubx.apply(self.cfg["gps"], save=True)
            self.audit.record(actor, "receiver_config", {"changes": changes, **detail}, "ok" if ok else "failed")
            if not ok: raise RuntimeError("receiver did not accept/verify the configuration: " + detail["out"][-300:])
            return {"changes": changes, "readback": detail["readback"], "sbas": detail["sbas_readback"]}
        if cmd == "imu_calibrate":
            if self.state == "LOGGING": raise RuntimeError("stop logging before calibrating")
            if "imu" not in self.sensors: raise RuntimeError("IMU not initialised - probe sensors first")
            imu = self.sensors["imu"]
            raw_scale = self.cfg["imu"]["accel_range_g"] / 32768.0
            saved = imu.accel_scale; imu.accel_scale = raw_scale          # measure uncorrected
            try: mean_g, sd_g, n = imu.rest_check(1.0)
            finally: imu.accel_scale = saved
            if not (n >= 100 and 0.85 < mean_g < 1.2 and sd_g < 0.03):
                self.audit.record(actor, "imu_calibrate", {"mean_g": mean_g, "sd_g": sd_g, "n": n}, "refused")
                raise RuntimeError(f"unit must be still on a level surface (read {mean_g:.3f} g, sd {sd_g:.3f}, n={n})")
            corr = cfgmod.set_runtime("imu.scale_correction", round(1.0 / mean_g, 4))
            self.cfg = cfgmod.load(); imu.accel_scale = raw_scale * corr
            self.audit.record(actor, "imu_calibrate", {"mean_g": mean_g, "sd_g": sd_g, "n": n, "scale_correction": corr})
            return {"measured_g": round(mean_g, 4), "sd_g": round(sd_g, 4), "n": n, "scale_correction": corr}
        if cmd == "set_clock":
            if self.state == "LOGGING": raise RuntimeError("stop logging before setting the clock")
            if timesync.gps_synced():
                raise RuntimeError("GPS is disciplining the clock now (source %s); a manual setting would be overridden. "
                                   "Browser time is for when there is no GPS lock." % self.timemon.status()["source"])
            before = time.time()
            rc, out = priv.set_clock(args["epoch_s"])
            if rc == 0 and timesync.rtc_present():
                priv.run("rtc_write")              # keep the HAT's RTC in step so the setting survives a reboot
            if rc == 0:
                os.makedirs(os.path.dirname(timesync.CLOCK_SET_MARKER), exist_ok=True)
                with open(timesync.CLOCK_SET_MARKER, "w") as f: f.write(f"{int(args['epoch_s'])} {actor}\n")
                self.timemon._t = 0.0; self.update_led()
            self.audit.record(actor, "set_clock", {"epoch_s": int(args["epoch_s"]), "was": int(before),
                                                   "delta_s": round(int(args["epoch_s"]) - before, 1), "rc": rc},
                              "ok" if rc == 0 else "failed")
            return {"rc": rc, "out": out, "delta_s": round(int(args["epoch_s"]) - before, 1)}
        if cmd == "usb_eject":
            if self.state == "LOGGING": raise RuntimeError("stop logging first")
            rc, out = priv.run("usb_unmount")
            self.audit.record(actor, "usb_unmount", {"rc": rc}, "ok" if rc == 0 else "failed")
            if rc == 0: self.set_state("SAFE_REMOVE")
            return {"rc": rc, "out": out}
        raise ValueError(f"unknown command {cmd!r}")

    # ---------------- main loop ----------------
    def run(self):
        # 1-Wire enumeration and the DHT IIO device can appear 10-20 s after boot: retry rather
        # than reporting a stale failure.
        for attempt in range(12):
            fails = self.open_sensors(); self.sensor_errors = fails
            if not self.faults.blocking(): break          # warnings (e.g. DHT22 missing) don't hold up READY
            log.warning("sensor init attempt %d: %s", attempt + 1, fails)
            time.sleep(5)
        self.set_state("READY")
        self._last_reprobe = time.monotonic()
        if self.cfg["logging"]["auto_start_on_boot"]:
            # wait up to 60 s for the USB drive to be mounted by udev/systemd
            for _ in range(60):
                if storage.usb_mounted(self.cfg["storage"]["mount_point"]): break
                time.sleep(1)
            self.start_logging("auto:boot")
        while True:
            time.sleep(2)
            with self.lock:
                # While idle with a sensor missing, re-probe every 60 s so a reconnected sensor
                # (or one that enumerated late) clears the warning without a restart.
                if self.state in ("READY", "ERROR", "SAFE_REMOVE") and self.sensor_errors \
                        and time.monotonic() - self._last_reprobe > 60:
                    self.sensor_errors = self.open_sensors(); self._last_reprobe = time.monotonic()
                if self.state in ("READY", "ERROR", "SAFE_REMOVE"):
                    self.evaluate_faults()
                    reason = self.readiness()
                    if self.state == "SAFE_REMOVE" and storage.usb_mounted(self.cfg["storage"]["mount_point"]):
                        self.set_state("READY")          # a (new) drive was inserted
                    elif self.state != "SAFE_REMOVE":
                        if reason and self.state != "ERROR": self.set_state("ERROR", reason)
                        elif reason and self.state == "ERROR" and self.error != reason: self.set_state("ERROR", reason)
                        elif not reason and self.state == "ERROR": self.set_state("READY")
                        elif self.state == "READY": self.update_led()

def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    d = Daemon()
    def _term(*_):
        d.audit.record("daemon", "stop", {"signal": "SIGTERM", "state": d.state})
        if d.state == "LOGGING": d.stop_logging("daemon:sigterm", unmount=False)
        d.led.stop(); sys.exit(0)
    signal.signal(signal.SIGTERM, _term); signal.signal(signal.SIGINT, _term)
    d.run()

if __name__ == "__main__":
    main()
