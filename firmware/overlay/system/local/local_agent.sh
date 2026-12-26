#!/bin/sh
# Local status agent for the VicoHome T23ZN camera.
# Intended to run from the system partition once a boot hook exists.
# It does not touch the MCU, Wi-Fi driver, or watchdog.

CONF=""
for c in /tmp/sdcard/local.conf /system/local/local.conf; do
    if [ -f "$c" ]; then
        CONF="$c"
        break
    fi
done

SERVER="192.168.1.100"
PORT="8787"
INTERVAL="30"
if [ -n "$CONF" ]; then
    SERVER=$(sed -n 's/^server=//p' "$CONF" | head -1)
    PORT=$(sed -n 's/^port=//p' "$CONF" | head -1)
    INTERVAL=$(sed -n 's/^interval=//p' "$CONF" | head -1)
fi
[ -n "$SERVER" ] || SERVER="192.168.1.100"
[ -n "$PORT" ] || PORT="8787"
[ -n "$INTERVAL" ] || INTERVAL="30"

post() {
    body="$1"
    if command -v wget >/dev/null 2>&1; then
        wget -q -O /dev/null --post-data="$body" "http://$SERVER:$PORT/api/events" && return 0
    fi
    if command -v nc >/dev/null 2>&1; then
        len=$(printf "%s" "$body" | wc -c)
        printf "POST /api/events HTTP/1.0\r\nHost: %s\r\nContent-Type: application/json\r\nContent-Length: %s\r\n\r\n%s" "$SERVER" "$len" "$body" | nc "$SERVER" "$PORT" >/dev/null 2>&1 && return 0
    fi
    return 1
}

while true; do
    wake=$(cat /tmp/wakeup_type 2>/dev/null || echo unknown)
    rssi=$(awk 'NR==3 {gsub(/\./,"",$4); print $4}' /proc/net/wireless 2>/dev/null)
    up=$(cut -d' ' -f1 /proc/uptime 2>/dev/null)
    body=$(printf '{"event":"status","wakeup":"%s","rssi":"%s","uptime":"%s","source":"local_agent"}' "$wake" "$rssi" "$up")
    post "$body" || true
    sleep "$INTERVAL"
done
