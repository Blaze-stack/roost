#!/bin/sh
# Point a flashed camera at Roost. Overlay-only: stock binaries stay unchanged.
# Clears vendor URL overrides, installs public CAs, and rewrites stored cloud
# hostnames so TLS SNI and Host match the chosen Roost address.

CONF=""
for c in /tmp/sdcard/cloud.conf /system/local/cloud.conf; do
    if [ -f "$c" ]; then
        CONF="$c"
        break
    fi
done
[ -n "$CONF" ] || exit 0

MODE=$(sed -n 's/^mode=//p' "$CONF" | head -1)
HOST=$(sed -n 's/^host=//p' "$CONF" | head -1)
PORT=$(sed -n 's/^port=//p' "$CONF" | head -1)
SCHEME=$(sed -n 's/^scheme=//p' "$CONF" | head -1)
DNS=$(sed -n 's/^dns=//p' "$CONF" | head -1)
NTP=$(sed -n 's/^ntp=//p' "$CONF" | head -1)
[ -n "$HOST" ] || exit 0
[ -n "$PORT" ] || PORT="443"
[ -n "$SCHEME" ] || SCHEME="https"

# Drop stored vendor cloud URL overrides so the camera asks again.
if [ -d /config ]; then
    for f in /config/*url* /config/*Url* /config/*host* /config/*Host* /config/*domain* /config/*Domain* /config/*server* /config/*mqtt*; do
        [ -f "$f" ] || continue
        rm -f "$f"
    done
fi

if [ "$MODE" = "remote" ] && [ -n "$DNS" ]; then
    printf "nameserver %s\n" "$DNS" > /etc/resolv.conf 2>/dev/null || true
fi
if [ -n "$NTP" ]; then
    if command -v ntpd >/dev/null 2>&1; then
        ntpd -n -q -p "$NTP" >/dev/null 2>&1 || true
    fi
fi

CA_SRC="/system/local/certs"
if [ -f /system/local/custom_ca.pem ]; then
    CA_SRC_EXTRA="/system/local/custom_ca.pem"
else
    CA_SRC_EXTRA=""
fi
for dest in /etc/ssl/certs/ca-certificates.crt /etc/ssl/cert.pem /system/etc/ssl/certs/ca-certificates.crt /config/cacert.pem /tmp/cacert.pem; do
    dir=$(dirname "$dest")
    mkdir -p "$dir" 2>/dev/null || true
    if [ -d "$CA_SRC" ]; then
        cat "$CA_SRC"/*.pem >> "$dest" 2>/dev/null || true
    fi
    if [ -n "$CA_SRC_EXTRA" ]; then
        cat "$CA_SRC_EXTRA" >> "$dest" 2>/dev/null || true
    fi
done

TARGET="$HOST"
if [ "$SCHEME" = "https" ] && [ "$PORT" != "443" ]; then
    TARGET="$HOST:$PORT"
elif [ "$SCHEME" = "http" ] && [ "$PORT" != "80" ]; then
    TARGET="$HOST:$PORT"
fi

# Rewrite leftover vendor hostnames in text config so SNI and Host match Roost.
if [ -d /config ]; then
    for f in /config/*; do
        [ -f "$f" ] || continue
        grep -q -E 'vicohome\.io|addx\.live|smartvideogo\.com' "$f" 2>/dev/null || continue
        sed -i \
            -e "s/api-us\.vicohome\.io/$HOST/g" \
            -e "s/api-eu\.vicohome\.io/$HOST/g" \
            -e "s/api\.vicohome\.io/$HOST/g" \
            "$f" 2>/dev/null || true
    done
fi

# Resolve the chosen host and keep a hosts fallback for any remaining vendor name.
IP=""
if echo "$HOST" | grep -q -E '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$'; then
    IP="$HOST"
else
    IP=$(ping -c 1 -W 2 "$HOST" 2>/dev/null | sed -n 's/.*(\([0-9.]*\)).*/\1/p' | head -1)
fi
if [ -n "$IP" ]; then
    for name in api-us.vicohome.io api-eu.vicohome.io api.vicohome.io; do
        grep -q " $name" /etc/hosts 2>/dev/null || printf "%s %s\n" "$IP" "$name" >> /etc/hosts
    done
fi

if [ -x /system/local/local_agent.sh ]; then
    /system/local/local_agent.sh >/tmp/local_agent.log 2>&1 &
fi
