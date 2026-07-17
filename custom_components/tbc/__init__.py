"""The TBC Camera Manager integration."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import TbcApiClient
from .const import CONF_API_TOKEN, CONF_VERIFY_SSL, DEFAULT_SCAN_INTERVAL, OPTION_SCAN_INTERVAL
from .coordinator import TbcDataUpdateCoordinator

PLATFORMS: list[Platform] = [
    Platform.CAMERA,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
]


@dataclass
class TbcRuntimeData:
    client: TbcApiClient
    coordinator: TbcDataUpdateCoordinator


TbcConfigEntry = ConfigEntry[TbcRuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: TbcConfigEntry) -> bool:
    session = async_get_clientsession(hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, True))
    client = TbcApiClient(
        session,
        entry.data[CONF_HOST],
        entry.data[CONF_API_TOKEN],
        verify_ssl=entry.data.get(CONF_VERIFY_SSL, True),
    )

    scan_interval = entry.options.get(OPTION_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    coordinator = TbcDataUpdateCoordinator(hass, entry, client, timedelta(seconds=scan_interval))
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = TbcRuntimeData(client=client, coordinator=coordinator)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TbcConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(hass: HomeAssistant, entry: TbcConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
