"""Web interface (Flask, served by gunicorn behind nginx).

Security model:
  * nginx terminates TLS and enforces HTTP basic auth; it forwards the authenticated
    username in X-Remote-User. This app trusts that header ONLY because it listens on a
    unix socket that nginx alone can reach.
  * Every state-changing request is a POST carrying a per-session CSRF token.
  * The app holds no privileges: it talks to the daemon over the control socket, and the
    daemon validates every command and writes the audit trail with the acting user.
  * Session files are served read-only from the USB mount with path traversal blocked.
"""
import os, secrets, markupsafe
from flask import Flask, abort, flash, redirect, render_template, request, send_from_directory, session, url_for, jsonify

from .. import __version__, config as cfgmod, control
from ..audit import tail as audit_tail, verify as audit_verify

REPO = os.environ.get("ENVLOGGER_HOME", "/opt/envlogger")
SECRET_FILE = os.environ.get("ENVLOGGER_WEB_SECRET", "/var/lib/envlogger/web_secret")

def _secret():
    try:
        with open(SECRET_FILE) as f: return f.read().strip()
    except FileNotFoundError:
        return secrets.token_hex(32)   # dev only; install.sh creates the persistent secret

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = _secret()
app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
                  MAX_CONTENT_LENGTH=64 * 1024)
CFG = cfgmod.load_static()
SOCK = CFG["control"]["socket"]

def actor():
    return "web:" + (request.headers.get("X-Remote-User") or "anonymous")[:32]

def rpc(cmd, args=None):
    return control.call(SOCK, cmd, args, actor=actor())

@app.before_request
def csrf_guard():
    session.setdefault("csrf", secrets.token_urlsafe(32))
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
        abort(400, "CSRF token mismatch")

@app.after_request
def headers(resp):
    resp.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp

@app.context_processor
def inject():
    return {"csrf": session.get("csrf", ""), "version": __version__, "user": actor()[4:]}

def _status_or_none():
    try: return rpc("status"), None
    except Exception as e: return None, str(e)

@app.route("/")
def index():
    st, err = _status_or_none()
    return render_template("index.html", st=st, err=err)

@app.route("/api/status")
def api_status():
    st, err = _status_or_none()
    return jsonify(st or {"error": err})

@app.post("/action/<name>")
def action(name):
    if name not in ("start", "stop", "shutdown", "usb_eject", "sensor_check", "imu_calibrate"):
        abort(404)
    try:
        r = rpc(name); flash(f"{name}: {r}", "ok")
    except Exception as e:
        flash(f"{name} failed: {e}", "err")
    return redirect(url_for("index"))

@app.route("/time")
def time_page():
    try: ts = rpc("time_status"); err = None
    except Exception as e: ts, err = {}, str(e)
    try: presets = rpc("ubx_presets")
    except Exception: presets = []
    return render_template("time.html", ts=ts, err=err, presets=presets)

@app.post("/time/action")
def time_action():
    a = request.form.get("action", "")
    try:
        if a == "set_clock":
            r = rpc("set_clock", {"epoch_s": int(request.form.get("epoch_s", "0"))})
            flash(f"clock set from laptop (moved {r['delta_s']:+.1f} s): rc={r['rc']} {r['out']}", "ok" if r["rc"] == 0 else "err")
            return redirect(url_for("time_page"))
        if a.startswith("ubx:"):
            r = rpc("gps_action", {"preset": a[4:]})
        else:
            r = rpc("time_action", {"action": a})
        flash(f"{a}: rc={r['rc']}\n{r['out']}", "ok" if r["rc"] == 0 else "err")
    except Exception as e:
        flash(f"{a} failed: {e}", "err")
    return redirect(url_for("time_page"))

@app.route("/gps")
def gps_page():
    st, err = _status_or_none()
    return render_template("gps.html", st=st, err=err,
                           gnss_names=["GPS", "SBAS", "GALILEO", "BEIDOU", "QZSS", "GLONASS"],
                           sbas_services=[("auto", "Search all (recommended)"), ("egnos", "EGNOS (Europe)"),
                                          ("waas", "WAAS (North America)"), ("msas", "MSAS (Japan)"), ("gagan", "GAGAN (India)")])

@app.route("/api/gps")
def api_gps():
    try: return jsonify(rpc("gps_detail"))
    except Exception as e: return jsonify({"error": str(e)}), 503

@app.route("/api/gps/receiver")
def api_gps_receiver():
    try: return jsonify(rpc("gps_receiver"))
    except Exception as e: return jsonify({"error": str(e)}), 503

