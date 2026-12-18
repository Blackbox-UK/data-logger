"""DS18B20 over the kernel 1-Wire driver (w1-gpio on GPIO4, w1-therm).

Reads block for the conversion time (750 ms at 12-bit), so call from a dedicated thread.
Supports any number of probes on the bus; each is identified by its 64-bit ROM id.
"""
import glob, os

W1_DIR = "/sys/bus/w1/devices"

class DS18B20:
    def __init__(self, resolution_bits=12):
        self.resolution_bits = resolution_bits
        self.devices = sorted(os.path.basename(p) for p in glob.glob(f"{W1_DIR}/28-*"))
        for dev in self.devices:
            self._set_resolution(dev)

    def _set_resolution(self, dev):
        p = f"{W1_DIR}/{dev}/resolution"
        try:
            with open(p) as f:
                if int(f.read().strip()) == self.resolution_bits: return
            with open(p, "w") as f:
                f.write(str(self.resolution_bits))
        except (OSError, ValueError):
            pass  # needs root; the udev rule in system/ grants group write

    def read_all(self):
        """Return {rom_id: temperature_C or None}."""
        out = {}
        for dev in self.devices:
            try:
                with open(f"{W1_DIR}/{dev}/temperature") as f:
                    raw = f.read().strip()
                out[dev] = int(raw) / 1000.0 if raw else None
            except (OSError, ValueError):
                out[dev] = None
        return out
