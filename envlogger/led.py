"""Status indication on four discrete LEDs: red, yellow, green, blue (active high by default:
GPIO -> resistor -> LED -> GND).

Patterns are lists of (colour, seconds); a "colour" is a named combination of the four LEDs.
A dedicated thread plays the current pattern so state changes are instant and non-blocking.
"""
import logging, threading, time

# colour name -> (red, yellow, green, blue)
COLOURS = {"off": (0, 0, 0, 0), "red": (1, 0, 0, 0), "yellow": (0, 1, 0, 0), "green": (0, 0, 1, 0),
           "blue": (0, 0, 0, 1), "amber": (0, 1, 0, 0),              # amber == yellow LED
           "magenta": (1, 0, 0, 1), "cyan": (0, 0, 1, 1), "white": (1, 1, 1, 1)}

PATTERNS = {
    "boot":          [("white", 0.2), ("off", 0.2)],                 # all four flash
    "ready":         [("green", 1.0)],                               # USB + sensors OK, time good
    "ready_nofix":   [("yellow", 1.0)],                              # ready, time not set / RTC only
    "logging":       [("blue", 0.1), ("off", 0.9)],                  # blue heartbeat
    "logging_nofix": [("blue", 0.1), ("yellow", 0.1), ("off", 0.8)], # blue+yellow heartbeat
    "stopping":      [("magenta", 0.2), ("off", 0.2)],               # red+blue flash: flushing/unmounting
    "safe_remove":   [("cyan", 0.5), ("off", 0.5)],                  # green+blue flash: safe to pull the stick
    "shutdown":      [("white", 1.0)],                               # all four steady
    # Fault categories (see faults.py): red flashes = category digit, then pause
    "err_cat1":      [("red", 0.2), ("off", 0.2)] * 1 + [("off", 1.2)],   # storage
    "err_cat2":      [("red", 0.2), ("off", 0.2)] * 2 + [("off", 1.2)],   # sensors
    "err_cat3":      [("red", 0.2), ("off", 0.2)] * 3 + [("off", 1.2)],   # time
    "err_cat4":      [("red", 0.2), ("off", 0.2)] * 4 + [("off", 1.2)],   # GPS
    "err_cat5":      [("red", 0.2), ("off", 0.2)] * 5 + [("off", 1.2)],   # system
    "err_internal":  [("red", 0.5), ("off", 0.5)],
}

class StatusLED(threading.Thread):
    def __init__(self, red, yellow, green, blue, active_high=True):
        super().__init__(name="led", daemon=True)
        self._pattern, self._lock, self._stop = PATTERNS["boot"], threading.Lock(), threading.Event()
        self._wake = threading.Event()
        self.error = None
        try:
            import warnings
            with warnings.catch_warnings(record=True) as w:
                warnings.simplefilter("always")
                from gpiozero import LEDBoard
                self._leds = LEDBoard(red, yellow, green, blue, active_high=active_high, pwm=False)
            fallbacks = [str(x.message) for x in w if "PinFactoryFallback" in str(x.category)]
            if fallbacks:
                logging.getLogger("envlogger.led").warning("gpiozero pin factory fallbacks: %s", fallbacks)
        except Exception as e:  # noqa: BLE001
            self._leds = None
            self.error = f"{type(e).__name__}: {e}"
            logging.getLogger("envlogger.led").error("STATUS LEDS DISABLED - GPIO unavailable: %s", self.error)

    def set(self, name):
        with self._lock:
            self._pattern = PATTERNS[name]
        self._wake.set()

    def stop(self):
        self._stop.set(); self._wake.set()

    def run(self):
        while not self._stop.is_set():
            with self._lock:
                pattern = list(self._pattern)
            for colour, dur in pattern:
                if self._leds is not None:
                    self._leds.value = COLOURS[colour]
                if self._wake.wait(dur):
                    self._wake.clear()
                    break
        if self._leds is not None:
            self._leds.off()
