#!/usr/bin/env bash
# envlogger installer - idempotent. Run as root from /opt/envlogger.
# Each step is a function named step_<id>; ids match tools/steps.toml and the order below is
# checked by tools/check_order.py against the declared dependencies.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }
# Survive an SSH disconnect: ignore hangup and log everything, so the install always finishes
# and you can read what happened in /var/log/envlogger/install.log afterwards.
trap '' HUP PIPE
mkdir -p /var/log/envlogger
exec > >(tee -a --output-error=warn /var/log/envlogger/install.log) 2>&1
echo "===== envlogger install $(date -u '+%Y-%m-%dT%H:%M:%SZ') ====="
[ "$HERE" = "/opt/envlogger" ] || echo "WARNING: expected to run from /opt/envlogger (got $HERE)"
VERSION="$(cat "$HERE/VERSION")"
PI_USER=logger
if [ "${SUDO_USER:-}" != "$PI_USER" ]; then echo "WARNING: expected to be run as: sudo ./scripts/install.sh from the '$PI_USER' account (got '${SUDO_USER:-root}')"; fi
id "$PI_USER" &>/dev/null || { echo "ERROR: Pi account '$PI_USER' does not exist - create it in Raspberry Pi Imager (see DEPLOYMENT_GUIDE Part 2)"; exit 1; }
BOOT=/boot/firmware; [ -d $BOOT ] || BOOT=/boot
AUDIT=/var/log/envlogger/audit.jsonl
# Build profile from the *installed* config if present (so re-runs honour edits), else the repo default.
CFG=/etc/envlogger/envlogger.toml; [ -f $CFG ] || CFG="$HERE/config/envlogger.toml"
PROFILE="$(python3 -c "import tomllib,sys;print('gps' if tomllib.load(open(sys.argv[1],'rb'))['gps']['enabled'] else 'sysclock')" "$CFG")"
echo "Build profile: $PROFILE  (set [gps] enabled in $CFG to change)"
read -r RTC_EN RTC_CHIP RTC_SDA RTC_SCL < <(python3 -c "import tomllib,sys;r=tomllib.load(open(sys.argv[1],'rb')).get('rtc',{});print(int(bool(r.get('enabled'))),r.get('chip','ds3231'),r.get('sda_gpio',12),r.get('scl_gpio',13))" "$CFG")
echo "Battery RTC: $([ "$RTC_EN" = 1 ] && echo "$RTC_CHIP on GPIO$RTC_SDA/$RTC_SCL" || echo none)"
# Detect the wired interface: never assume eth0 (Bookworm may use enx.../end0 names).
IFACE="$(ip -o link show | awk -F': ' '$2 ~ /^(eth|en)/ {print $2; exit}')"
[ -n "$IFACE" ] || { echo "ERROR: no wired Ethernet interface found (ip link)"; exit 1; }
CUR_IP="$(ip -4 -o addr show "$IFACE" | awk '{print $4}' | head -1)"
cat <<BANNER

  ###################################################################
  #  Wired interface: $IFACE   current address: ${CUR_IP:-none}
  #  After this install and a REBOOT the Pi will be at 192.168.7.1
  #  (static, no DHCP). Connect the laptop directly to the Pi and
  #  browse to https://192.168.7.1/  or  ssh logger@192.168.7.1
  #  Full log: /var/log/envlogger/install.log
  ###################################################################

BANNER
log(){ echo -e "\e[1;34m[install]\e[0m $*"; }
audit(){ PYTHONPATH="$HERE" python3 -m envlogger.audit "$AUDIT" "install:${SUDO_USER:-root}" "$1" "${2:-{\}}" >/dev/null || true
         id envlogger &>/dev/null && chown envlogger:envlogger "$AUDIT" 2>/dev/null || true; }   # daemon must be able to append

