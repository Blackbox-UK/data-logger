"""Time quality: parses `chronyc tracking` / `chronyc sources` and checks PPS + RTC.

Quality ladder written into every log row (column time_source):
  GPS+PPS         chrony locked to the PPS refclock            (~1 us)       - automatic
  GPS             chrony locked to gpsd serial time, no PPS yet (~ms)         - automatic
  BROWSER-SET     no GPS lock; operator set the clock from the web browser this boot (~1 s)
  RTC             no GPS lock, not set this boot; clock came from the HAT's RV-3028 (±1 ppm)
  SYSCLOCK-UNSET  no GPS, no RTC; clock restored by fake-hwclock at boot - absolute time is WRONG
                  by the power-off duration. Relative timing within a session is still valid.
                  Apply the operator's noted time with tools/retime.py (docs/SOP_TIME.md).
The same ladder applies whether or not the GPS HAT is fitted: GPS wins when locked, the browser
button is available whenever it is not.
"""
import os, shutil, subprocess, time

CLOCK_SET_MARKER = "/run/envlogger/clock_set"   # written by the daemon's set_clock command

def chrony_available():
    return shutil.which("chronyc") is not None

def _run(args, timeout=5):
    try:
        cp = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return cp.returncode, cp.stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)

def chrony_tracking():
    rc, out = _run(["chronyc", "-c", "tracking"])
    if rc != 0 or not out.strip():
        return {}
    f = out.strip().split(",")
    # CSV fields per chronyc -c: refid_hex, refid_name, stratum, ref_time, offset(s), rms_offset,
    # freq_ppm, resid_freq, skew, root_delay, root_disp, update_interval, leap_status
    try:
        return {"ref_id": f[1], "stratum": int(f[2]), "offset_s": float(f[4]), "rms_offset_s": float(f[5]),
                "freq_ppm": float(f[6]), "skew_ppm": float(f[8]), "root_disp_s": float(f[10]),
                "leap_status": f[12]}
    except (IndexError, ValueError):
        return {}

def chrony_sources():
    rc, out = _run(["chronyc", "-c", "sources"])
    rows = []
    if rc == 0:
        for line in out.strip().splitlines():
            f = line.split(",")
            if len(f) >= 10:
                rows.append({"mode": f[0], "state": f[1], "name": f[2], "stratum": f[3], "poll": f[4],
                             "reach": f[5], "last_rx": f[6], "offset_s": f[8]})
    return rows

def pps_present():
    return os.path.exists("/dev/pps0")

def rtc_present():
    return os.path.exists("/dev/rtc0")

def clock_set_this_boot():
    return os.path.exists(CLOCK_SET_MARKER)

def gps_synced(tracking=None):
    if not chrony_available(): return False
    t = tracking if tracking is not None else chrony_tracking()
    return bool(t) and t.get("leap_status", "").lower() != "not synchronised" and t.get("stratum", 16) < 16

def time_source(tracking=None):
    t = tracking if tracking is not None else (chrony_tracking() if chrony_available() else {})
    if gps_synced(t):
        ref = (t.get("ref_id") or "").upper()
        if ref == "PPS": return "GPS+PPS"
        if ref == "GPS": return "GPS"
        return f"NTP:{ref}" if ref else "SYNC"
    if clock_set_this_boot(): return "BROWSER-SET"
    return "RTC" if rtc_present() else "SYSCLOCK-UNSET"

class TimeMonitor:
    """Cached view refreshed at most every `interval` seconds."""
    def __init__(self, interval=5.0):
        self.interval, self._t, self._cache = interval, 0.0, {}

    def status(self):
        now = time.monotonic()
        if now - self._t > self.interval:
            tr = chrony_tracking() if chrony_available() else {}
            self._cache = {"tracking": tr, "source": time_source(tr), "pps_device": pps_present(),
                           "rtc_device": rtc_present(), "chrony": chrony_available(), "gps_synced": gps_synced(tr),
                           "clock_set_this_boot": clock_set_this_boot(),
                           "system_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            self._t = now
        return self._cache
