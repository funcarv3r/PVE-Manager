"""PVE Manager – Updates, Speicher und Backups eines Proxmox-VE-Hosts."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PORT, CONF_VERIFY_SSL, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import ProxmoxApi
from .const import DOMAIN, CONF_NODE, CONF_SSH_ENABLED, CONF_TOKEN_ID, CONF_TOKEN_SECRET
from .backup_notify import BackupNotifier
from .coordinator import ProxmoxConfigEntry, ProxmoxCoordinator
from .entity import current_job_ids, job_device_ident
from .ssh import PveSshClient

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SENSOR,
    Platform.SWITCH,
]


def create_api(hass: HomeAssistant, data: dict) -> ProxmoxApi:
    session = async_get_clientsession(hass, verify_ssl=data.get(CONF_VERIFY_SSL, False))
    return ProxmoxApi(
        session,
        data[CONF_HOST],
        data[CONF_PORT],
        data[CONF_TOKEN_ID],
        data[CONF_TOKEN_SECRET],
    )


async def async_setup_entry(hass: HomeAssistant, entry: ProxmoxConfigEntry) -> bool:
    api = create_api(hass, dict(entry.data))
    ssh = (
        PveSshClient.from_data(hass, entry.data)
        if entry.data.get(CONF_SSH_ENABLED)
        else None
    )
    coordinator = ProxmoxCoordinator(hass, entry, api, entry.data[CONF_NODE], ssh)
    coordinator.notifier = BackupNotifier(hass, coordinator)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    _async_remove_old_entities(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    @callback
    def _remove_deleted_jobs() -> None:
        """Gerät (mit allen Entitäten) eines gelöschten Backup-Jobs entfernen."""
        ids = current_job_ids(coordinator)
        if ids is None:
            return
        wanted = {job_device_ident(coordinator, j) for j in ids}
        prefix = f"{entry.entry_id}_job_"
        dev_reg = dr.async_get(hass)
        for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
            for domain, ident in device.identifiers:
                if domain == DOMAIN and ident.startswith(prefix) and ident not in wanted:
                    dev_reg.async_update_device(
                        device.id, remove_config_entry_id=entry.entry_id
                    )

    _remove_deleted_jobs()
    entry.async_on_unload(coordinator.async_add_listener(_remove_deleted_jobs))
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


# Entitäten aus früheren Versionen, die es so nicht mehr gibt
_OLD_KEYS = (
    "backup_schedule",
    "backup_next_run",
    "backup_last_run",
    "backup_last_result",
    "backup_count",
    "backup_enabled",
    "backup_now",
)


@callback
def _async_remove_old_entities(hass: HomeAssistant, entry: ProxmoxConfigEntry) -> None:
    ent_reg = er.async_get(hass)
    old = {f"{entry.entry_id}_{key}" for key in _OLD_KEYS}
    for entity in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        uid = entity.unique_id
        # auch die Job-Knöpfe aus 0.0.5–0.0.8, die noch am Node-Gerät hingen
        if uid in old or uid.startswith(f"{entry.entry_id}_backup_now_"):
            ent_reg.async_remove(entity.entity_id)


async def async_unload_entry(hass: HomeAssistant, entry: ProxmoxConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload_entry(hass: HomeAssistant, entry: ProxmoxConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