step_install_packages(){
  export DEBIAN_FRONTEND=noninteractive
  apt-get update || log "apt-get update failed (no internet? fine for a re-run) - using cached package lists"
  apt-get install -y i2c-tools nginx-light gunicorn python3-flask python3-smbus2 python3-gpiozero python3-lgpio \
      python3-jinja2 exfatprogs nftables apache2-utils rsync dnsmasq python3-venv python3-pil python3-spidev fonts-dejavu-core
  if [ "$PROFILE" = gps ]; then
    apt-get install -y gpsd gpsd-clients chrony pps-tools python3-gps
  else
    apt-get purge -y chrony gpsd 2>/dev/null || true
  fi
  if [ "$PROFILE" = gps ] || [ "$RTC_EN" = 1 ]; then
    apt-get purge -y fake-hwclock || true          # a real RTC is the clock
  else
    apt-get install -y fake-hwclock                 # no RTC at all: restore last-known time at boot (docs/SOP_TIME.md)
  fi
  apt-get autoremove -y
}

step_display_venv(){
  # luma.oled is not packaged by Debian. A venv that can still see the system packages
  # (smbus2, gpiozero, lgpio, PIL, spidev) keeps pip out of the system Python.
  [ -d /opt/envlogger-venv ] || python3 -m venv --system-site-packages /opt/envlogger-venv
  /opt/envlogger-venv/bin/pip install --quiet --upgrade "luma.oled>=3.12" "rpi-lgpio" 2>&1 | tail -2 \
    || log "pip install of luma.oled failed (no internet?) - display will report E55 until installed"
  chown -R root:root /opt/envlogger-venv
}

step_create_users(){
  getent group envlogger >/dev/null || groupadd --system envlogger
  getent group i2c >/dev/null || groupadd --system i2c
  getent group gpio >/dev/null || groupadd --system gpio
  getent group spi >/dev/null || groupadd --system spi
  id envlogger &>/dev/null || useradd --system --gid envlogger --groups i2c,gpio,dialout --home /var/lib/envlogger --shell /usr/sbin/nologin envlogger
  usermod -aG spi,systemd-journal envlogger
  id envlogger-web &>/dev/null || useradd --system --gid envlogger --home /nonexistent --shell /usr/sbin/nologin envlogger-web
  usermod -aG envlogger www-data
}

step_install_app(){
  install -d -m 0750 -o envlogger -g envlogger /var/lib/envlogger /var/log/envlogger /media/logger
  install -d -m 0755 /etc/envlogger
  [ -f /etc/envlogger/envlogger.toml ] || install -m 0644 "$HERE/config/envlogger.toml" /etc/envlogger/envlogger.toml
  [ -f /var/lib/envlogger/web_secret ] || { head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > /var/lib/envlogger/web_secret; chown envlogger:envlogger /var/lib/envlogger/web_secret; chmod 0640 /var/lib/envlogger/web_secret; }
  chown -R root:root "$HERE"; chmod -R a+rX,go-w "$HERE"
  find "$HERE" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
  install -m 0644 "$HERE/system/envlogger.service" "$HERE/system/envlogger-web.service" "$HERE/system/envlogger-gpsconf.service" /etc/systemd/system/
  sed "s/@UID@/$(id -u envlogger)/; s/@GID@/$(id -g envlogger)/" "$HERE/system/envlogger-usb.service" > /etc/systemd/system/envlogger-usb.service
  chown envlogger:envlogger /var/lib/envlogger /var/log/envlogger; [ -f "$AUDIT" ] && chown envlogger:envlogger "$AUDIT" || true
  install -m 0644 "$HERE/system/99-envlogger-usb.rules" /etc/udev/rules.d/
  systemctl daemon-reload; udevadm control --reload
}

