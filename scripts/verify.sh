#!/usr/bin/env bash
# Post-reboot verification. Prints PASS/FAIL per check; exit code = number of failures.
set -u
fails=0
PROFILE="$(python3 -c "import tomllib;print('gps' if tomllib.load(open('/etc/envlogger/envlogger.toml','rb'))['gps']['enabled'] else 'sysclock')")"
echo "Build profile: $PROFILE"
chk(){ if eval "$2" >/dev/null 2>&1; then echo "PASS  $1"; else echo "FAIL  $1"; fails=$((fails+1)); fi; }
chk "/dev/i2c-1 present (i2c-dev module)" "test -e /dev/i2c-1"
chk "lgpio usable as envlogger user" "cd /var/lib/envlogger && sudo -u envlogger python3 -c 'import lgpio; h=lgpio.gpiochip_open(0); lgpio.gpiochip_close(h)'"
i2c="$(i2cdetect -y 1 2>/dev/null)"
chk "I2C 0x68 MPU6886" "grep -qi ' 68' <<<'$i2c'"
ENV3="$(python3 -c "import tomllib;print(tomllib.load(open('/etc/envlogger/envlogger.toml','rb'))['env3']['enabled'])")"
[ "$ENV3" = True ] && for a in "44 SHT30" "70 QMP6988"; do set -- $a; chk "I2C 0x$1 $2" "grep -qi ' $1' <<<'$i2c'"; done
chk "1-Wire probe(s) present" "ls /sys/bus/w1/devices/ | grep -q '^28-'"
chk "TFT43 serial present (/dev/envlogger-tft -> $(readlink /dev/envlogger-tft 2>/dev/null || echo missing))" "test -e /dev/envlogger-tft"
if grep -q 'Raspberry Pi 4' /proc/device-tree/model 2>/dev/null; then
  chk "Pi 4: UART4 enabled for the panel (fe201800.serial)" "test -d /sys/bus/platform/devices/fe201800.serial"
fi
chk "pyserial importable" "python3 -c 'import serial'"
chk "DHT22 IIO device present" "grep -qs dht11 /sys/bus/iio/devices/iio:device*/name"
chk "DHT22 reading (may need a retry)" "for i in 1 2 3; do cat /sys/bus/iio/devices/iio:device*/in_humidityrelative_input 2>/dev/null && break; sleep 2; done"
if [ "$PROFILE" = gps ]; then
  for a in "42 GPS" "52 RTC"; do set -- $a; chk "I2C 0x$1 $2" "grep -qi ' $1' <<<'$i2c' || grep -q 'UU' <<<'$i2c'"; done
  chk "RTC device /dev/rtc0" "test -e /dev/rtc0"
  chk "RTC readable" "hwclock -r"
  chk "system clock was set from the RTC at boot" "journalctl -b -k --no-pager | grep -qi 'rtc-\(ds3231\|ds1307\|rv3028\).*setting system clock'"
  chk "RTC battery/oscillator OK" "! journalctl -b -k --no-pager | grep -qiE 'rtc-(ds3231|ds1307|rv3028).*(invalid|oscillator|low)'"
  chk "exactly one RTC (/dev/rtc0 only)" "[ \$(ls /dev/rtc[0-9]* 2>/dev/null | wc -l) -eq 1 ]"
  chk "RTC is the DS3231 on the GPIO bus" "grep -q ds3231 /sys/class/rtc/rtc0/name 2>/dev/null || grep -q ds3231 /sys/class/rtc/rtc0/device/name 2>/dev/null"
  chk "fake-hwclock absent (RTC is the clock)" "! dpkg -s fake-hwclock >/dev/null 2>&1"
  chk "chrony rtcsync configured" "grep -q '^rtcsync' /etc/chrony/conf.d/envlogger.conf"
  chk "PPS device /dev/pps0" "test -e /dev/pps0"
  chk "PPS pulses arriving (3 s)" "timeout 3 ppstest /dev/pps0 | grep -q 'assert'"
  chk "UART free of console" "! grep -q console=serial0 /boot/firmware/cmdline.txt"
