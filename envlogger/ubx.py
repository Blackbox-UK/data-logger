"""u-blox receiver configuration and read-back, via ubxtool (through gpsd; no root needed).

Everything here produces or parses text; nothing user-typed reaches a command line - the
desired state comes from validated config keys and is turned into fixed ubxtool tokens that
priv.ubxtool_args() checks again against its allow-list.

Verified against ubxtool from gpsd 3.25 output format; parsing is deliberately tolerant.
"""
import re
from . import priv

GNSS_IDS = {0: "GPS", 1: "SBAS", 2: "GALILEO", 3: "BEIDOU", 4: "IMES", 5: "QZSS", 6: "GLONASS"}
# SBAS PRN sets per service (scanmode bit n = PRN 120+n). "auto" = search all (scanmode 0).
SBAS_SERVICES = {
    "auto":  [],
    "egnos": [120, 123, 126, 131, 136],
    "waas":  [131, 133, 135, 138],
    "msas":  [129, 137],
    "gagan": [127, 128, 132],
}

# ------------------------------------------------------------------ read-back
def poll_version():
    rc, out = priv.ubxtool("poll_version")
    info = {"module": "", "firmware": "", "hw": "", "protocol": "", "raw_rc": rc}
    m = re.search(r"swVersion\s+(\S+)", out);          info["firmware"] = m.group(1) if m else ""
    m = re.search(r"hwVersion\s+(\S+)", out);          info["hw"] = m.group(1) if m else ""
    m = re.search(r"MOD=(\S+)", out);                  info["module"] = ("u-blox " + m.group(1)) if m else ""
    m = re.search(r"PROTVER=?\s*([\d.]+)", out);       info["protocol"] = m.group(1) if m else ""
    m = re.search(r"FWVER=(\S+ \S+)", out)
    if m and not info["firmware"]: info["firmware"] = m.group(1)
    return info

def poll_gnss():
    """Per-constellation: enabled flag and tracking channels, from UBX-CFG-GNSS."""
    rc, out = priv.ubxtool_args(["-p", "CFG-GNSS"])
    cons = {}
    for m in re.finditer(r"gnssId\s+(\d+)\s+TrkCh\s+(\d+)\s+maxTrCh\s+(\d+).*?[Ff]lags\s+x([0-9a-fA-F]+)", out):
        gid, trk, mx, flags = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4), 16)
        name = GNSS_IDS.get(gid)
        if name: cons[name] = {"enabled": bool(flags & 1), "channels": mx, "reserved": trk}
    return {"rc": rc, "constellations": cons, "raw": out[-1500:]}

def poll_sbas():
    """UBX-CFG-SBAS: mode/usage/scanmode -> enabled flag, usage, PRN list."""
    rc, out = priv.ubxtool_args(["-p", "CFG-SBAS"])
    def hexfield(name):
        m = re.search(rf"{name}\s+(?:x|0x)?([0-9a-fA-F]+)", out)
        return int(m.group(1), 16) if m else None
    mode, usage, sm1, sm2 = hexfield("mode"), hexfield("usage"), hexfield("scanmode1"), hexfield("scanmode2")
    prns = []
    if sm1 is not None:
        prns += [120 + b for b in range(32) if sm1 >> b & 1]
    if sm2 is not None:
        prns += [152 + b for b in range(7) if sm2 >> b & 1]
    return {"rc": rc, "enabled": bool(mode & 1) if mode is not None else None,
            "usage": {"range": bool(usage & 1), "diffcorr": bool(usage & 2), "integrity": bool(usage & 4)} if usage is not None else {},
            "prns": prns, "search_all": (sm1 == 0 and (sm2 or 0) == 0) if sm1 is not None else None, "raw": out[-800:]}

def receiver_summary():
    v = poll_version(); g = poll_gnss(); s = poll_sbas()
    return {"version": v, "gnss": g["constellations"], "sbas": {k: s[k] for k in ("enabled", "usage", "prns", "search_all")},
            "ok": v["raw_rc"] == 0 and g["rc"] == 0 and s["rc"] == 0}

# ------------------------------------------------------------------ apply
def sbas_payload(enabled: bool, service: str):
    """UBX-CFG-SBAS payload (8 bytes): mode, usage, maxSBAS, scanmode2, scanmode1[4] (LE)."""
    prns = SBAS_SERVICES[service]
    sm1 = 0; sm2 = 0
    for p in prns:
        if 120 <= p <= 151: sm1 |= 1 << (p - 120)
        elif 152 <= p <= 158: sm2 |= 1 << (p - 152)
    mode = 0x01 if enabled else 0x00
    usage = 0x07 if enabled else 0x00          # range + differential corrections + integrity
    body = [mode, usage, 3, sm2 & 0x7F, sm1 & 0xFF, (sm1 >> 8) & 0xFF, (sm1 >> 16) & 0xFF, (sm1 >> 24) & 0xFF]
    return "06,16," + ",".join(f"{b:02x}" for b in body)

def build_apply_args(constellations, sbas: bool, sbas_service: str, nav_rate_hz: int):
    cons = set(constellations)
    if sbas: cons.add("SBAS")
    else: cons.discard("SBAS")
    args = []
    for name in ("GPS", "GALILEO", "GLONASS", "BEIDOU", "QZSS", "SBAS"):
        args += ["-e" if name in cons else "-d", name]
    args += ["-c", sbas_payload(sbas, sbas_service)]
    args += ["-p", {1: "RATE,1000,1", 2: "RATE,500,1", 5: "RATE,200,1"}[int(nav_rate_hz)]]
    return args

def apply(cfg_gps, save=True):
    """Apply the declared receiver state. Returns (ok, detail dict)."""
    from . import config as cfgmod
    cons = cfgmod.RUNTIME_KEYS["gps.constellations"](cfg_gps["constellations"])
    args = build_apply_args(cons, bool(cfg_gps["sbas"]), cfg_gps["sbas_service"], cfg_gps["nav_rate_hz"])
    rc1, out1 = priv.ubxtool_args(args, timeout=40)
    rc2, out2 = (0, "not saved")
    if save and rc1 == 0:
        rc2, out2 = priv.ubxtool("save_to_flash")
    after = receiver_summary()
    want_on = set(cons) | ({"SBAS"} if cfg_gps["sbas"] else set())
    got_on = {k for k, v in after["gnss"].items() if v["enabled"]}
    verified = after["ok"] and want_on <= got_on and not (got_on - want_on - {"IMES"})
    return (rc1 == 0 and rc2 == 0 and verified), {"args": args, "rc_apply": rc1, "rc_save": rc2,
                                                   "wanted": sorted(want_on), "readback": sorted(got_on),
                                                   "sbas_readback": after["sbas"], "verified": verified,
                                                   "out": (out1 + "\n" + out2)[-1200:]}
