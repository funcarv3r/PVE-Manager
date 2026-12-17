"""Knöpfe. Alle Aktionen laufen ausschließlich beim Drücken."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ProxmoxConfigEntry
from .entity import ProxmoxEntity, ProxmoxJobEntity, current_job_ids


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProxmoxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[ButtonEntity] = [
        RebootButton(coordinator, "reboot"),
        RefreshUpdatesButton(coordinator, "refresh_updates"),
    ]
    if coordinator.ssh_enabled:
        entities.append(InstallUpdatesButton(coordinator, "install_updates"))
    async_add_entities(entities)

    # je Backup-Job ein Knopf am Gerät des Jobs; gelöschte Jobs werden vergessen
    known: set[str] = set()

    @callback
    def _sync() -> None:
        ids = current_job_ids(coordinator)
        if ids is None:
            return
        known.intersection_update(ids)
        new = sorted(ids - known)
        known.update(new)
        if new:
            async_add_entities(
                JobBackupNowButton(coordinator, job_id, "job_backup_now") for job_id in new
            )

    _sync()
    entry.async_on_unload(coordinator.async_add_listener(_sync))


class InstallUpdatesButton(ProxmoxEntity, ButtonEntity):
    _attr_icon = "mdi:package-down"

    async def async_press(self) -> None:
        await self.coordinator.async_install_updates()


class RebootButton(ProxmoxEntity, ButtonEntity):
    _attr_device_class = ButtonDeviceClass.RESTART

    async def async_press(self) -> None:
        await self.coordinator.async_reboot()


class RefreshUpdatesButton(ProxmoxEntity, ButtonEntity):
    _attr_icon = "mdi:refresh"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self) -> None:
        await self.coordinator.async_refresh_updates()


class JobBackupNowButton(ProxmoxJobEntity, ButtonEntity):
    """Diesen Backup-Job jetzt sofort auf dem PVE starten."""

    _attr_icon = "mdi:content-save-move-outline"

    async def async_press(self) -> None:
        await self.coordinator.async_backup_now(self.job_id)
