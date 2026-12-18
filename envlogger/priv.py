"""The only place privileged commands are run. Everything goes through sudo with a
fixed argument list matched by /etc/sudoers.d/envlogger. No user input is ever
interpolated into a command; callers pick from the whitelist by name."""
import subprocess

COMMANDS = {
    "usb_unmount":      ["/usr/bin/systemctl", "stop", "envlogger-usb.service"],
    "poweroff":         ["/usr/bin/systemctl", "poweroff"],
    "rtc_read":         ["/usr/sbin/hwclock", "-r", "--utc"],
    "rtc_write":        ["/usr/sbin/hwclock", "-w", "--utc"],
    "chrony_makestep":  ["/usr/bin/chronyc", "makestep"],
    "chrony_burst":     ["/usr/bin/chronyc", "burst", "4/4"],
    "fake_hwclock_save": ["/usr/sbin/fake-hwclock", "save"],
}

def set_clock(epoch_s: int, timeout=10):
    """Set the system clock (sysclock profile). The only privileged command with an argument;
    it is built here from a validated integer so sudoers can match /usr/bin/date -u -s @[0-9]*."""
    epoch_s = int(epoch_s)
    if not (1_700_000_000 < epoch_s < 4_000_000_000):
        raise ValueError("epoch out of range")
    try:
        cp = subprocess.run(["sudo", "-n", "/usr/bin/date", "-u", "-s", f"@{epoch_s}"],
                            capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, f"set_clock: {e}"
    if cp.returncode == 0:
        run("fake_hwclock_save")
    return cp.returncode, (cp.stdout + cp.stderr).strip()

def run(name, timeout=15):
    if name not in COMMANDS:
        raise KeyError(f"unknown privileged command {name!r}")
    try:
        cp = subprocess.run(["sudo", "-n", *COMMANDS[name]], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, f"{name}: {e}"
    return cp.returncode, (cp.stdout + cp.stderr).strip()

# ubxtool talks to the receiver *through gpsd* (no root needed). Presets are fixed arg lists.
UBX_ENV = {"UBXOPTS": "-P 18"}   # u-blox M8 protocol version
UBX_PRESETS = {
    "poll_version":     ["-p", "MON-VER"],
    "poll_config":      ["-p", "CFG-GNSS", "-p", "CFG-RATE", "-p", "CFG-TP5"],
    "gnss_gps_glonass": ["-e", "GPS", "-e", "GLONASS", "-d", "GALILEO", "-d", "BEIDOU"],
    "gnss_gps_galileo": ["-e", "GPS", "-e", "GALILEO", "-d", "GLONASS", "-d", "BEIDOU"],
    "gnss_gps_galileo_glonass": ["-e", "GPS", "-e", "GALILEO", "-e", "GLONASS", "-d", "BEIDOU"],
    "sbas_on":          ["-e", "SBAS"],
    "sbas_off":         ["-d", "SBAS"],
    "rate_1hz":         ["-p", "RATE,1000,1"],
    "rate_5hz":         ["-p", "RATE,200,1"],
    "save_to_flash":    ["-p", "SAVE"],
    "hotstart":         ["-p", "HOTBOOT"],
    "coldstart":        ["-p", "COLDBOOT"],
}

def ubxtool(preset, timeout=20):
    if preset not in UBX_PRESETS:
        raise KeyError(f"unknown ubxtool preset {preset!r}")
    import os
    env = dict(os.environ, **UBX_ENV)
    try:
        cp = subprocess.run(["/usr/bin/ubxtool", "-w", "2", *UBX_PRESETS[preset]],
                            capture_output=True, text=True, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, f"ubxtool: {e}"
    return cp.returncode, (cp.stdout + cp.stderr).strip()[-4000:]
