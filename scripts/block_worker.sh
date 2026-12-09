#!/usr/bin/env bash
# Point the emulator away from the owner's Worker before the app starts.
#
# The screenshot APK is the shipped dex, so its first-choice source is the
# production Worker and its live score polls every 2 s while a followed club is
# playing. The emulator has no claim on that budget. /etc/hosts lives on a
# read-only /system on this image ("can't create /etc/hosts: Read-only file
# system"), so the block goes in at the packet level, at the addresses this host
# resolves for the Worker. The fixtures and the static books are read from
# raw.githubusercontent.com first, so the screens still draw real data; only the
# live score digits go missing, because live_digest.json exists on the Worker
# alone.
#
# The emulator runner hands each line of its script to its own shell, so this
# lives in a file and is called as one line.
set -u

adb root >/dev/null 2>&1 || true
adb wait-for-device
sleep 2

uid=$(adb shell id -u 2>/dev/null | tr -d '\r')
if [ "$uid" != "0" ]; then
  echo "::warning::no root on the emulator (uid=$uid), so the Worker is reachable from this run"
  exit 0
fi

ips=$(getent ahostsv4 madrid-live.mostafahassan1582000.workers.dev | awk '{print $1}' | sort -u | tr '\n' ' ')
echo "worker addresses: $ips"
blocked=0
for ip in $ips; do
  if adb shell "iptables -A OUTPUT -d $ip -j REJECT"; then blocked=$((blocked + 1)); else echo "::warning::could not block $ip"; fi
done
echo "--- device rules ---"
adb shell "iptables -S OUTPUT" | tail -12 || true
echo "worker addresses blocked: $blocked of $(echo $ips | wc -w)"