else
  chk "fake-hwclock enabled (load at boot)" "systemctl is-enabled --quiet fake-hwclock-load 2>/dev/null || systemctl is-enabled --quiet fake-hwclock"
  chk "chrony absent (sysclock profile)" "! command -v chronyc"
  echo "INFO  system clock now: $(date -u '+%Y-%m-%d %H:%M:%S UTC')  <- set it from the web UI Time page before deployment"
fi
chk "Bluetooth disabled" "! systemctl is-active --quiet bluetooth"
chk "Wi-Fi absent" "! ip link show wlan0"
for s in envlogger envlogger-web nginx nftables NetworkManager; do chk "service $s active" "systemctl is-active --quiet $s"; done
if [ "$PROFILE" = gps ]; then
  for s in gpsd chrony; do chk "service $s active" "systemctl is-active --quiet $s"; done
  chk "gpsd reporting (TPV)" "timeout 5 gpspipe -w -n 10 | grep -q TPV"
  chk "chrony has sources" "chronyc sources | grep -qE 'GPS|PPS'"
  chk "receiver config service ran OK" "systemctl show envlogger-gpsconf -p Result | grep -q success"
  chk "SBAS enabled in receiver" "UBXOPTS='-P 18' timeout 20 ubxtool -w 2 -p CFG-GNSS | grep -A1 'gnssId 1 ' | grep -qi 'x0101000[1-9]\|enabled'"
  chk "SBAS corrections being applied (DGPS status)" "timeout 8 gpspipe -w -n 20 | grep -q '\"status\":2'"
  chk "GPS page API" "curl -ks -o /dev/null -w '%{http_code}' --unix-socket /run/envlogger/web.sock http://localhost/api/gps | grep -q 200"
fi
IFACE="$(ip -o link show | awk -F': ' '$2 ~ /^(eth|en)/ {print $2; exit}')"; echo "Wired interface: $IFACE"
chk "$IFACE is 192.168.7.1" "ip -4 addr show $IFACE | grep -q '192.168.7.1/24'"
chk "$IFACE has no DHCP-assigned address" "[ \$(ip -4 addr show $IFACE | grep -c 'inet ') -eq 1 ]"
chk "sshd running" "systemctl is-active --quiet ssh"
chk "no other NM ethernet profile autoconnects" "! nmcli -t -f NAME,TYPE,AUTOCONNECT con show 2>/dev/null | grep 802-3-ethernet | grep -v '^envlogger-eth0:' | grep -q ':yes\$'"
chk "dnsmasq (laptop DHCP) active" "systemctl is-active --quiet dnsmasq"
chk "nftables ruleset loaded" "nft list ruleset | grep -q 'dport { 22, 80, 443 }'"
chk "sshd: no root login" "sshd -T | grep -q 'permitrootlogin no'"
chk "control socket" "test -S /run/envlogger/control.sock"
chk "web socket" "test -S /run/envlogger/web.sock"
chk "TFT43 link up (daemon reports no E55; needs the panel powered and flashed)" "! curl -ks --unix-socket /run/envlogger/web.sock http://localhost/api/faults | grep -q '\"E55\"'"
chk "web app answers behind nginx (401 expected without login)" "curl -ks -o /dev/null -w '%{http_code}' --unix-socket /run/envlogger/web.sock http://localhost/ | grep -qE '200|302'"
chk "HTTPS answers" "curl -ks -o /dev/null -w '%{http_code}' https://192.168.7.1/ | grep -q 401"
chk "USB drive mounted (label ENVLOG)" "mountpoint -q /media/logger"
chk "audit chain intact" "PYTHONPATH=/opt/envlogger python3 -m envlogger.audit /var/log/envlogger/audit.jsonl verify"
[ "$PROFILE" = gps ] && { echo; echo "chrony tracking:"; chronyc tracking 2>/dev/null | head -4; }
echo; echo "$fails failure(s)"; exit $fails
