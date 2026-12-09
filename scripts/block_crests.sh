#!/usr/bin/env bash
# Refuse the crest hosts so the app has to draw its placeholder.
#
# The crest images come from imgs.ysscores.com, with football-logos.cc as the
# fallback source. Neither host carries the fixtures: those come from
# raw.githubusercontent.com, which stays reachable, so the screen still shows
# real matches with real names and only the badges are missing.
#
# Blocking is at the packet level because /etc/hosts is on a read-only /system
# on this image. adb root works on google_apis, so iptables is available.
set -u

adb root >/dev/null 2>&1 || true
adb wait-for-device
sleep 2

uid=$(adb shell id -u 2>/dev/null | tr -d '\r')
if [ "$uid" != "0" ]; then
  echo "::warning::no root on the emulator (uid=$uid), so the crest hosts stay reachable"
  exit 0
fi

blocked=0
for host in imgs.ysscores.com football-logos.cc www.football-logos.cc; do
  ips=$(getent ahostsv4 "$host" 2>/dev/null | awk '{print $1}' | sort -u | tr '\n' ' ')
  echo "$host -> ${ips:-no address}"
  for ip in $ips; do
    if adb shell "iptables -A OUTPUT -d $ip -j REJECT"; then blocked=$((blocked + 1)); fi
  done
done
echo "--- device rules ---"
adb shell "iptables -S OUTPUT" | tail -20 || true
echo "crest addresses blocked: $blocked"