@app.post("/gps/apply")
def gps_apply():
    what = request.form.get("section", "")
    args = {}
    if what == "constellations":
        args["constellations"] = request.form.getlist("gnss")
    elif what == "sbas":
        args["sbas"] = "true" if request.form.get("sbas") == "on" else "false"
        args["sbas_service"] = request.form.get("sbas_service", "auto")
    elif what == "rate":
        args["nav_rate_hz"] = request.form.get("nav_rate_hz", "1")
    else:
        abort(400)
    try:
        r = rpc("gps_apply", args)
        flash(f"receiver updated and saved to flash: enabled {', '.join(r['readback'])}; SBAS {r['sbas']}", "ok")
    except Exception as e:
        flash(f"receiver update failed: {e}", "err")
    return redirect(url_for("gps_page"))

@app.route("/faults")
def faults_page():
    try: f = rpc("faults"); err = None
    except Exception as e: f, err = {"active": [], "table": {}}, str(e)
    hints = {"1": "USB stick: inserted? labelled ENVLOG, exFAT? not full?", "2": "Sensor wiring: IMU Grove lead (white=SDA, yellow=SCL); i2cdetect -y 1",
             "3": "Set the clock from the browser (Time page) or give the GPS sky view", "4": "GPS HAT seated? antenna connected? journalctl -u gpsd -b",
             "5": "Power supply / lead; journalctl -u envlogger -b"}
    cats = {"1": "Storage", "2": "Sensors", "3": "Time", "4": "GPS", "5": "System"}
    return render_template("faults.html", active=f["active"], table=f["table"], hints=hints, cats=cats, err=err)

@app.route("/api/faults")
def api_faults():
    try: return jsonify(rpc("faults")["active"])
    except Exception as e: return jsonify({"error": str(e)}), 503

@app.route("/settings")
def settings():
    st, err = _status_or_none()
    keys = sorted(cfgmod.RUNTIME_KEYS)
    return render_template("settings.html", st=st, err=err, keys=keys)

@app.post("/settings")
def settings_post():
    key = request.form.get("key", "")
    if key not in cfgmod.RUNTIME_KEYS: abort(400)
    value = request.form.get("value", "")
    if request.form.get("type") == "bool":
        value = "true" if request.form.get("value") == "on" else "false"
    try:
        r = rpc("set_setting", {"key": key, "value": value}); flash(f"{r['key']} = {r['value']}", "ok")
    except Exception as e:
        flash(f"could not set {key}: {e}", "err")
    return redirect(url_for("settings"))

@app.route("/sessions")
def sessions():
    try: rows = rpc("sessions"); err = None
    except Exception as e: rows, err = [], str(e)
    return render_template("sessions.html", rows=rows, err=err)

@app.route("/sessions/<name>")
def session_files(name):
    root = CFG["storage"]["mount_point"]
    if "/" in name or ".." in name or not name.startswith(CFG["logging"]["session_prefix"]): abort(404)
    p = os.path.join(root, name)
    if not os.path.isdir(p): abort(404)
    files = sorted((f, os.path.getsize(os.path.join(p, f))) for f in os.listdir(p) if os.path.isfile(os.path.join(p, f)))
    return render_template("session_files.html", name=name, files=files)

@app.route("/sessions/<name>/<path:fname>")
def session_download(name, fname):
    root = CFG["storage"]["mount_point"]
    if "/" in name or ".." in name or ".." in fname or "/" in fname: abort(404)
    return send_from_directory(os.path.join(root, name), fname, as_attachment=True)

@app.route("/audit")
def audit():
    path = CFG["control"]["audit_log"]
    try: ok, msg = audit_verify(path)
    except FileNotFoundError: ok, msg = False, "no audit log yet"
    return render_template("audit.html", rows=list(reversed(audit_tail(path, 300))), ok=ok, msg=msg)

@app.route("/docs/<name>")
def docs(name):
    files = {"changelog": "CHANGELOG.md", "guide": "docs/BUILD_GUIDE.md", "security": "docs/SECURITY.md",
             "bom": "docs/BOM.md", "sop": "docs/SOP.md", "sop-time": "docs/SOP_TIME.md", "quickstart": "docs/QUICK_START.md", "gps-first-boot": "docs/GPS_FIRST_BOOT.md", "wiring": "docs/WIRING_GUIDE.md", "faults": "docs/FAULT_CODES.md"}
    if name not in files: abort(404)
    try:
        with open(os.path.join(REPO, files[name])) as f: text = f.read()
    except FileNotFoundError:
        text = "(not generated yet)"
    return render_template("doc.html", title=files[name], text=text)
