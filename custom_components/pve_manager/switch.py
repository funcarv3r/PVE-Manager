"""Schalter „Aktiv“ je Backup-Job."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ProxmoxConfigEntry
from .entity import ProxmoxJobEntity, current_job_ids


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProxmoxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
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
            async_add_entities(JobEnabledSwitch(coordinator, job_id, "job_enabled") for job_id in new)

    _sync()
    entry.async_on_unload(coordinator.async_add_listener(_sync))


class JobEnabledSwitch(ProxmoxJobEntity, SwitchEntity):
    _attr_icon = "mdi:calendar-check"

    @property
    def is_on(self) -> bool | None:
        job = self.job
        return job.enabled if job else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_backup_enabled(True, self.job_id)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_backup_enabled(False, self.job_id)
