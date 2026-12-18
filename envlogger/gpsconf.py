"""Boot-time receiver configuration (envlogger-gpsconf.service, gps profile).

Runs after gpsd is up, waits for the receiver to answer, applies the declared constellation/
SBAS/rate configuration, saves it to the module's flash and records the outcome in the audit
log. Idempotent: applying the same configuration again is harmless. Exit 0 even on failure so
the boot is never held up; the GPS page shows the read-back state regardless.
"""
import sys, time
from . import config as cfgmod, ubx
from .audit import Audit

def _write_status(cfg, ok, detail):
    import json, os
    p = os.path.join(os.path.dirname(cfg["control"]["socket"]), "gpsconf.json")
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f: json.dump({"ok": ok, "detail": detail, "ts": time.time()}, f)
    except OSError: pass

def main():
    cfg = cfgmod.load()
    if not cfg["gps"]["enabled"]:
        print("gps profile disabled - nothing to do"); return 0
    audit = Audit(cfg["control"]["audit_log"])
    # wait up to 90 s for gpsd + receiver
    for attempt in range(18):
        v = ubx.poll_version()
        if v["raw_rc"] == 0 and (v["module"] or v["firmware"]): break
        time.sleep(5)
    else:
        audit.record("gpsconf", "receiver_config", {"error": "receiver not answering via gpsd"}, "failed")
        _write_status(cfg, False, "receiver not answering via gpsd"); print("receiver not answering"); return 0
    ok, detail = ubx.apply(cfg["gps"], save=True)
    audit.record("gpsconf", "receiver_config", {"module": v["module"], "firmware": v["firmware"], **detail}, "ok" if ok else "failed")
    _write_status(cfg, ok, detail.get("out", "")[-200:])
    print("applied" if ok else "apply FAILED", detail["wanted"], "->", detail["readback"], "sbas", detail["sbas_readback"])
    return 0

if __name__ == "__main__":
    sys.exit(main())
