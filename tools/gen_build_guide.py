#!/usr/bin/env python3
"""Generate docs/BUILD_GUIDE.md from the repository state. Fails if check_order.py fails."""
import io, contextlib, re, sys, time, tomllib
from pathlib import Path
import jinja2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT))
import check_order  # noqa: E402

PI_USER = "logger"   # the Pi OS login account created in Raspberry Pi Imager

# BCM GPIO -> physical header pin
PIN = {2: 3, 3: 5, 4: 7, 14: 8, 15: 10, 17: 11, 18: 12, 27: 13, 22: 15, 23: 16, 24: 18, 10: 19, 9: 21, 25: 22,
       11: 23, 8: 24, 7: 26, 0: 27, 1: 28, 5: 29, 6: 31, 12: 32, 13: 33, 19: 35, 16: 36, 26: 37, 20: 38, 21: 40}

def main():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = check_order.main()
    report = buf.getvalue().strip()
    if rc != 0:
        print(report); print("REFUSING to generate guide: ordering problems"); return 1
    version = (ROOT / "VERSION").read_text().strip()
    cfg = tomllib.loads((ROOT / "config/envlogger.toml").read_text())
    profile = "gps" if cfg["gps"]["enabled"] else "sysclock"
    from envlogger import config as cfgmod
    steps = check_order.load_steps()
    for st in steps: st["body"] = st["body"].replace("<user>", PI_USER)
    by_id = {s["id"]: s for s in steps}
    # Presentation order = the real install.sh order for automated steps (already verified
    # against the dependency graph), with manual steps inserted at the earliest point where
    # everything they require has been done.
    ran = re.findall(r"^run_step\s+(\S+)", (ROOT / "scripts/install.sh").read_text(), re.M)
    manual = [s for s in steps if s.get("manual")]
    ordered, placed = [], set()
    def flush_manual():
        progressed = True
        while progressed:
            progressed = False
            for m in sorted(manual, key=lambda x: (x["phase"], steps.index(x))):
                if m["id"] not in placed and all(r in placed for r in m["requires"]):
                    ordered.append(m); placed.add(m["id"]); progressed = True
    for sid in ran:
        # manual steps that an automated step depends on must come first
        flush_manual()
        ordered.append(by_id[sid]); placed.add(sid)
    flush_manual()
    ordered += [s for s in steps if s["id"] not in placed]
    units = check_order.parse_units()
    changelog = (ROOT / "CHANGELOG.md").read_text()
    m = re.search(rf"^## \[{re.escape(version)}\].*?(?=^## \[|\Z)", changelog, re.S | re.M)
    if not m:
        print(f"REFUSING: CHANGELOG.md has no entry for version {version}"); return 1
    storage_doc = (ROOT / "envlogger/storage.py").read_text().split('"""')[1].split("Layout:")[1].split("Every row")[0]
    bom = (ROOT / "docs/BOM.md").read_text().split("\n", 1)[1]
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ROOT / "tools")), autoescape=False, keep_trailing_newline=True)
    out = env.get_template("build_guide.md.j2").render(
        version=version, generated=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), cfg=cfg,
        pin=lambda g: PIN.get(g, "?"), pi_user=PI_USER, profile=profile, steps=ordered, units=units, bom=bom.strip(),
        runtime_keys=sorted(cfgmod.RUNTIME_KEYS), runtime_values={k: cfgmod.get(cfg, k) for k in cfgmod.RUNTIME_KEYS},
        storage_doc="```\n" + storage_doc.strip("\n") + "\n```", changelog_entry=m.group(0).strip(),
        check_summary=report.splitlines()[-1] + "; " + "; ".join(report.splitlines()[:-1]))
    (ROOT / "docs/BUILD_GUIDE.md").write_text(out)
    # ---- deployment guide: procedure + every script/config inlined ----
    prompts = {"install_packages": "apt runs for a few minutes.", "create_users": "silent",
               "install_app": "silent; keeps an existing /etc/envlogger/envlogger.toml",
               "boot_config": "silent; edits config.txt and cmdline.txt", "time_services": "silent",
               "usb_automount": "silent", "sudoers": "`visudo -c` prints the parsed file OK",
               "web": "**Prompts:** `Web UI username:` then `New password:` twice (this is the browser login, separate from the `logger` account)",
               "systemd_enable": "prints created symlinks", "network_static": "lists NetworkManager profiles; states the new address applies at reboot",
               "firewall": "silent; `sshd -t` and `nft -c` validate the files; then the *Install complete* box"}
    auto = [dict(by_id[sid], prompt=prompts.get(sid, "")) for sid in ran]
    inline = ["scripts/install.sh", "scripts/verify.sh", "scripts/deploy.sh", "scripts/prepare-usb.sh",
              "scripts/update.sh", "scripts/netcheck.sh", "tools/retime.py", "config/envlogger.toml"] + sorted(str(p.relative_to(ROOT)) for p in (ROOT / "system").iterdir())
    files = [(f, (ROOT / f).read_text().rstrip()) for f in inline]
    def lang(path):
        return {"py": "python", "sh": "bash", "toml": "toml", "conf": "", "service": "ini", "rules": "", "txt": "", "nmconnection": "ini", "default": "bash"}.get(path.rsplit(".", 1)[-1], "")
    out2 = env.get_template("deployment_guide.md.j2").render(
        version=version, generated=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), cfg=cfg,
        pin=lambda g: PIN.get(g, "?"), pi_user=PI_USER, profile=profile, auto_steps=auto, files=files, lang=lang,
        runtime_keys=sorted(cfgmod.RUNTIME_KEYS), runtime_values={k: cfgmod.get(cfg, k) for k in cfgmod.RUNTIME_KEYS})
    (ROOT / "docs/DEPLOYMENT_GUIDE.md").write_text(out2)
    out3 = env.get_template("wiring_guide.md.j2").render(
        version=version, generated=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), cfg=cfg, pin=lambda g: PIN.get(g, "?"))
    (ROOT / "docs/WIRING_GUIDE.md").write_text(out3)
    from envlogger import faults as _faults
    fc = ["# envlogger — Fault codes", "", f"*Firmware {version} · generated from `envlogger/faults.py`; do not edit by hand.*", "",
          "Shown on the TFT front panel, the web **Faults** page, `events.log` and the audit log. The first digit is the category",
          "(1 storage · 2 sensors · 3 time · 4 GPS · 5 system). The red FAULT LED is lit whenever a FAULT-class code is",
          "active - it says *read the display or the Faults page*, nothing more.",
          "**FAULT** in categories 1, 2 and 5 blocks starting a session; a category-4 FAULT does not (time stays",
          "RTC-quality). **WARN** and **INFO** never stop logging.", "",
          _faults.table_markdown(), "",
          "## What to do, by category",
          "| Category | First thing to check |", "|---|---|",
          "| 1 Storage | stick in? labelled ENVLOG, exFAT? not full? |",
          "| 2 Sensors | IMU Grove lead (white=SDA, yellow=SCL), then `i2cdetect -y 1` |",
          "| 3 Time | set the clock from the browser, or give the GPS sky |",
          "| 4 GPS | HAT seated, antenna connected, `journalctl -u gpsd -b` |",
          "| 5 System | power supply; web Faults page; `journalctl -u envlogger -b` |", ""]
    (ROOT / "docs/FAULT_CODES.md").write_text("\n".join(fc))
    print(report); print(f"wrote docs/BUILD_GUIDE.md, docs/DEPLOYMENT_GUIDE.md and docs/WIRING_GUIDE.md for v{version}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
