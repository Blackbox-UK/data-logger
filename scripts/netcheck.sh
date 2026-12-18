#!/usr/bin/env bash
# Network diagnosis for the fixed-IP setup. Run as root; paste the output when asking for help.
echo "== interfaces"; ip -o link show | awk -F': ' '{print $2}' | tr '\n' ' '; echo
echo "== addresses"; ip -4 -o addr show
echo "== routes"; ip -4 route
echo "== NetworkManager: $(systemctl is-active NetworkManager 2>/dev/null)   dhcpcd: $(systemctl is-active dhcpcd 2>/dev/null)   dnsmasq: $(systemctl is-active dnsmasq 2>/dev/null)   ssh: $(systemctl is-active ssh 2>/dev/null)"
if command -v nmcli >/dev/null; then
  echo "== NM devices"; nmcli device status
  echo "== NM profiles"; nmcli -f NAME,UUID,TYPE,DEVICE,AUTOCONNECT,AUTOCONNECT-PRIORITY connection show
  echo "== envlogger-eth0 profile"; nmcli -f connection.interface-name,ipv4.method,ipv4.addresses,connection.autoconnect connection show envlogger-eth0 2>&1
  echo "== NM conf.d"; cat /etc/NetworkManager/conf.d/envlogger.conf 2>&1
  echo "== keyfile perms"; ls -l /etc/NetworkManager/system-connections/ 2>&1
  echo "== NM log (last boot, errors/warnings)"; journalctl -b -u NetworkManager -p warning --no-pager 2>/dev/null | tail -20
fi
[ -f /etc/dhcpcd.conf ] && { echo "== dhcpcd.conf tail"; tail -8 /etc/dhcpcd.conf; }
echo "== nftables"; nft list ruleset 2>&1 | head -20
echo "== install log tail"; tail -15 /var/log/envlogger/install.log 2>/dev/null
