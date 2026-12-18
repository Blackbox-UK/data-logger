"""Append-only, hash-chained audit trail (JSON lines).

Each record carries the SHA-256 of the previous record, so deleting or editing any
record breaks the chain. verify() walks the file and reports the first break.
"""
import hashlib, json, os, threading, time

GENESIS = "0" * 64

def _canon(rec):
    return json.dumps(rec, sort_keys=True, separators=(",", ":"))

class Audit:
    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._prev = self._last_hash()

    def _last_hash(self):
        try:
            last = None
            with open(self.path) as f:
                for line in f:
                    if line.strip(): last = line
            return json.loads(last)["hash"] if last else GENESIS
        except FileNotFoundError:
            return GENESIS

    def record(self, actor, action, detail=None, outcome="ok"):
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "ts_ns": time.time_ns(), "actor": actor, "action": action,
               "outcome": outcome, "detail": detail or {}}
        with self._lock:
            rec["prev"] = self._prev
            rec["hash"] = hashlib.sha256(_canon(rec).encode()).hexdigest()
            with open(self.path, "a") as f:
                f.write(_canon(rec) + "\n")
                f.flush(); os.fsync(f.fileno())
            self._prev = rec["hash"]
        return rec

def verify(path):
    prev, n = GENESIS, 0
    with open(path) as f:
        for i, line in enumerate(f, 1):
            if not line.strip(): continue
            rec = json.loads(line)
            h = rec.pop("hash")
            if rec.get("prev") != prev:
                return False, f"chain break at line {i}: prev mismatch"
            if hashlib.sha256(_canon(rec).encode()).hexdigest() != h:
                return False, f"hash mismatch at line {i}"
            prev, n = h, n + 1
    return True, f"{n} records verified"

def tail(path, n=200):
    try:
        with open(path) as f:
            lines = [l for l in f if l.strip()]
        return [json.loads(l) for l in lines[-n:]]
    except FileNotFoundError:
        return []

if __name__ == "__main__":  # CLI: python3 -m envlogger.audit <path> <actor> <action> [json-detail]
    import sys
    if len(sys.argv) >= 4:
        det = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
        print(Audit(sys.argv[1]).record(sys.argv[2], sys.argv[3], det)["hash"])
    elif len(sys.argv) == 3 and sys.argv[2] == "verify":
        ok, msg = verify(sys.argv[1]); print(msg); sys.exit(0 if ok else 1)
    else:
        print("usage: audit.py <path> <actor> <action> [detail-json] | audit.py <path> verify")
