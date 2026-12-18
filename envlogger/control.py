"""Unix-socket JSON control API between the daemon (server) and the web UI (client).

Request:  {"cmd": "...", "args": {...}, "actor": "web:alice"}
Response: {"ok": true, "result": ...} | {"ok": false, "error": "..."}
Socket is 0660, group envlogger; the web worker runs in that group.
"""
import grp, json, os, socket, socketserver, threading

MAX_REQ = 64 * 1024

class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        data = self.rfile.readline(MAX_REQ)
        try:
            req = json.loads(data)
            if not isinstance(req, dict) or "cmd" not in req: raise ValueError("bad request")
            result = self.server.dispatch(req["cmd"], req.get("args") or {}, str(req.get("actor", "unknown"))[:64])
            resp = {"ok": True, "result": result}
        except Exception as e:  # noqa: BLE001 - report to client, never crash the daemon
            resp = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        self.wfile.write((json.dumps(resp, default=str) + "\n").encode())

class ControlServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True
    def __init__(self, path, dispatch, group="envlogger"):
        if os.path.exists(path): os.unlink(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        super().__init__(path, _Handler)
        self.dispatch = dispatch
        try:
            os.chown(path, -1, grp.getgrnam(group).gr_gid)
        except (KeyError, PermissionError):
            pass
        os.chmod(path, 0o660)
        self._thread = threading.Thread(target=self.serve_forever, name="control", daemon=True)
        self._thread.start()

def call(path, cmd, args=None, actor="web", timeout=30):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(path)
        s.sendall((json.dumps({"cmd": cmd, "args": args or {}, "actor": actor}) + "\n").encode())
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk: break
            buf += chunk
    resp = json.loads(buf)
    if not resp.get("ok"):
        raise RuntimeError(resp.get("error", "unknown error"))
    return resp.get("result")
