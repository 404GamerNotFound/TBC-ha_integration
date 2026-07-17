"""Diagnostics support for TBC Camera Manager."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from . import TbcConfigEntry
from .const import CONF_API_TOKEN

TO_REDACT = {CONF_API_TOKEN}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: TbcConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data.coordinator
    return {
        "entry_data": async_redact_data(dict(entry.data), TO_REDACT),
        "entry_options": dict(entry.options),
        "status": coordinator.data.status,
        "camera_count": len(coordinator.data.cameras),
        "host": entry.data.get(CONF_HOST),
    }
