#!/usr/bin/env python3
"""Static analysis of ordering.

1. Install order: every `run_step X` in scripts/install.sh must come after all of X's
   `requires` that are also automated steps; manual steps must not appear in install.sh;
   every automated step in steps.toml must appear exactly once; no dependency cycles.
2. Service start-up order: parses After=/Requires=/Wants= from system/*.service and
   asserts the constraints in REQUIRED_ORDER; detects cycles.
3. Cross-file consistency: sudoers commands == priv.py commands; udev-referenced unit exists;
   config.txt overlays reference the GPIOs used in envlogger.toml.
Exit code 0 = all good. Used by gen_build_guide.py and release.sh.
"""
import re, sys, tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_ORDER = [  # (unit, must be After= these)
    ("envlogger.service", ["gpsd.service", "chrony.service", "local-fs.target", "envlogger-gpsconf.service"]),
    ("envlogger-gpsconf.service", ["gpsd.service"]),
    ("envlogger-web.service", ["envlogger.service"]),
]
REQUIRED_REQUIRES = [("envlogger-web.service", "envlogger.service")]

def topo(nodes, edges):
    """edges: node -> set(prerequisites). Returns order or raises on cycle."""
    order, seen, temp = [], set(), set()
    def visit(n):
        if n in seen: return
        if n in temp: raise ValueError(f"cycle through {n}")
        temp.add(n)
        for p in sorted(edges.get(n, ())): visit(p)
        temp.discard(n); seen.add(n); order.append(n)
    for n in sorted(nodes): visit(n)
    return order

def load_steps():
    data = tomllib.loads((ROOT / "tools/steps.toml").read_text())["step"]
    ids = [s["id"] for s in data]
    assert len(ids) == len(set(ids)), "duplicate step ids"
    return data

def check_install_order(steps, problems):
    by_id = {s["id"]: s for s in steps}
    edges = {s["id"]: set(s["requires"]) for s in steps}
    for s in steps:
        for r in s["requires"]:
            if r not in by_id: problems.append(f"step {s['id']} requires unknown step {r}")
    try: topo(list(by_id), edges)
    except ValueError as e: problems.append(f"steps.toml: {e}")
    script = (ROOT / "scripts/install.sh").read_text()
    ran = re.findall(r"^run_step\s+(\S+)", script, re.M)
    defined = set(re.findall(r"^step_(\w+)\(\)", script, re.M))
    automated = [s["id"] for s in steps if not s.get("manual")]
    for sid in automated:
        if ran.count(sid) != 1: problems.append(f"install.sh must run automated step '{sid}' exactly once (found {ran.count(sid)})")
        if sid not in defined: problems.append(f"install.sh has no function step_{sid}")
    for sid in ran:
        if sid not in by_id: problems.append(f"install.sh runs undeclared step '{sid}'")
        elif by_id[sid].get("manual"): problems.append(f"install.sh runs manual step '{sid}'")
    pos = {sid: i for i, sid in enumerate(ran)}
    for sid in ran:
        for r in by_id.get(sid, {}).get("requires", []):
            if r in pos and pos[r] > pos[sid]:
                problems.append(f"install.sh runs '{sid}' before its prerequisite '{r}'")
    return ran

def parse_units():
    units = {}
    for p in sorted((ROOT / "system").glob("*.service")):
        txt = p.read_text()
        def field(name):
            vals = []
            for m in re.finditer(rf"^{name}=(.*)$", txt, re.M): vals += m.group(1).split()
            return vals
        units[p.name] = {"after": field("After"), "requires": field("Requires"), "wants": field("Wants"),
                         "description": (field("Description") or [""]) and re.search(r"^Description=(.*)$", txt, re.M).group(1)}
    return units

def check_services(units, problems):
    for unit, musts in REQUIRED_ORDER:
        for m in musts:
            if m not in units.get(unit, {}).get("after", []): problems.append(f"{unit} must have After={m}")
    for unit, req in REQUIRED_REQUIRES:
        if req not in units.get(unit, {}).get("requires", []): problems.append(f"{unit} must Require {req}")
    edges = {u: set(x for x in d["after"] if x in units) for u, d in units.items()}
    try: return topo(list(units), edges)
    except ValueError as e: problems.append(f"service dependency {e}"); return []

