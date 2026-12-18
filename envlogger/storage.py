"""Session storage on the removable USB drive.

Layout:  <mount>/SESSION_20260907_143012Z/
           meta.json          version, config snapshot, sensor ids, start/stop, time source
           env.csv            1 Hz: DHT22 T/RH, IMU die temp, DS18B20(s) [+ SHT30/QMP6988 if ENV III fitted]
           imu_000.csv ...    raw IMU at rate_hz, rotated every rotation_minutes
           imu_summary.csv    1 Hz: per-axis RMS & peak; |a| peak raw (2 ms), 20 ms- and 100 ms-averaged;
                              sample count; overflow flag. Use the averaged peaks for "felt" shocks.
           shocks.csv         one row per threshold crossing: start/end, duration, peak |a|
           gps.csv            1 Hz: fix, sats, DOP, GPS time; position only if enabled
           health.csv         CPU temp, throttle flags, free space, chrony offset
           events.log         human-readable start/stop/errors
           nmea.log           gps profile: raw NMEA sentences, '<unix_ns>\t$GxRMC,...' (voyage replay)
           raw_ubx.bin        optional raw receiver stream
           manifest.sha256    written at stop; sha256 of every file above
Every row carries: utc (ISO, ns), unix_ns, mono_ns, time_source.
"""
import csv, hashlib, json, os, shutil, threading, time

HEADERS = {
    "env.csv": ["utc", "unix_ns", "mono_ns", "time_source"],   # + sensor columns chosen at session start
    "imu.csv": ["unix_ns", "mono_ns", "ax_g", "ay_g", "az_g", "gx_dps", "gy_dps", "gz_dps"],
    "imu_summary.csv": ["utc", "unix_ns", "time_source", "n", "ax_rms", "ay_rms", "az_rms",
                        "ax_peak", "ay_peak", "az_peak", "amag_peak", "amag_peak_20ms", "amag_peak_100ms",
                        "gx_rms", "gy_rms", "gz_rms", "fifo_overflow"],
    "shocks.csv": ["utc_start", "unix_ns_start", "unix_ns_end", "duration_ms", "peak_g", "peak_ax", "peak_ay", "peak_az"],
    "gps.csv": ["utc", "unix_ns", "time_source", "fix", "gps_time", "sats_used", "sats_seen", "hdop", "pdop",
                "lat", "lon", "alt_m", "speed_mps", "track_deg", "eph_m", "epv_m", "fix_quality", "stale"],
    "health.csv": ["utc", "unix_ns", "time_source", "cpu_temp_c", "throttled_hex", "free_mb",
                   "chrony_offset_s", "chrony_ref", "imu_rows", "env_rows"],
}

def usb_mounted(mount_point):
    return os.path.ismount(mount_point)

def free_mb(path):
    try:
        st = os.statvfs(path)
        return st.f_bavail * st.f_frsize // (1024 * 1024)
    except OSError:
        return 0

def list_sessions(mount_point, prefix="SESSION"):
    if not usb_mounted(mount_point):
        return []
    out = []
    for name in sorted(os.listdir(mount_point), reverse=True):
        p = os.path.join(mount_point, name)
        if name.startswith(prefix) and os.path.isdir(p):
            meta = {}
            try:
                with open(os.path.join(p, "meta.json")) as f: meta = json.load(f)
            except (OSError, ValueError):
                pass
            size = sum(os.path.getsize(os.path.join(p, f)) for f in os.listdir(p) if os.path.isfile(os.path.join(p, f)))
            out.append({"name": name, "size_mb": round(size / 1e6, 1), "start": meta.get("start_utc", ""),
                        "stop": meta.get("stop_utc", ""), "complete": "manifest" in meta})
    return out

class _CSV:
    def __init__(self, path, header):
        new = not os.path.exists(path)
        self.f = open(path, "a", newline="", buffering=1 << 16)
        self.w = csv.writer(self.f)
        if new: self.w.writerow(header)
        self.rows = 0
    def write(self, row):
        self.w.writerow(row); self.rows += 1
    def flush(self):
        self.f.flush(); os.fsync(self.f.fileno())
    def close(self):
        self.flush(); self.f.close()

