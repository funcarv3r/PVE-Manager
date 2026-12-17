"""Knöpfe. Alle Aktionen laufen ausschließlich beim Drücken."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ProxmoxConfigEntry
from .entity import ProxmoxEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProxmoxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[ButtonEntity] = [
        RebootButton(coordinator, "reboot"),
        RefreshUpdatesButton(coordinator, "refresh_updates"),
        BackupNowButton(coordinator, "backup_now"),
    ]
    if coordinator.ssh_enabled:
        entities.append(InstallUpdatesButton(coordinator, "install_updates"))
    async_add_entities(entities)

    # je Backup-Job ein eigener „Backup jetzt“-Knopf; neue Jobs kommen automatisch dazu
    known: set[str] = set()

    @callback
    def _add_job_buttons() -> None:
        new = [
            JobBackupNowButton(coordinator, job.id)
            for job in coordinator.data.jobs_for_node(coordinator.node)
            if job.id not in known
        ]
        known.update(b.job_id for b in new)
        if new:
            async_add_entities(new)

    _add_job_buttons()
    entry.async_on_unload(coordinator.async_add_listener(_add_job_buttons))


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


class BackupNowButton(ProxmoxEntity, ButtonEntity):
    _attr_icon = "mdi:content-save-move"

    async def async_press(self) -> None:
        await self.coordinator.async_backup_now()


class JobBackupNowButton(ProxmoxEntity, ButtonEntity):
    """„Backup jetzt: <Zeitplan> → <Speicher>“ für einen bestimmten Job."""

    _attr_icon = "mdi:content-save-move-outline"

    def __init__(self, coordinator, job_id: str) -> None:
        super().__init__(coordinator, "backup_now_job")
        self.job_id = job_id
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_backup_now_{job_id}"
        job = next(j for j in coordinator.data.backup_jobs if j.id == job_id)
        when = job.schedule.describe() if job.schedule else job.schedule_raw
        self._attr_translation_placeholders = {"job": f"{when} → {job.storage}"}

    @property
    def available(self) -> bool:
        return super().available and any(
            j.id == self.job_id for j in self.coordinator.data.backup_jobs
        )

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        return {"job_id": self.job_id}

    async def async_press(self) -> None:
        await self.coordinator.async_backup_now(self.job_id)
