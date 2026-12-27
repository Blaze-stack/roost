# Roost server

Self-hosted LAN backend for a VicoHome bird-feeder camera, with a built-in
bird identification visit log. It does not contact the VicoHome cloud.

See the repository [README](../README.md) for the full overview, and
[docs/BIRD_ID.md](../docs/BIRD_ID.md) for the visit log and classifier backends.

## Run

```bash
ROOST_DATA_DIR=./data ROOST_CONFIG=./config.yaml python3 server.py
python3 -m unittest discover -s tests -v
```

## Docker

From the repository root:

```bash
docker compose up -d --build
```

The data volume holds `roost.sqlite3`, `ota.sqlite3`, snapshots, clips, firmware
files, the camera's key, settings, shares, and browser sessions (`sessions.json`,
safe to delete: it only signs browsers out).

The database uses SQLite's WAL mode, so recent visits can sit in
`roost.sqlite3-wal`. To back up, stop Roost first and copy the whole data directory,
or run `sqlite3 roost.sqlite3 ".backup copy.sqlite3"` while it is running. Keep the
data directory on a local disk; WAL does not work on network filesystems.

## Optional legacy bridge

`unsubscribird.py` can read status from an existing un-subscribird instance.
It is unused unless `unsubscribird_url` is set, and forwarding stays off by
default. Roost's own visit database does not depend on it.
