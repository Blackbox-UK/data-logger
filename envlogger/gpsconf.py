"""Boot-time receiver configuration (envlogger-gpsconf.service, gps profile).

Runs after gpsd is up, waits for the receiver to answer, applies the declared constellation/
SBAS/rate configuration, saves it to the module's flash and records the outcome in the audit
log. Idempotent: applying the same configuration again is harmless. Exit 0 even on failure so
the boot is never held up; the GPS page shows the read-back state regardless.
"""
import sys, time
from . import config as cfgmod, ubx
from .audit import Audit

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
        print("receiver not answering"); return 0
    ok, detail = ubx.apply(cfg["gps"], save=True)
    audit.record("gpsconf", "receiver_config", {"module": v["module"], "firmware": v["firmware"], **detail}, "ok" if ok else "failed")
    print("applied" if ok else "apply FAILED", detail["wanted"], "->", detail["readback"], "sbas", detail["sbas_readback"])
    return 0

if __name__ == "__main__":
    sys.exit(main())
