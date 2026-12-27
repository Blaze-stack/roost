#!/bin/sh
# Roost for the bird feeder camera. The stock firmware runs this file from the SD card at boot.
# Nothing is flashed. By default nothing on the camera is changed: take the card out, restart,
# and the camera is stock again. See install= in roost/roost.conf.
#
# The camera has no sed, awk, cut, head, find, wget or nc. Do not use them here.
# This script never deletes files on the camera. It only adds, replaces its own, or renames.

[ -e /usr/bin/recovery_app ] && exit 0   # never interfere with recovery mode

CARD=${ROOST_CARD:-/tmp/sdcard}
CFG=${ROOST_CFG:-/config}
TMP=${ROOST_TMP:-/tmp}
SRC=$CARD/roost
CR=$(printf '\r')
LOG=$SRC/install-log.txt

say() { echo "roost: $*"; echo "$*" >> "$LOG"; }

setting() { # setting name default
    __v=$2
    while IFS='=' read -r __k __x || [ -n "$__k" ]; do
        [ "$__k" = "$1" ] && __v=${__x%"$CR"}
    done < "$SRC/roost.conf"
    echo "$__v"
}

sum() { set -- $(md5sum "$1" 2>/dev/null); echo "$1"; }

put() { # put from to: copy only when different, and check the copy before using it
    [ -f "$2" ] && [ "$(sum "$1")" = "$(sum "$2")" ] && return 0
    cp "$1" "$2.new" && sync && [ "$(sum "$1")" = "$(sum "$2.new")" ] && mv "$2.new" "$2" && return 0
    : > "$2.new"
    return 1
}

ours() { grep -q '^# roost-app' "$1" 2>/dev/null; }

switch_off() {
    ours "$CFG/app.sh" && mv "$CFG/app.sh" "$CFG/roost/app.sh.off"
    [ -f "$CFG/roost/start.sh" ] && [ -f "$CFG/hardware_test.conf" ] &&
        mv "$CFG/hardware_test.conf" "$CFG/roost/hardware_test.conf.off"
    [ -h "$CFG/websocket_info.json" ] && rm "$CFG/websocket_info.json"
    rm -f "$CFG/roost/saver"
    [ -f "$CFG/websocket_info.json.vico" ] && mv "$CFG/websocket_info.json.vico" "$CFG/websocket_info.json"
    sync
}

do_install() {
    grep -q " $CFG " "${ROOST_MOUNTS:-/proc/mounts}" || { say "not installed: camera storage is not mounted"; return 1; }
    if [ -f "$CFG/app.sh" ] && ! ours "$CFG/app.sh"; then
        say "not installed: $CFG/app.sh belongs to something else, left alone"; return 1
    fi
    mkdir -p "$CFG/roost"
    # Roost may have updated the camera's copy since this card was written. Do not go back to the
    # card's older one: install it only if this is not the one that was installed from here before.
    if [ -f "$CFG/roost/roost-agent" ] && [ "$(sum "$SRC/roost-agent")" = "$(cat "$CFG/roost/from-card" 2>/dev/null)" ]; then
        __agent=true
    else
        __agent='put "$SRC/roost-agent" "$CFG/roost/roost-agent"'
    fi
    # app.sh goes last, so a pulled plug never leaves a boot script without its files.
    if eval "$__agent" && put "$SRC/start.sh" "$CFG/roost/start.sh" &&
       put "$SRC/roost.conf" "$CFG/roost/roost.conf" && put "$CARD/hardware_test.conf" "$CFG/hardware_test.conf" &&
       chmod 755 "$CFG/roost/roost-agent" "$CFG/roost/start.sh" &&
       put "$SRC/app.sh" "$CFG/app.sh" && chmod 755 "$CFG/app.sh"; then
        [ "$__agent" = true ] || sum "$SRC/roost-agent" > "$CFG/roost/from-card"
        sync; say "installed: Roost now starts without the card"
    else
        switch_off
        say "install FAILED (storage full?): running from the card instead"; return 1
    fi
}

: > "$LOG"
[ -f "$SRC/roost.conf" ] || { say "roost.conf is missing"; exit 1; }
case "$(setting install no)" in
    yes) do_install ;;
    remove) switch_off; say "switched off: take the card out and restart for stock behaviour"; exit 0 ;;
    *) say "running from the card only, camera storage untouched" ;;
esac

if [ "$(setting report yes)" = yes ]; then
    ( sleep "${ROOST_REPORT_WAIT:-60}"
      {
        echo "== version"; cat /etc/version
        echo "== wakeup"; cat /tmp/wakeup_type
        echo "== uptime"; cat /proc/uptime
        echo "== processes"; ps
        echo "== routes"; cat /proc/net/route
        echo "== listening"; netstat -ltn
        echo "== mounts"; cat /proc/mounts
        echo "== camera storage"; ls -l "$CFG" "$CFG/roost"
        echo "== memory"; free
      } > "$SRC/report.txt" 2>&1
      sync ) &
fi

ROOST_HOME=$SRC
. "$SRC/start.sh"
