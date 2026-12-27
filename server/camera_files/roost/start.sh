#!/bin/sh
# Starts the Roost agent and stops VicoHome's remote-viewing service. Used by the SD card,
# by /config/app.sh and by the flashed firmware, which each set ROOST_HOME first.
# Only one agent runs, whoever starts it first.

__cfg=${ROOST_CFG:-/config}
__tmp=${ROOST_TMP:-/tmp}
# The flashed firmware cannot change its own copy, so updates from Roost are kept in /config.
[ "$ROOST_HOME" = /system/roost ] && [ -f "$__cfg/roost/roost-agent" ] && ROOST_HOME=$__cfg/roost
__bin=$__tmp/roost-agent.$$          # run from memory, so the card can be pulled
cp "$ROOST_HOME/roost-agent" "$__bin" && chmod 755 "$__bin" || exit 1

# The card's settings win, then the ones saved on the camera, then the built-in ones.
set -- "${ROOST_CARD:-/tmp/sdcard}/roost/roost.conf" "$__cfg/roost/roost.conf" /system/roost/roost.conf

(
    while :; do
        "$__bin" "$@"
        case $? in
        3) break ;;                  # another copy is already running
        42) # Roost sent a new version. Try it from memory. It saves itself once it has reached
            # Roost; if it does not manage that within three minutes, the old version carries on.
            if mv "$__tmp/roost-agent.new" "$__bin.new" && chmod 755 "$__bin.new"; then
                [ -f "$__tmp/roost-trial-ok" ] && mv "$__tmp/roost-trial-ok" "$__tmp/roost-trial-old"
                "$__bin.new" --trial "$@"
                [ -f "$__tmp/roost-trial-ok" ] && mv "$__bin.new" "$__bin"
            fi ;;
        *) sleep 5 ;;
        esac
    done
) &

__block=1
for __c in "$@"; do
    [ -f "$__c" ] && { grep -q '^block_internet=0' "$__c" && __block=0; break; }
done
if [ "$__block" = 1 ]; then
    # addx_webrtc is VicoHome's remote-viewing service. Stop its supervisor first: it restarts the
    # service, and restarts the whole camera after five crashes. It may not have started yet.
    (
        for __i in 1 2 3 4 5 6 7 8 9 10; do
            killall addx_webrtc_run 2>/dev/null
            sleep 1
            killall addx_webrtc 2>/dev/null
        done
    ) &
fi
