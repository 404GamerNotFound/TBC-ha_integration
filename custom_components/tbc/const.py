"""Constants for the TBC Camera Manager integration."""
from __future__ import annotations

from datetime import timedelta

DOMAIN = "tbc"

CONF_API_TOKEN = "api_token"
CONF_VERIFY_SSL = "verify_ssl"

DEFAULT_VERIFY_SSL = True
DEFAULT_SCAN_INTERVAL = 30
MIN_SCAN_INTERVAL = 10

OPTION_SCAN_INTERVAL = "scan_interval"

DEFAULT_UPDATE_INTERVAL = timedelta(seconds=DEFAULT_SCAN_INTERVAL)

RECORDINGS_LOOKBACK_LIMIT = 100
"""How many of the most recent recordings (across all cameras) to fetch per
poll in order to compute each camera's last-motion timestamp from a single
request instead of one request per camera."""

CAPABILITY_LIVE = "live"

MANUFACTURER = "TBC Camera Manager"
