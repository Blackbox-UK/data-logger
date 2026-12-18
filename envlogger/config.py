"""Configuration: static TOML plus a small JSON overlay for runtime-adjustable keys."""
import json, os, tempfile, tomllib

DEFAULT_TOML = os.environ.get("ENVLOGGER_CONFIG", "/etc/envlogger/envlogger.toml")
SETTINGS_JSON = os.environ.get("ENVLOGGER_SETTINGS", "/var/lib/envlogger/settings.json")

def _bool(v):
    if isinstance(v, bool): return v
    if str(v).lower() in ("1", "true", "on", "yes"): return True
    if str(v).lower() in ("0", "false", "off", "no"): return False
    raise ValueError("expected boolean")

def _choice(allowed, cast=int):
    def f(v):
        v = cast(v)
        if v not in allowed: raise ValueError(f"must be one of {sorted(allowed)}")
        return v
    return f

def _range(lo, hi, cast=float):
    def f(v):
        v = cast(v)
        if not (lo <= v <= hi): raise ValueError(f"must be between {lo} and {hi}")
        return v
    return f

GNSS_NAMES = ("GPS", "SBAS", "GALILEO", "BEIDOU", "QZSS", "GLONASS")
MAJOR_GNSS = ("GPS", "GALILEO", "BEIDOU", "GLONASS")

def _constellations(v):
    if isinstance(v, str):
        v = [x for x in v.replace(";", ",").split(",") if x.strip()]
    names = sorted({str(x).strip().upper() for x in v})
    bad = [n for n in names if n not in GNSS_NAMES]
    if bad: raise ValueError(f"unknown constellation(s) {bad}")
    if sum(1 for n in names if n in MAJOR_GNSS) > 3: raise ValueError("u-blox M8 supports at most 3 of GPS/GALILEO/BEIDOU/GLONASS")
    if "GPS" not in names and ({"SBAS", "QZSS"} & set(names)): raise ValueError("SBAS and QZSS require GPS")
    if not (set(names) & set(MAJOR_GNSS)):
        raise ValueError("at least one of GPS/GALILEO/BEIDOU/GLONASS must be enabled")
    return names

# Keys the web UI may change. Everything else requires editing the TOML on the device.
RUNTIME_KEYS = {
    "logging.position_logging": _bool,
    "logging.auto_start_on_boot": _bool,
    "logging.rotation_minutes": _range(5, 1440, int),
    "imu.rate_hz": _choice({100, 200, 250, 500, 1000}),
    "imu.accel_range_g": _choice({2, 4, 8, 16}),
    "imu.gyro_range_dps": _choice({250, 500, 1000, 2000}),
    "imu.shock_threshold_g": _range(0.5, 16.0),
    "imu.shock_window_ms": _choice({2, 10, 20, 50, 100}),
    "imu.scale_correction": _range(0.8, 1.25),
    "gps.raw_ubx_logging": _bool,
    "gps.nmea_logging": _bool,
    "gps.constellations": _constellations,
    "gps.sbas": _bool,
    "gps.sbas_service": _choice({"auto", "egnos", "waas", "msas", "gagan"}, cast=str),
    "gps.nav_rate_hz": _choice({1, 2, 5}),
    "env3.sht30_heater": _bool,
}

def _set_dotted(d, dotted, value):
    parts = dotted.split(".")
    for p in parts[:-1]:
        d = d.setdefault(p, {})
    d[parts[-1]] = value

def get(cfg, dotted, default=None):
    d = cfg
    for p in dotted.split("."):
        if not isinstance(d, dict) or p not in d: return default
        d = d[p]
    return d

def load_static(path=DEFAULT_TOML):
    with open(path, "rb") as f:
        return tomllib.load(f)

def load_overlay(path=SETTINGS_JSON):
    try:
        with open(path) as f:
            data = json.load(f)
        return {k: v for k, v in data.items() if k in RUNTIME_KEYS}
    except FileNotFoundError:
        return {}

def load():
    cfg = load_static()
    for k, v in load_overlay().items():
        _set_dotted(cfg, k, v)
    return cfg

def set_runtime(key, value, path=SETTINGS_JSON):
    """Validate and persist a runtime key. Returns the coerced value."""
    if key not in RUNTIME_KEYS:
        raise KeyError(f"{key} is not runtime-adjustable")
    value = RUNTIME_KEYS[key](value)
    data = load_overlay(path)
    data[key] = value
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".settings")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)
    return value

def runtime_snapshot(cfg):
    return {k: get(cfg, k) for k in RUNTIME_KEYS}