def check_consistency(problems):
    for u in sorted((ROOT / "system").glob("*.service")):
        for i, line in enumerate(u.read_text().splitlines(), 1):
            if re.match(r"^[A-Za-z]+=.*\s#", line): problems.append(f"{u.name}:{i}: trailing comment on a unit value line (systemd does not support these)")
    sud = (ROOT / "system/sudoers-envlogger").read_text()
    priv = (ROOT / "envlogger/priv.py").read_text()
    for m in re.finditer(r'\["(/usr/[^"]+)",\s*((?:"[^"]*",?\s*)+)\]', priv):
        cmd = m.group(1) + " " + " ".join(re.findall(r'"([^"]*)"', m.group(2)))
        if cmd.strip() not in sud: problems.append(f"priv.py command not in sudoers: {cmd.strip()}")
    udev = (ROOT / "system/99-envlogger-usb.rules").read_text()
    for u in re.findall(r"SYSTEMD_WANTS\+=\"([^\"]+)\"", udev) + re.findall(r"stop (\S+\.service)", udev):
        if not (ROOT / "system" / u).exists(): problems.append(f"udev references missing unit {u}")
    cfg = tomllib.loads((ROOT / "config/envlogger.toml").read_text())
    boot = (ROOT / "system/config-envlogger.txt").read_text() + (ROOT / "system/config-envlogger-gps.txt").read_text()
    # the RTC fragment is templated; substitute so its pins count as reserved
    rtc = (ROOT / "system/config-envlogger-rtc.txt").read_text().replace("@SDA@", str(cfg["rtc"]["sda_gpio"])).replace("@SCL@", str(cfg["rtc"]["scl_gpio"]))
    boot += rtc.replace("i2c_gpio_sda=", "gpiopin=").replace("i2c_gpio_scl=", "gpiopin=")
    names = ("button", "led_red", "led_yellow", "led_green", "led_blue")
    pins = {k: cfg["gpio"][k] for k in names}
    pins.update({"dht22": cfg["dht22"]["gpio"], "rtc_sda": cfg["rtc"]["sda_gpio"], "rtc_scl": cfg["rtc"]["scl_gpio"],
                 "lockout_key": cfg["lockout"]["gpio"]})
    seen = {}
    for n, g in pins.items():
        if g in seen: problems.append(f"GPIO{g} assigned to both {seen[g]} and {n} in envlogger.toml")
        seen[g] = n
    # pins owned by buses/HAT: I2C1, UART, PPS, HAT EEPROM, plus every overlay gpiopin= in the boot
    # fragments. The DHT22 and RTC pins appear in both the TOML and an overlay on purpose.
    hat_or_bus = {0, 1, 2, 3, 8, 9, 14, 15, 18}   # 8/9 = UART4 to the TFT43 on the Pi 4
    # the TFT43 is on USB: its udev symlink must exist in the rules and match the config
    rules = (ROOT / "system/99-envlogger-usb.rules").read_text()
    port = cfg["display"]["port"].rsplit("/", 1)[-1]
    if f'SYMLINK+="{port}"' not in rules: problems.append(f"display.port {cfg['display']['port']} has no SYMLINK rule in 99-envlogger-usb.rules")
    svc = (ROOT / "system/envlogger.service").read_text()
    if "char-ttyUSB" not in svc: problems.append("envlogger.service must DeviceAllow char-ttyUSB for the TFT adapter")
    if "char-ttyAMA" not in svc: problems.append("envlogger.service must DeviceAllow char-ttyAMA for UART4 (Pi 4 TFT link)")
    if "dtoverlay=uart4" not in boot: problems.append("config-envlogger.txt must enable uart4 under [pi4] for the TFT43")
    if 'KERNELS=="fe201800.serial"' not in rules: problems.append("udev must map UART4 (fe201800.serial) to the display symlink")
    if "spidev" in svc or "dtparam=spi=on" in boot: problems.append("SPI leftovers: the OLED was removed in 0.9.0")
    overlay_pins = {int(x) for x in re.findall(r"gpiopin=(\d+)", boot)} | {cfg["rtc"]["sda_gpio"], cfg["rtc"]["scl_gpio"]}
    declared_twice_ok = {cfg["dht22"]["gpio"], cfg["rtc"]["sda_gpio"], cfg["rtc"]["scl_gpio"]}
    for n, g in pins.items():
        if g in hat_or_bus: problems.append(f"GPIO{g} ({n}) is a bus/HAT pin")
        if g in overlay_pins and g not in declared_twice_ok: problems.append(f"GPIO{g} ({n}) is also claimed by a boot overlay")
    if "gpiopin=18" not in boot: problems.append("pps-gpio overlay must use GPIO18 (HAT time pulse)")
    m = re.search(r"dtoverlay=dht11,gpiopin=(\d+)", boot)
    if cfg["dht22"]["enabled"] and (not m or int(m.group(1)) != cfg["dht22"]["gpio"]):
        problems.append("dht22.gpio in envlogger.toml must match dtoverlay=dht11,gpiopin= in config-envlogger.txt")
    # set_clock's sudo line is built separately; make sure sudoers carries it
    if "/usr/bin/date -u -s @[0-9]*" not in sud: problems.append("sudoers missing the set_clock date command")
    # profile-conditional install steps must read the profile
    inst = (ROOT / "scripts/install.sh").read_text()
    if 'PROFILE=' not in inst or inst.count('"$PROFILE" = gps') < 4: problems.append("install.sh must branch on $PROFILE in packages/boot/time/enable steps")

def main():
    problems = []
    steps = load_steps()
    ran = check_install_order(steps, problems)
    units = parse_units()
    order = check_services(units, problems)
    check_consistency(problems)
    for p in problems: print("PROBLEM:", p)
    print(f"install order: {' -> '.join(ran)}")
    print(f"service order: {' -> '.join(order)}")
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0

if __name__ == "__main__":
    sys.exit(main())
