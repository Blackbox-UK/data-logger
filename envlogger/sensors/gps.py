"""gpsd client thread. Keeps the latest TPV and SKY reports; never blocks the logger."""
import threading, time

try:
    import gps as gpsd  # python3-gps
except ImportError:  # allows import on a dev machine
    gpsd = None

FIX_NAMES = {0: "unknown", 1: "none", 2: "2D", 3: "3D"}

class GPSClient(threading.Thread):
    def __init__(self, host="127.0.0.1", port=2947):
        super().__init__(name="gps", daemon=True)
        self.host, self.port = host, port
        self.tpv, self.sky = {}, {}
        self.connected = False
        self.last_update = 0.0
        self._stop = threading.Event()

    def stop(self): self._stop.set()

    def run(self):
        if gpsd is None:
            return
        while not self._stop.is_set():
            try:
                session = gpsd.gps(host=self.host, port=str(self.port), mode=gpsd.WATCH_ENABLE | gpsd.WATCH_JSON)
                self.connected = True
                for report in session:
                    if self._stop.is_set(): break
                    cls = getattr(report, "class", None) or report.get("class")
                    if cls == "TPV":
                        self.tpv = dict(report); self.last_update = time.monotonic()
                    elif cls == "SKY":
                        self.sky = dict(report)
            except Exception:
                self.connected = False
                time.sleep(2.0)

    def snapshot(self, include_position=True):
        """Row dict for gps.csv. Position fields are blanked unless include_position."""
        t, s = self.tpv, self.sky
        mode = t.get("mode", 0)
        sats = s.get("satellites", [])
        row = {"fix": FIX_NAMES.get(mode, str(mode)), "gps_time": t.get("time", ""),
               "sats_used": sum(1 for x in sats if x.get("used")), "sats_seen": len(sats),
               "hdop": s.get("hdop", ""), "pdop": s.get("pdop", ""),
               "lat": "", "lon": "", "alt_m": "", "speed_mps": "", "track_deg": "",
               "eph_m": "", "epv_m": ""}
        if include_position and mode >= 2:
            row.update({"lat": t.get("lat", ""), "lon": t.get("lon", ""), "alt_m": t.get("altHAE", t.get("alt", "")),
                        "speed_mps": t.get("speed", ""), "track_deg": t.get("track", ""),
                        "eph_m": t.get("eph", ""), "epv_m": t.get("epv", "")})
        row["stale"] = (time.monotonic() - self.last_update) > 5.0 if self.last_update else True
        return row