class Session:
    def __init__(self, mount_point, cfg, meta_extra, env_columns, prefix="SESSION"):
        self.cfg = cfg
        stamp = time.strftime("%Y%m%d_%H%M%SZ", time.gmtime())
        self.dir = os.path.join(mount_point, f"{prefix}_{stamp}")
        os.makedirs(self.dir, exist_ok=False)
        self.lock = threading.Lock()
        env_hdr = HEADERS["env.csv"] + list(env_columns)
        self.files = {"env": _CSV(self._p("env.csv"), env_hdr),
                      "imu_summary": _CSV(self._p("imu_summary.csv"), HEADERS["imu_summary.csv"]),
                      "shocks": _CSV(self._p("shocks.csv"), HEADERS["shocks.csv"]),
                      "gps": _CSV(self._p("gps.csv"), HEADERS["gps.csv"]),
                      "health": _CSV(self._p("health.csv"), HEADERS["health.csv"])}
        self.imu_seq = -1
        self.imu_started = 0.0
        self.rotation_s = cfg["logging"]["rotation_minutes"] * 60
        self._rotate_imu()
        self.events = open(self._p("events.log"), "a", buffering=1)
        self.raw = None
        self.textfiles = {}
        self.meta = {"start_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                     "start_unix_ns": time.time_ns(), "config": cfg, **meta_extra}
        self._write_meta()
        self.event("session started")

    def _p(self, name): return os.path.join(self.dir, name)

    def _write_meta(self):
        with open(self._p("meta.json"), "w") as f:
            json.dump(self.meta, f, indent=2, default=str); f.flush(); os.fsync(f.fileno())

    def _rotate_imu(self):
        if self.imu_seq >= 0:
            self.files["imu"].close()
        self.imu_seq += 1
        self.files["imu"] = _CSV(self._p(f"imu_{self.imu_seq:03d}.csv"), HEADERS["imu.csv"])
        self.imu_started = time.monotonic()

    def write(self, name, row):
        with self.lock:
            if name == "imu" and time.monotonic() - self.imu_started > self.rotation_s:
                self._rotate_imu()
            self.files[name].write(row)

    def write_many(self, name, rows):
        with self.lock:
            if name == "imu" and time.monotonic() - self.imu_started > self.rotation_s:
                self._rotate_imu()
            w = self.files[name].w
            for r in rows: w.writerow(r)
            self.files[name].rows += len(rows)

    def write_text(self, name, text: str):
        """Append to a line-oriented text file (nmea.log). Opened on first use."""
        with self.lock:
            f = self.textfiles.get(name)
            if f is None:
                f = self.textfiles[name] = open(self._p(f"{name}.log"), "a", buffering=1 << 16)
            f.write(text)

    def write_raw(self, data: bytes):
        with self.lock:
            if self.raw is None:
                self.raw = open(self._p("raw_ubx.bin"), "ab")
            self.raw.write(data)

    def event(self, msg):
        self.events.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}\n")

    def flush(self):
        with self.lock:
            for f in self.files.values(): f.flush()
            for f in self.textfiles.values(): f.flush(); os.fsync(f.fileno())
            self.events.flush(); os.fsync(self.events.fileno())
            if self.raw: self.raw.flush(); os.fsync(self.raw.fileno())

    def row_counts(self):
        return {k: v.rows for k, v in self.files.items()}

    def close(self, meta_extra=None):
        self.event("session stopped")
        with self.lock:
            for f in self.files.values(): f.close()
            for f in self.textfiles.values(): f.close()
            self.events.close()
            if self.raw: self.raw.close()
        self.meta.update(meta_extra or {})
        self.meta["stop_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.meta["stop_unix_ns"] = time.time_ns()
        manifest = {}
        for name in sorted(os.listdir(self.dir)):
            if name in ("meta.json", "manifest.sha256"): continue
            h = hashlib.sha256()
            with open(self._p(name), "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""): h.update(chunk)
            manifest[name] = h.hexdigest()
        with open(self._p("manifest.sha256"), "w") as f:
            for k, v in manifest.items(): f.write(f"{v}  {k}\n")
            f.flush(); os.fsync(f.fileno())
        self.meta["manifest"] = manifest
        self._write_meta()
        dfd = os.open(self.dir, os.O_RDONLY); os.fsync(dfd); os.close(dfd)
