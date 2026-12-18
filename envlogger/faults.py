"""Fault registry: one table of codes, one active set, four outputs (LED, display, web, logs).

Code = E<category><n>; the category digit groups the codes (1 storage, 2 sensors, 3 time, 4 GPS,
5 system). The red FAULT LED is a single indication - "a FAULT-class code is active, read the
display or the web Faults page" - it does not encode the number. Classes:
  FAULT - something the operator must act on; for storage/sensor/system categories it also
          blocks starting a session.
  WARN  - logging runs; shown on display/web, written to events/audit.
  INFO  - display/web only.
"""
import threading, time

FAULT, WARN, INFO = "FAULT", "WARN", "INFO"
_ORDER = {FAULT: 0, WARN: 1, INFO: 2}

FAULTS = {
    # 1x storage
    "E10": ("NO USB STICK", FAULT, "nothing mounted at the data mount point"),
    "E11": ("STICK NOT ENVLOG", FAULT, "a USB drive is present but not labelled ENVLOG / exFAT-FAT32"),
    "E12": ("STICK FULL", FAULT, "below the minimum free space; logging stopped cleanly"),
    "E13": ("STICK WRITE ERROR", FAULT, "I/O error writing a session file"),
    "E14": ("STICK UNMOUNT FAILED", WARN, "session closed but the drive did not unmount - do not remove yet"),
    # 2x sensors
    "E20": ("I2C BUS MISSING", FAULT, "/dev/i2c-1 absent (i2c-dev module / boot config)"),
    "E21": ("IMU NOT FOUND", FAULT, "MPU6886 not answering at 0x68 - check Grove lead (SDA/SCL swap)"),
    "E22": ("IMU SELF-CHECK", WARN, "rest check not ~1.00 g at session start - unit moving, or scale/frame error"),
    "E23": ("IMU DATA LOSS", WARN, "IMU FIFO overflowed during this session"),
    "E24": ("NO TEMP PROBE", WARN, "no DS18B20 found on the 1-Wire bus"),
    "E25": ("DHT22 NOT FOUND", WARN, "DHT22 IIO device missing or not reading"),
    # 3x time
    "E30": ("CLOCK NOT SET", WARN, "no GPS lock, not set from a browser, no RTC - timestamps need the run sheet"),
    "E31": ("RTC MISSING", WARN, "/dev/rtc0 absent although an RTC is configured"),
    "E32": ("RTC BATTERY", WARN, "kernel reported RTC oscillator stop / low voltage - replace the CR2032"),
    "E33": ("PPS NOT PULSING", INFO, "GPS locked but no time pulse yet (normal for up to 12 min from cold)"),
    # 4x GPS
    "E40": ("GPSD NOT RUNNING", FAULT, "gps profile but no connection to gpsd"),
    "E41": ("RECEIVER SILENT", FAULT, "gpsd running but nothing from the receiver (UART / HAT seating)"),
    "E42": ("NO GPS FIX", INFO, "receiver alive, no position fix yet"),
    "E43": ("SBAS NOT APPLIED", INFO, "fix held but differential corrections not in use yet"),
    "E44": ("RECEIVER CONFIG FAILED", WARN, "boot-time receiver configuration could not be applied/verified"),
    # 5x system
    "E50": ("UNDER-VOLTAGE", WARN, "firmware under-voltage flag - power supply or lead"),
    "E51": ("CPU THROTTLED", WARN, "thermal or frequency cap active"),
    "E52": ("SD CARD NEARLY FULL", WARN, "root filesystem below 200 MB free"),
    "E53": ("INTERNAL ERROR", FAULT, "unhandled exception in a daemon thread - see journal"),
    "E54": ("GPIO UNAVAILABLE", FAULT, "LED/button GPIO backend failed"),
    "E55": ("DISPLAY LINK DOWN", WARN, "TFT43 panel not responding - adapter, cable or firmware (web/LED still show state)"),
    "E56": ("WEB SERVICE DOWN", WARN, "web interface socket absent"),
    "E57": ("PANEL LOCKED", INFO, "key in LOCK - panel off, touch/encoder wake it for a look only"),
}

BLOCKING_CATEGORIES = {"1", "2", "5"}   # FAULTs here stop a session starting; 4x does not (time stays RTC-quality)

def category(code): return code[1]

class FaultRegistry:
    def __init__(self, on_change=None):
        self._active = {}          # code -> {"since": ts, "detail": str}
        self._lock = threading.Lock()
        self._on_change = on_change

    def raise_(self, code, detail=""):
        if code not in FAULTS: raise KeyError(code)
        with self._lock:
            if code in self._active:
                self._active[code]["detail"] = detail or self._active[code]["detail"]; return False
            self._active[code] = {"since": time.time(), "detail": detail}
        if self._on_change: self._on_change("raise", code, detail)
        return True

    def clear(self, code):
        with self._lock:
            if code not in self._active: return False
            del self._active[code]
        if self._on_change: self._on_change("clear", code, "")
        return True

    def set(self, code, condition, detail=""):
        """Raise when condition is true, clear when false. Returns whether anything changed."""
        return self.raise_(code, detail) if condition else self.clear(code)

    def active(self):
        with self._lock:
            items = list(self._active.items())
        rows = [{"code": c, "text": FAULTS[c][0], "class": FAULTS[c][1], "since": v["since"], "detail": v["detail"]} for c, v in items]
        return sorted(rows, key=lambda r: (_ORDER[r["class"]], r["code"]))

    def worst(self):
        a = self.active()
        return a[0] if a else None

    def blocking(self):
        return [r for r in self.active() if r["class"] == FAULT and category(r["code"]) in BLOCKING_CATEGORIES]

    def has(self, code):
        with self._lock: return code in self._active

def table_markdown():
    out = ["| Code | Display text | Class | Meaning |", "|---|---|---|---|"]
    for c, (t, k, m) in FAULTS.items():
        out.append(f"| {c} | {t} | {k} | {m} |")
    return "\n".join(out)
