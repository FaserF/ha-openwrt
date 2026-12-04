#!/bin/sh
set -eu

# Quick health check for dependencies and hostapd control sockets.

need() { command -v "$1" >/dev/null 2>&1 || { echo "missing: $1"; exit 1; }; }

need hostapd_cli
need iw
need iwinfo
need mosquitto_pub

# Interface names come from the live hostapd control sockets (one socket per AP
# interface), never from a snapshot. The check passes when at least one socket
# responds to a ping; there is no point failing deployment for an interface that
# is simply not present on this build.
active=0
for sock in /var/run/hostapd/* /var/run/hostapd-*/*; do
  [ -e "$sock" ] || continue
  iface=$(basename "$sock")
  ctrl_dir=$(dirname "$sock")
  [ "$iface" = "global" ] && continue
  printf "%s: " "$iface"
  if hostapd_cli -i "$iface" -p "$ctrl_dir" ping 2>/dev/null | grep -q PONG; then
    echo "PONG"
    active=1
  else
    echo "NO-PONG (stale socket or hostapd not ready)"
  fi
done

if [ "$active" -ne 1 ]; then
  echo "FAIL: no hostapd control socket responds to ping in /var/run/hostapd/ or /var/run/hostapd-*/"
  exit 1
fi

# The broker must accept the configured login, or every presence event is lost.
# shellcheck disable=SC1091
. /etc/presence/presence_mqtt.conf
# mosquitto_pub reads the password from $XDG_CONFIG_HOME/mosquitto_pub.
XDG_CONFIG_HOME=/etc/presence
export XDG_CONFIG_HOME
# An address that drops packets makes mosquitto_pub wait about 2 minutes, longer
# than Home Assistant waits for this script. OpenWrt's busybox has no `timeout`,
# so give it 5 seconds by hand.
out=/tmp/presence-healthcheck.$$
mosquitto_pub -h "$BROKER" -p "$PORT" -u "$USER" \
  -i "ap-presence-healthcheck-$$" -t presence/healthcheck -n >"$out" 2>&1 &
pid=$!
waited=0
while kill -0 "$pid" 2>/dev/null && [ "$waited" -lt 5 ]; do
  sleep 1
  waited=$((waited + 1))
done
if kill -0 "$pid" 2>/dev/null; then
  kill "$pid" 2>/dev/null || true
  rm -f "$out"
  echo "FAIL: cannot publish to MQTT broker $BROKER:$PORT: no answer within 5 seconds"
  exit 1
fi
if ! wait "$pid"; then
  echo "FAIL: cannot publish to MQTT broker $BROKER:$PORT: $(cat "$out")"
  rm -f "$out"
  exit 1
fi
rm -f "$out"

echo "OK: dependencies present, hostapd control reachable, MQTT broker accepts the login"