step_boot_config(){
  install -m 0644 "$HERE/system/modules-envlogger.conf" /etc/modules-load.d/envlogger.conf
  modprobe i2c-dev 2>/dev/null || true
  install -m 0644 "$HERE/system/config-envlogger.txt" $BOOT/config-envlogger.txt
  grep -q '^include config-envlogger.txt' $BOOT/config.txt || echo 'include config-envlogger.txt' >> $BOOT/config.txt
  if [ "$RTC_EN" = 1 ]; then
    sed "s/@CHIP@/$RTC_CHIP/g; s/@SDA@/$RTC_SDA/g; s/@SCL@/$RTC_SCL/g" "$HERE/system/config-envlogger-rtc.txt" > $BOOT/config-envlogger-rtc.txt
    grep -q '^include config-envlogger-rtc.txt' $BOOT/config.txt || echo 'include config-envlogger-rtc.txt' >> $BOOT/config.txt
  else
    sed -i '/^include config-envlogger-rtc.txt/d' $BOOT/config.txt; rm -f $BOOT/config-envlogger-rtc.txt
  fi
  if [ "$PROFILE" = gps ]; then
    install -m 0644 "$HERE/system/config-envlogger-gps.txt" $BOOT/config-envlogger-gps.txt
    grep -q '^include config-envlogger-gps.txt' $BOOT/config.txt || echo 'include config-envlogger-gps.txt' >> $BOOT/config.txt
    sed -i -E 's/console=serial0,115200 ?//; s/console=ttyAMA0,115200 ?//' $BOOT/cmdline.txt
    systemctl disable --now serial-getty@ttyAMA0.service serial-getty@serial0.service 2>/dev/null || true
  else
    sed -i '/^include config-envlogger-gps.txt/d' $BOOT/config.txt; rm -f $BOOT/config-envlogger-gps.txt
  fi
  systemctl disable --now hciuart.service bluetooth.service wpa_supplicant.service 2>/dev/null || true
  systemctl mask hciuart.service bluetooth.service wpa_supplicant.service 2>/dev/null || true
}

step_time_services(){
  # No NTP source on an isolated network in either profile
  systemctl disable --now systemd-timesyncd.service 2>/dev/null || true
  if [ "$PROFILE" = gps ]; then
    install -m 0644 "$HERE/system/gpsd.default" /etc/default/gpsd
    install -d /etc/chrony/conf.d
    install -m 0644 "$HERE/system/chrony-envlogger.conf" /etc/chrony/conf.d/envlogger.conf
    systemctl disable gpsd.socket 2>/dev/null || true   # gpsd runs as a service with -n, not socket-activated
  else
    if [ "$RTC_EN" != 1 ]; then
      # no RTC: fake-hwclock saves the time hourly and at shutdown (Trixie: -load / -save(+timer) units)
      systemctl enable fake-hwclock-load.service fake-hwclock-save.timer 2>/dev/null || systemctl enable fake-hwclock.service 2>/dev/null || true
    fi
  fi
}

step_usb_automount(){
  # nothing else to install here - files placed in install_app; ensure mountpoint perms
  install -d -m 0750 -o envlogger -g envlogger /media/logger
}

step_sudoers(){
  install -m 0440 "$HERE/system/sudoers-envlogger" /etc/sudoers.d/envlogger.tmp
  visudo -cf /etc/sudoers.d/envlogger.tmp && mv /etc/sudoers.d/envlogger.tmp /etc/sudoers.d/envlogger
}

step_web(){
  install -d -m 0750 -g www-data /etc/envlogger/tls
  if [ ! -f /etc/envlogger/tls/cert.pem ]; then
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 3650 \
      -subj "/CN=envlogger" -addext "subjectAltName=DNS:envlogger,IP:192.168.7.1" \
      -keyout /etc/envlogger/tls/key.pem -out /etc/envlogger/tls/cert.pem 2>/dev/null
    chgrp www-data /etc/envlogger/tls/key.pem; chmod 0640 /etc/envlogger/tls/key.pem
  fi
  if [ ! -f /etc/envlogger/htpasswd ]; then
    read -rp "Web UI username: " WEBUSER </dev/tty
    htpasswd -B -c /etc/envlogger/htpasswd "$WEBUSER" </dev/tty
    chgrp www-data /etc/envlogger/htpasswd; chmod 0640 /etc/envlogger/htpasswd
  else
    log "web login already exists ($(cut -d: -f1 /etc/envlogger/htpasswd | tr '\n' ' ')) - to add/change: sudo htpasswd -B /etc/envlogger/htpasswd <user>"
  fi
  install -m 0644 "$HERE/system/nginx-envlogger.conf" /etc/nginx/sites-available/envlogger
  ln -sf /etc/nginx/sites-available/envlogger /etc/nginx/sites-enabled/envlogger
  rm -f /etc/nginx/sites-enabled/default
  nginx -t
}

step_systemd_enable(){
  systemctl daemon-reload
  systemctl enable envlogger.service envlogger-web.service nginx.service nftables.service
  if [ "$PROFILE" = gps ]; then systemctl enable gpsd.service chrony.service envlogger-gpsconf.service
  else systemctl disable envlogger-gpsconf.service 2>/dev/null || true; fi
}

