"""DHT22 (AM2302) via the kernel `dht11` IIO driver (dtoverlay=dht11,gpiopin=<n>).

Bit-banging the DHT protocol from user space is unreliable on Linux; the kernel driver does the
timing and exposes readings through sysfs. Reads occasionally fail with EIO/ETIMEDOUT and the
sensor must not be polled more often than every 2 s, so read() retries and rate-limits.
"""
import glob, os, time

IIO_ROOT = "/sys/bus/iio/devices"

class DHT22:
    MIN_INTERVAL_S = 2.0

    def __init__(self):
        self.path = None
        for d in glob.glob(f"{IIO_ROOT}/iio:device*"):
            try:
                with open(os.path.join(d, "name")) as f:
                    name = f.read().strip()
                if "dht" in name.lower():          # kernel reports "dht11" (the driver name) for DHT22 too
                    self.path, self.name = d, name; break
            except OSError:
                pass
        if self.path is None:
            raise IOError("DHT22 not found: dht11 IIO device missing (overlay not loaded / wiring)")
        self._last_t = 0.0
        self._last = (None, None)

    def read(self, retries=3):
        """Return (temperature_C, relative_humidity_pct); last good values if rate-limited."""
        now = time.monotonic()
        if now - self._last_t < self.MIN_INTERVAL_S and self._last != (None, None):
            return self._last
        err = None
        for _ in range(retries):
            try:
                with open(os.path.join(self.path, "in_temp_input")) as f: t = int(f.read()) / 1000.0
                with open(os.path.join(self.path, "in_humidityrelative_input")) as f: rh = int(f.read()) / 1000.0
                if -40 <= t <= 80 and 0 <= rh <= 100:
                    self._last, self._last_t = (t, rh), time.monotonic()
                    return self._last
                err = ValueError(f"implausible reading {t} C {rh} %")
            except OSError as e:
                err = e
            time.sleep(0.5)
        raise IOError(f"DHT22 read failed: {err}")
