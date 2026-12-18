# Security design

Threat model: a stand-alone logger on a test rig, accessed by a directly connected laptop.
No internet. Adversaries: someone with physical access to the Ethernet port, a malicious
USB stick, and operator error.

## Attack surface reduction
- Wi-Fi and Bluetooth disabled at the device-tree level (`disable-wifi`, `disable-bt`) and the
  services masked — they cannot be re-enabled without editing the boot partition.
- Ethernet only, fixed 192.168.7.1/24; nftables default-deny, only 22/80/443 TCP + DHCP in.
- IPv6 off. IP forwarding off. sysctl restrictions on kernel pointers/dmesg.
- SSH: password login for the `logger` account (see trade-offs), no root, no forwarding. Not bound to an address (so the unit stays reachable for diagnosis if the static IP fails); exposure is limited by nftables.
- HDMI audio off; no desktop; Lite image.

## Privilege separation
| Component | User | Privileges |
|-----------|------|------------|
| nginx | www-data | Terminates TLS, enforces basic auth, forwards `X-Remote-User` |
| gunicorn / Flask | envlogger-web | None. Unix socket to daemon; read-only view of `/media/logger` |
| daemon | envlogger | I2C, GPIO, serial devices; write to `/media/logger`, state and log dirs |
| sudo whitelist | root | Exactly: stop USB mount unit, poweroff, `hwclock -r/-w`, `chronyc makestep/burst` |

`tools/check_order.py` asserts every command in `envlogger/priv.py` appears verbatim in the
sudoers file, so the whitelist cannot silently drift.

The daemon validates every control command; the web layer is only a form renderer. Settings
that may be changed remotely are an explicit allow-list (`config.RUNTIME_KEYS`) with
validators; everything else needs a shell and root.

## Web hardening
- TLS 1.2/1.3 only, HSTS, `X-Frame-Options: DENY`, CSP `default-src 'self'`.
- Per-session CSRF token on every POST. `SameSite=Strict`, `Secure`, `HttpOnly` cookies.
- Request bodies capped at 64 kB. Download paths validated against traversal; only the
  session prefix directory is served.

## Data integrity
- Hash-chained audit log (`/var/log/envlogger/audit.jsonl`): every start/stop, setting change,
  receiver reconfiguration, install step and shutdown, with the acting user. `verify` detects
  any edit or deletion. Viewable in the web UI.
- Every session ends with `manifest.sha256`; `meta.json` records version, full config, time
  quality at start and stop, and who started/stopped it.
- USB mounted `noexec,nosuid,nodev`; only a stick labelled `ENVLOG` with vfat/exfat is mounted.
- Optional read-only root (overlayfs) protects the OS from power loss.

## Accepted trade-offs (record any change in CHANGELOG.md)
- The daemon keeps the default capability bounding set (no `CapabilityBoundingSet=`): an empty set
  breaks the sudo helpers. The sudoers whitelist remains the privilege boundary.
- `NoNewPrivileges` is off for the daemon so the sudo whitelist works. Alternative would be a
  separate root helper service; not done in v0.1.0.
- Self-signed certificate; operators must pin/import `cert.pem`.
- HTTP basic auth (single shared or per-user htpasswd). Rotate with
  `sudo htpasswd -B /etc/envlogger/htpasswd logger`.
- SSH accepts passwords rather than keys only, for ease of field use with WinSCP. Mitigated by the
  isolated point-to-point link, `MaxAuthTries 4`, no root login and a strong password. Switch back
  by setting `PasswordAuthentication no` in `system/sshd-envlogger.conf` and adding a key.
- Port 22 open on eth0 for maintenance; close it in `nftables.conf` for hostile sites.
- With overlayfs on, runtime settings and the audit log live in RAM (see build guide).
