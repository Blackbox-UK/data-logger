"""M5Stack ENV III unit: Sensirion SHT30 (T/RH) + QMP6988 (pressure/T), both I2C.

QMP6988 compensation follows the manufacturer's polynomial; coefficient scaling constants
are those published in the M5Stack/QST reference drivers. Verify against a known
barometer on first power-up.
"""
import time
from smbus2 import SMBus, i2c_msg

def _crc8(data):
    crc = 0xFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc

class SHT30:
    CMD_MEAS_HIGH_NOSTRETCH = (0x24, 0x00)
    CMD_HEATER_ON, CMD_HEATER_OFF = (0x30, 0x6D), (0x30, 0x66)
    CMD_STATUS, CMD_SOFT_RESET = (0xF3, 0x2D), (0x30, 0xA2)

    def __init__(self, bus: SMBus, address=0x44):
        self.bus, self.addr = bus, address
        self._cmd(self.CMD_SOFT_RESET); time.sleep(0.002)

    def _cmd(self, cmd):
        self.bus.i2c_rdwr(i2c_msg.write(self.addr, list(cmd)))

    def heater(self, on: bool):
        self._cmd(self.CMD_HEATER_ON if on else self.CMD_HEATER_OFF)

    def read(self):
        """Return (temperature_C, relative_humidity_pct). Raises on CRC failure."""
        self._cmd(self.CMD_MEAS_HIGH_NOSTRETCH)
        time.sleep(0.016)
        rd = i2c_msg.read(self.addr, 6)
        self.bus.i2c_rdwr(rd)
        d = list(rd)
        if _crc8(d[0:2]) != d[2] or _crc8(d[3:5]) != d[5]:
            raise IOError("SHT30 CRC mismatch")
        t_raw, rh_raw = (d[0] << 8) | d[1], (d[3] << 8) | d[4]
        return -45.0 + 175.0 * t_raw / 65535.0, 100.0 * rh_raw / 65535.0

class QMP6988:
    REG_CHIP_ID, CHIP_ID = 0xD1, 0x5C
    REG_RESET, REG_IIR, REG_STATUS, REG_CTRL, REG_IO = 0xE0, 0xF1, 0xF3, 0xF4, 0xF5
    REG_DATA, REG_COEF = 0xF7, 0xA0
    # (A, S) pairs: K = A + S * OTP / 32767
    CONV = {"a1": (-6.30e-03, 4.30e-04), "a2": (-1.90e-11, 1.20e-10),
            "bt1": (1.00e-01, 9.10e-02), "bt2": (1.20e-08, 1.20e-06),
            "bp1": (3.30e-02, 1.90e-02), "b11": (2.10e-07, 1.40e-07),
            "bp2": (-6.30e-10, 3.50e-10), "b12": (2.90e-13, 7.60e-13),
            "b21": (2.10e-15, 1.20e-14), "bp3": (1.30e-16, 7.90e-17)}

    def __init__(self, bus: SMBus, address=0x70):
        self.bus, self.addr = bus, address
        if bus.read_byte_data(address, self.REG_CHIP_ID) != self.CHIP_ID:
            raise IOError("QMP6988 not found")
        bus.write_byte_data(address, self.REG_RESET, 0xE6); time.sleep(0.01)
        self._load_coefficients()
        bus.write_byte_data(address, self.REG_IIR, 0x02)      # IIR filter x4
        bus.write_byte_data(address, self.REG_IO, 0xA0)       # 1 s standby
        bus.write_byte_data(address, self.REG_CTRL, 0x73)     # T x8, P x16, normal mode
        time.sleep(0.05)

    def _s16(self, hi, lo):
        v = (hi << 8) | lo
        return v - 65536 if v & 0x8000 else v

    def _load_coefficients(self):
        b = self.bus.read_i2c_block_data(self.addr, self.REG_COEF, 25)
        def s20(v): return v - (1 << 20) if v & (1 << 19) else v
        self.b00 = s20((b[0] << 12) | (b[1] << 4) | (b[24] >> 4)) / 16.0
        self.a0 = s20((b[18] << 12) | (b[19] << 4) | (b[24] & 0x0F)) / 16.0
        raw = {"bt1": (2, 3), "bt2": (4, 5), "bp1": (6, 7), "b11": (8, 9), "bp2": (10, 11),
               "b12": (12, 13), "b21": (14, 15), "bp3": (16, 17), "a1": (20, 21), "a2": (22, 23)}
        self.k = {}
        for name, (i, j) in raw.items():
            A, S = self.CONV[name]
            self.k[name] = A + S * self._s16(b[i], b[j]) / 32767.0

    def read(self):
        """Return (pressure_Pa, temperature_C)."""
        d = self.bus.read_i2c_block_data(self.addr, self.REG_DATA, 6)
        p_raw = ((d[0] << 16) | (d[1] << 8) | d[2]) - (1 << 23)
        t_raw = ((d[3] << 16) | (d[4] << 8) | d[5]) - (1 << 23)
        k = self.k
        tr = self.a0 + k["a1"] * t_raw + k["a2"] * t_raw ** 2
        pr = (self.b00 + k["bt1"] * tr + k["bp1"] * p_raw + k["b11"] * tr * p_raw
              + k["bt2"] * tr ** 2 + k["bp2"] * p_raw ** 2 + k["b12"] * p_raw * tr ** 2
              + k["b21"] * p_raw ** 2 * tr + k["bp3"] * p_raw ** 3)
        return pr, tr / 256.0

def altitude_m(pressure_pa, sea_level_pa=101325.0):
    """Barometric altitude (ISA). Useful as a relative change indicator, not absolute."""
    return 44330.0 * (1.0 - (pressure_pa / sea_level_pa) ** (1.0 / 5.255))
