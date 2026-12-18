"""gpsd client thread. Keeps the latest TPV, SKY and DEVICES reports; never blocks the logger."""
import os, threading, time

try:
    import gps as gpsd  # python3-gps
except ImportError:  # allows import on a dev machine
    gpsd = None

FIX_NAMES = {0: "unknown", 1: "none", 2: "2D", 3: "3D"}
# gpsd TPV "status": 0 unknown, 1 normal, 2 DGPS (SBAS/differential corrections applied), 3 RTK fixed, 4 RTK float ...
STATUS_NAMES = {0: "", 1: "GNSS", 2: "DGPS/SBAS", 3: "RTK fixed", 4: "RTK float", 5: "dead reckoning", 6: "GNSS+DR", 7: "time only", 8: "simulated", 9: "P(Y)"}
GNSS_NAMES = {0: "GPS", 1: "SBAS", 2: "Galileo", 3: "BeiDou", 4: "IMES", 5: "QZSS", 6: "GLONASS", 7: "NavIC"}

def constellation_of(sat):
    """Name the constellation from gnssid (gpsd >= 3.20) or, failing that, the PRN range."""
    if "gnssid" in sat:
        return GNSS_NAMES.get(sat["gnssid"], f"gnss{sat['gnssid']}")
    prn = sat.get("PRN", 0)
    if 1 <= prn <= 32: return "GPS"
    if 33 <= prn <= 64 or 120 <= prn <= 158: return "SBAS"
    if 65 <= prn <= 96: return "GLONASS"
    if 193 <= prn <= 202: return "QZSS"
    if 211 <= prn <= 246: return "Galileo"
    if 159 <= prn <= 163 or 33 <= prn <= 64: return "BeiDou"
    return "other"

class GPSClient(threading.Thread):
    def __init__(self, host="127.0.0.1", port=2947):
        super().__init__(name="gps", daemon=True)
        self.host, self.port = host, port
        self.tpv, self.sky, self.devices = {}, {}, []
        self.connected = False
        self.last_update = 0.0
        self._stop = threading.Event()
        self._pps_seq, self._pps_t = None, 0.0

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
                        if "satellites" in report or not self.sky:
                            self.sky = dict(report)
                        else:  # DOP-only SKY: merge, keep the satellite list
                            self.sky.update({k: v for k, v in dict(report).items() if k != "satellites"})
                    elif cls == "DEVICES":
                        self.devices = [dict(d) for d in report.get("devices", [])]
                    elif cls == "DEVICE":
                        d = dict(report)
                        self.devices = [x for x in self.devices if x.get("path") != d.get("path")] + [d]
            except Exception:
                self.connected = False
                time.sleep(2.0)

    # ---------------------------------------------------------------- views
    def pps(self):
        """PPS liveness from the kernel pps device: sequence number advancing = pulsing."""
        try:
            with open("/sys/class/pps/pps0/assert") as f:
                ts, seq = f.read().strip().split("#")
            seq = int(seq); now = time.monotonic()
            pulsing = self._pps_seq is not None and seq > self._pps_seq and now - self._pps_t < 10
            self._pps_seq, self._pps_t = seq, now
            return {"present": True, "sequence": seq, "pulsing": pulsing, "last_assert": float(ts)}
        except (OSError, ValueError):
            return {"present": os.path.exists("/dev/pps0"), "sequence": None, "pulsing": False, "last_assert": None}

    def stale(self):
        return (time.monotonic() - self.last_update) > 5.0 if self.last_update else True

    def snapshot(self, include_position=True):
        """Row dict for gps.csv. Position fields are blanked unless include_position."""
        t, s = self.tpv, self.sky
        mode = t.get("mode", 0)
        sats = s.get("satellites", [])
        row = {"fix": FIX_NAMES.get(mode, str(mode)), "gps_time": t.get("time", ""),
               "sats_used": sum(1 for x in sats if x.get("used")), "sats_seen": len(sats),
               "hdop": s.get("hdop", ""), "pdop": s.get("pdop", ""),
               "lat": "", "lon": "", "alt_m": "", "speed_mps": "", "track_deg": "",
               "eph_m": "", "epv_m": "", "fix_quality": STATUS_NAMES.get(t.get("status", 0), "")}
        if include_position and mode >= 2:
            row.update({"lat": t.get("lat", ""), "lon": t.get("lon", ""), "alt_m": t.get("altHAE", t.get("alt", "")),
                        "speed_mps": t.get("speed", ""), "track_deg": t.get("track", ""),
                        "eph_m": t.get("eph", ""), "epv_m": t.get("epv", "")})
        row["stale"] = self.stale()
        return row

    def detail(self):
        """Everything the GPS page shows, in one dict."""
        t, s = self.tpv, self.sky
        sats = []
        for x in s.get("satellites", []):
            sats.append({"prn": x.get("PRN"), "svid": x.get("svid", x.get("PRN")), "constellation": constellation_of(x),
                         "el": x.get("el"), "az": x.get("az"), "snr": x.get("ss"), "used": bool(x.get("used")),
                         "health": x.get("health")})
        dev = next((d for d in self.devices if d.get("path", "").startswith("/dev/tty")), {})
        by_con = {}
        for x in sats:
            c = by_con.setdefault(x["constellation"], {"seen": 0, "used": 0})
            c["seen"] += 1; c["used"] += x["used"]
        return {"connected": self.connected, "stale": self.stale(),
                "receiver": {"path": dev.get("path", ""), "bps": dev.get("bps"), "driver": dev.get("driver", ""),
                             "subtype": dev.get("subtype", ""), "activated": dev.get("activated", "")},
                "fix": FIX_NAMES.get(t.get("mode", 0), "unknown"), "fix_mode": t.get("mode", 0),
                "fix_quality": STATUS_NAMES.get(t.get("status", 0), ""), "status_code": t.get("status", 0),
                "gps_time": t.get("time", ""), "lat": t.get("lat"), "lon": t.get("lon"),
                "alt_m": t.get("altHAE", t.get("alt")), "speed_mps": t.get("speed"), "track_deg": t.get("track"),
                "eph_m": t.get("eph"), "epv_m": t.get("epv"), "ept_s": t.get("ept"),
                "hdop": s.get("hdop"), "vdop": s.get("vdop"), "pdop": s.get("pdop"), "tdop": s.get("tdop"),
                "sats_seen": len(sats), "sats_used": sum(1 for x in sats if x["used"]),
                "by_constellation": by_con, "satellites": sats, "pps": self.pps()}
