"""M5Stack 6-axis IMU unit (InvenSense MPU6886) via I2C using the on-chip FIFO.

The FIFO is drained in bursts (default every 20 ms) so sample timing is set by the
IMU's own clock, not by Python scheduling.

FIFO frame = 14 bytes: accel X/Y/Z, TEMP, gyro X/Y/Z (big-endian int16). The MPU6886 is an
ICM-20602-family part: the temperature word is always written to the FIFO when gyro data is
enabled (verified on hardware, v0.5.13 - earlier versions assumed 12 bytes and mis-parsed).
"""
import time
from smbus2 import SMBus, i2c_msg

class MPU6886:
    WHO_AM_I, WHO_AM_I_VAL = 0x75, 0x19
    SMPLRT_DIV, CONFIG, GYRO_CONFIG, ACCEL_CONFIG, ACCEL_CONFIG2 = 0x19, 0x1A, 0x1B, 0x1C, 0x1D
    FIFO_EN, USER_CTRL, PWR_MGMT_1, PWR_MGMT_2 = 0x23, 0x6A, 0x6B, 0x6C
    FIFO_COUNTH, FIFO_R_W, TEMP_OUT_H, INT_STATUS = 0x72, 0x74, 0x41, 0x3A
    FRAME = 14            # ax ay az temp gx gy gz
    FIFO_BYTES = 1024     # ACCEL_CONFIG2[7:6] = 01 selects the 1 kB FIFO (146 ms at 500 Hz, 14-byte frames)
    ACCEL_FS = {2: 0x00, 4: 0x08, 8: 0x10, 16: 0x18}
    GYRO_FS = {250: 0x00, 500: 0x08, 1000: 0x10, 2000: 0x18}

    def __init__(self, bus: SMBus, address=0x68, rate_hz=500, accel_g=16, gyro_dps=2000, scale_correction=1.0):
        self.bus, self.addr = bus, address
        if bus.read_byte_data(address, self.WHO_AM_I) != self.WHO_AM_I_VAL:
            raise IOError("MPU6886 not found (WHO_AM_I mismatch)")
        self.rate_hz = rate_hz
        self.accel_scale = accel_g / 32768.0 * scale_correction   # g per LSB, incl. rest calibration
        self.gyro_scale = gyro_dps / 32768.0           # dps per LSB
        w = bus.write_byte_data
        w(address, self.PWR_MGMT_1, 0x80); time.sleep(0.1)     # reset
        w(address, self.PWR_MGMT_1, 0x01); time.sleep(0.01)    # auto clock select
        w(address, self.PWR_MGMT_2, 0x00)                      # all axes on
        w(address, self.CONFIG, 0x01)                          # DLPF 176 Hz gyro, FIFO overwrite off
        w(address, self.SMPLRT_DIV, int(1000 / rate_hz) - 1)   # ODR = 1 kHz / (1+div)
        w(address, self.GYRO_CONFIG, self.GYRO_FS[gyro_dps])
        w(address, self.ACCEL_CONFIG, self.ACCEL_FS[accel_g])
        w(address, self.ACCEL_CONFIG2, 0x41)                   # FIFO_SIZE=1 kB | accel DLPF 218 Hz
        w(address, self.FIFO_EN, 0x18)                         # GYRO_FIFO_EN | ACCEL_FIFO_EN (temp comes with gyro)
        self.reset_fifo()

    def reset_fifo(self):
        w = self.bus.write_byte_data
        w(self.addr, self.USER_CTRL, 0x04); time.sleep(0.001)  # FIFO_RST
        w(self.addr, self.USER_CTRL, 0x40)                     # FIFO_EN
        self.bus.read_byte_data(self.addr, self.INT_STATUS)    # clear a stale FIFO_OFLOW flag

    def fifo_count(self):
        d = self.bus.read_i2c_block_data(self.addr, self.FIFO_COUNTH, 2)
        return (d[0] << 8) | d[1]

    def temperature_c(self):
        d = self.bus.read_i2c_block_data(self.addr, self.TEMP_OUT_H, 2)
        return self._temp(((d[0] << 8) | d[1]))

    @staticmethod
    def _temp(raw):
        raw = raw - 65536 if raw & 0x8000 else raw
        return raw / 326.8 + 25.0

    def seconds_of_fifo(self):
        """How long the FIFO can buffer at the configured rate before overflowing."""
        return self.FIFO_BYTES / (self.FRAME * self.rate_hz)

    def read_fifo(self):
        """Drain complete frames. Returns (samples, overflow) where samples is a list of
        (ax, ay, az [g], gx, gy, gz [dps], temp [C])."""
        overflow = bool(self.bus.read_byte_data(self.addr, self.INT_STATUS) & 0x10)   # FIFO_OFLOW_INT
        n = self.fifo_count()
        if overflow or n >= self.FIFO_BYTES:
            self.reset_fifo()            # contents are frame-misaligned after an overflow: discard
            return [], True
        n -= n % self.FRAME
        if n == 0:
            return [], overflow
        out = []
        while n > 0:
            chunk = min(n, 18 * self.FRAME)   # keep I2C transactions modest (252 bytes)
            rd = i2c_msg.read(self.addr, chunk)
            self.bus.i2c_rdwr(i2c_msg.write(self.addr, [self.FIFO_R_W]), rd)
            b = list(rd)
            for i in range(0, chunk, self.FRAME):
                v = [(b[i + k] << 8) | b[i + k + 1] for k in range(0, self.FRAME, 2)]
                v = [x - 65536 if x & 0x8000 else x for x in v]
                out.append((v[0] * self.accel_scale, v[1] * self.accel_scale, v[2] * self.accel_scale,
                            v[4] * self.gyro_scale, v[5] * self.gyro_scale, v[6] * self.gyro_scale,
                            self._temp(v[3] & 0xFFFF)))
            n -= chunk
        return out, False

    def rest_check(self, seconds=0.5):
        """Sanity check: with the unit still, |a| must be ~1 g. Returns (mean_g, sd_g, n).
        Catches frame mis-parsing or a wrong scale immediately rather than after a deployment.
        Drains the FIFO every 40 ms so it cannot overflow during the check."""
        import math, statistics, time as _t
        self.reset_fifo()
        samples = []
        t_end = _t.monotonic() + seconds
        while _t.monotonic() < t_end:
            _t.sleep(0.04)
            batch, _ = self.read_fifo()
            samples += batch
        mags = [math.sqrt(a * a + b * b + c * c) for a, b, c, *_ in samples]
        if len(mags) < 10:
            return float("nan"), float("nan"), len(mags)
        return statistics.mean(mags), statistics.pstdev(mags), len(mags)
