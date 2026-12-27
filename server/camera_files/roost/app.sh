#!/bin/sh
# roost-app
# Installed as /config/app.sh, which the stock firmware runs at every boot.
[ -e /usr/bin/recovery_app ] && exit 0   # recovery mode runs /config/app.sh too
ROOST_HOME=${ROOST_CFG:-/config}/roost
[ -f "$ROOST_HOME/start.sh" ] || exit 0
# Saved VicoHome session used for remote wake-up. Set aside, not deleted (install=remove puts it back).
# A link is the agent's own: it points the wake-up connection at Roost.
if [ -f "$ROOST_HOME/../websocket_info.json" ] && [ ! -h "$ROOST_HOME/../websocket_info.json" ] && ! grep -q '^block_internet=0' "$ROOST_HOME/roost.conf"; then
    mv "$ROOST_HOME/../websocket_info.json" "$ROOST_HOME/../websocket_info.json.vico"
fi
. "$ROOST_HOME/start.sh"