step_network_static(){
  # DHCP server for the laptop (eth0 only, no DNS). bind-dynamic lets it start before eth0 is up.
  sed "s/@IFACE@/$IFACE/" "$HERE/system/dnsmasq-envlogger.conf" > /etc/dnsmasq.d/envlogger.conf
  systemctl enable dnsmasq.service
  if systemctl is-enabled --quiet NetworkManager 2>/dev/null || systemctl is-active --quiet NetworkManager; then
    install -d -m 0755 /etc/NetworkManager/conf.d
    install -m 0644 "$HERE/system/NetworkManager-envlogger.conf" /etc/NetworkManager/conf.d/envlogger.conf
    sed "s/@IFACE@.*/$IFACE/" "$HERE/system/eth0-static.nmconnection" > /etc/NetworkManager/system-connections/envlogger-eth0.nmconnection
    chmod 0600 /etc/NetworkManager/system-connections/envlogger-eth0.nmconnection; chown root:root /etc/NetworkManager/system-connections/envlogger-eth0.nmconnection
    nmcli connection reload
    # Every other Ethernet profile (e.g. the auto-created "Wired connection 1", or one made by
    # Imager) is set to never autoconnect, so ours is the only candidate at boot.
    nmcli -t -f UUID,TYPE connection show | awk -F: '$2=="802-3-ethernet"{print $1}' | while read -r u; do
      [ "$u" = "5b1c9e2a-7f3d-4c8e-9a61-0e2f4d6b8c10" ] && continue
      nmcli connection modify uuid "$u" connection.autoconnect no || true
      log "disabled autoconnect on NM profile $u"
    done
    nmcli connection show envlogger-eth0 >/dev/null || { echo "ERROR: NetworkManager did not load envlogger-eth0"; exit 1; }
    log "NetworkManager profiles now:"; nmcli -f NAME,TYPE,DEVICE,AUTOCONNECT,AUTOCONNECT-PRIORITY connection show
    log "Static IP profile installed for $IFACE (NetworkManager). It takes effect at REBOOT (not now, so this session survives)."
  elif [ -f /etc/dhcpcd.conf ]; then
    grep -q '^# envlogger static' /etc/dhcpcd.conf || { echo '# envlogger static'; sed "s/@IFACE@/$IFACE/" "$HERE/system/dhcpcd-envlogger.conf"; } >> /etc/dhcpcd.conf
    log "Static IP configured in /etc/dhcpcd.conf (dhcpcd image). Takes effect at reboot."
  else
    echo "ERROR: neither NetworkManager nor dhcpcd found - cannot configure the static address"; exit 1
  fi
}

step_firewall(){
  sed "s/@IFACE@/$IFACE/g" "$HERE/system/nftables.conf" > /etc/nftables.conf; chmod 0755 /etc/nftables.conf
  nft -c -f /etc/nftables.conf
  install -m 0644 "$HERE/system/sysctl-envlogger.conf" /etc/sysctl.d/90-envlogger.conf
  install -m 0644 "$HERE/system/sshd-envlogger.conf" /etc/ssh/sshd_config.d/envlogger.conf
  sshd -t
}

run_step(){ log "step: $1"; "step_$1"; audit "install_step" "{\"step\":\"$1\",\"version\":\"$VERSION\"}"; }

audit "install_begin" "{\"version\":\"$VERSION\"}"
run_step install_packages
run_step display_venv
run_step create_users
run_step install_app
run_step boot_config
run_step time_services
run_step usb_automount
run_step sudoers
run_step web
run_step systemd_enable
run_step network_static
run_step firewall
audit "install_complete" "{\"version\":\"$VERSION\"}"
chown envlogger:envlogger "$AUDIT"
cat <<DONE

  ###################################################################
  #  Install complete (v$VERSION).  Now:  sudo reboot
  #  Then connect the laptop DIRECTLY to the Pi and use 192.168.7.1
  #  If 192.168.7.1 does not answer, find the Pi on your router and run
  #     sudo /opt/envlogger/scripts/netcheck.sh
  #  and read /var/log/envlogger/install.log
  ###################################################################
DONE
sync; sleep 0.3
sync; sleep 0.3
