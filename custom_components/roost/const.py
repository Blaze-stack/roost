"""Constants for the Roost integration."""
from __future__ import annotations

from datetime import timedelta

DOMAIN = "roost"
MANUFACTURER = "Roost"
MODEL = "VicoHome CG625-BD2-W5K1"

CONF_URL = "url"
CONF_TOKEN = "token"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_VERIFY_SSL = "verify_ssl"

DEFAULT_URL = "http://roost.local:8787"
DEFAULT_SCAN_INTERVAL = 30
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 3600
DEFAULT_SCAN_INTERVAL_TD = timedelta(seconds=DEFAULT_SCAN_INTERVAL)

REQUEST_TIMEOUT = 10

API_STATE = "/api/ha/state"
API_COMMAND = "/api/ha/command"
SNAPSHOT_PATHS = ("/snapshot/latest.jpg", "/snapshot.jpg")

PIR_OPTIONS = ["low", "medium", "high"]
