#!/usr/bin/env python3
"""retime.py - apply the operator's noted wall-clock time(s) to a session recorded on a unit
with no GPS/RTC (time_profile = sysclock). Runs on the laptop; needs only Python 3.8+.

    python retime.py SESSION_DIR --start "2026-09-09 14:32:00" [--stop "2026-09-09 16:05:30"] [--tz +01:00]

--start  wall-clock time the operator noted when pressing the RUN button (session start).
--stop   optional: time noted at the STOP press. With both, the tool also corrects clock drift
         linearly between the two points (Pi crystal drifts ~2-3 s/day).
--tz     UTC offset of the noted times (default +00:00 = UTC). BST is +01:00.

Original files are never modified. Output goes to SESSION_DIR/retimed/ with corrected
`utc` and `unix_ns` columns, plus TIMING_CORRECTION.json describing the correction, and a
manifest.sha256 for the corrected files.
"""
import argparse, csv, datetime as dt, hashlib, json, os, sys

def parse_time(s, tz):
    sign = -1 if tz.startswith("-") else 1
    h, m = tz.lstrip("+-").split(":")
    off = dt.timedelta(hours=int(h), minutes=int(m)) * sign
    t = dt.datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone(off))
    return int(t.timestamp() * 1_000_000_000)

def iso(ns):
    return dt.datetime.fromtimestamp(ns // 1_000_000_000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{ns % 1_000_000_000:09d}Z"

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("session"); ap.add_argument("--start", required=True); ap.add_argument("--stop")
    ap.add_argument("--tz", default="+00:00"); ap.add_argument("--note", default="")
    a = ap.parse_args()
    meta = json.load(open(os.path.join(a.session, "meta.json")))
    if meta.get("time_profile", "sysclock") != "sysclock":
        print("This session has GPS time (time_profile=gps); retiming is not needed."); return 1
    rec_start, rec_stop = meta["start_unix_ns"], meta.get("stop_unix_ns")
    true_start = parse_time(a.start, a.tz)
    offset_start = true_start - rec_start
    scale = 1.0
    if a.stop:
        if not rec_stop: print("meta.json has no stop time; ignoring --stop"); a.stop = None
        else:
            true_stop = parse_time(a.stop, a.tz)
            scale = (true_stop - true_start) / (rec_stop - rec_start)
    def fix(ns):
        return int(true_start + (ns - rec_start) * scale)
    out = os.path.join(a.session, "retimed"); os.makedirs(out, exist_ok=True)
    done = {}
    for name in sorted(os.listdir(a.session)):
        if not name.endswith(".csv"): continue
        with open(os.path.join(a.session, name), newline="") as f, open(os.path.join(out, name), "w", newline="") as g:
            r, w = csv.reader(f), csv.writer(g)
            hdr = next(r); w.writerow(hdr)
            cols = {h: i for i, h in enumerate(hdr)}
            ns_cols = [i for h, i in cols.items() if h.startswith("unix_ns")]
            utc_cols = [(cols[u], cols[u.replace("utc", "unix_ns")]) for u in cols if u.startswith("utc") and u.replace("utc", "unix_ns") in cols]
            n = 0
            for row in r:
                for i in ns_cols:
                    if row[i]: row[i] = str(fix(int(row[i])))
                for ui, ni in utc_cols:
                    if row[ni]: row[ui] = iso(int(row[ni]))
                w.writerow(row); n += 1
        done[name] = n
    corr = {"session": os.path.basename(os.path.abspath(a.session)), "recorded_start_unix_ns": rec_start,
            "recorded_stop_unix_ns": rec_stop, "operator_start": a.start, "operator_stop": a.stop, "tz": a.tz,
            "offset_at_start_s": offset_start / 1e9, "drift_scale": scale,
            "drift_ppm": (scale - 1) * 1e6 if a.stop else None,
            "time_source_recorded": meta.get("time_at_start", {}).get("source"), "note": a.note,
            "applied_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "rows": done}
    json.dump(corr, open(os.path.join(out, "TIMING_CORRECTION.json"), "w"), indent=2)
    with open(os.path.join(out, "manifest.sha256"), "w") as m:
        for name in sorted(os.listdir(out)):
            if name == "manifest.sha256": continue
            h = hashlib.sha256(open(os.path.join(out, name), "rb").read()).hexdigest(); m.write(f"{h}  {name}\n")
    print(f"offset applied at start: {offset_start/1e9:+.1f} s" + (f", drift {corr['drift_ppm']:+.1f} ppm" if a.stop else ""))
    print(f"corrected files in {out}: {', '.join(done)}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
