"""Benachrichtigung nach Backups.

Empfänger und Anlässe werden unter „Konfigurieren → Benachrichtigungen“ gewählt.
Empfänger sind entweder klassische Notify-Dienste (z. B. notify.mobile_app_handy,
notify.pushover) oder Notify-Entitäten (über notify.send_message).
"""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_NOTIFY_FAILED,
    CONF_NOTIFY_SUCCESS,
    CONF_NOTIFY_TARGETS,
    CONF_NOTIFY_WARNING,
    DOMAIN,
)

if TYPE_CHECKING:
    from .coordinator import ProxmoxCoordinator, ProxmoxData, TaskInfo

_LOGGER = logging.getLogger(__name__)

SERVICE_PREFIX = "service:"
ENTITY_PREFIX = "entity:"
# Nachrichten zu Backups, die länger zurückliegen, werden nach einem Neustart nicht nachgeholt
MAX_AGE = timedelta(hours=12)


def available_targets(hass: HomeAssistant) -> list[tuple[str, str]]:
    """Alle möglichen Empfänger als (Wert, Anzeigename)."""
    targets: list[tuple[str, str]] = []
    for service in sorted(hass.services.async_services_for_domain("notify")):
        if service in ("send_message", "notify"):
            continue
        targets.append((f"{SERVICE_PREFIX}{service}", f"notify.{service}"))
    for state in sorted(hass.states.async_all("notify"), key=lambda s: s.entity_id):
        name = state.attributes.get("friendly_name") or state.entity_id
        targets.append((f"{ENTITY_PREFIX}{state.entity_id}", f"{name} ({state.entity_id})"))
    return targets


class BackupNotifier:
    """Merkt sich die zuletzt gemeldete Backup-Aufgabe und verschickt Nachrichten."""

    def __init__(self, hass: HomeAssistant, coordinator: ProxmoxCoordinator) -> None:
        self.hass = hass
        self.coordinator = coordinator
        self._store: Store[dict[str, Any]] = Store(
            hass, 1, f"{DOMAIN}.{coordinator.config_entry.entry_id}.notify"
        )
        self._last_upid: str | None = None
        self._loaded = False

    async def async_check(self, data: ProxmoxData) -> None:
        if not self._loaded:
            stored = await self._store.async_load() or {}
            self._last_upid = stored.get("last_upid")
            self._loaded = True
            if self._last_upid is None and data.last_backup is not None:
                # Erster Start: vorhandenes Backup nicht nachträglich melden
                await self._remember(data.last_backup.upid)
                return

        task = data.last_backup
        if task is None or task.running or task.upid == self._last_upid:
            return
        await self._remember(task.upid)

        if task.end and dt_util.utcnow() - task.end > MAX_AGE:
            return
        options = self.coordinator.config_entry.options
        wanted = {
            "success": options.get(CONF_NOTIFY_SUCCESS, False),
            "warning": options.get(CONF_NOTIFY_WARNING, True),
            "failed": options.get(CONF_NOTIFY_FAILED, True),
        }
        targets: list[str] = options.get(CONF_NOTIFY_TARGETS) or []
        if not targets or not wanted.get(task.result):
            return
        title, message = self._compose(data, task)
        for target in targets:
            await self._send(target, title, message)

    async def _remember(self, upid: str) -> None:
        self._last_upid = upid
        await self._store.async_save({"last_upid": upid})

    def _compose(self, data: ProxmoxData, task: TaskInfo) -> tuple[str, str]:
        node = self.coordinator.node
        text = {
            "success": "erfolgreich",
            "warning": "mit Warnungen beendet",
            "failed": "FEHLGESCHLAGEN",
        }[task.result]
        lines = [f"Backup auf {node} {text}."]
        if task.start:
            start = dt_util.as_local(task.start).strftime("%d.%m.%Y %H:%M")
            lines.append(f"Start: {start}")
        if task.start and task.end:
            minutes = max(1, round((task.end - task.start).total_seconds() / 60))
            lines.append(f"Dauer: {minutes} min")
        job = data.managed_job
        if job and job.storage:
            lines.append(f"Speicher: {job.storage}")
            info = data.storages.get(job.storage)
            if info and info.avail is not None:
                lines.append(f"Frei: {info.avail / 1024**3:.0f} GiB")
        if task.result != "success" and task.status:
            lines.append(f"Status: {task.status}")
        return f"Proxmox {node}: Backup {text}", "\n".join(lines)

    async def _send(self, target: str, title: str, message: str) -> None:
        try:
            if target.startswith(ENTITY_PREFIX):
                await self.hass.services.async_call(
                    "notify",
                    "send_message",
                    {"entity_id": target[len(ENTITY_PREFIX):], "title": title, "message": message},
                    blocking=True,
                )
            else:
                service = target.removeprefix(SERVICE_PREFIX)
                await self.hass.services.async_call(
                    "notify", service, {"title": title, "message": message}, blocking=True
                )
        except Exception:  # noqa: BLE001 – eine kaputte Benachrichtigung darf nichts stoppen
            _LOGGER.exception("Benachrichtigung über %s fehlgeschlagen", target)
