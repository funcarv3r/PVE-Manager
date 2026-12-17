"""Benachrichtigung nach Backups – je Backup-Job einstellbar.

Die Einstellungen stehen in den Optionen unter CONF_JOB_NOTIFY:
    {"<job-id>": {"notify_targets": [...], "notify_success": bool, ...}}
Eingetragen werden sie im Formular „Backup-Job bearbeiten“.

Ein abgeschlossenes Backup wird seinem Job über die erste Protokollzeile
(„starting new backup job: vzdump …“) zugeordnet: Speicher, Gäste und Modus.
"""

from __future__ import annotations

from datetime import timedelta
import logging
import re
import shlex
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_JOB_NOTIFY,
    CONF_NOTIFY_ACTIONS,
    CONF_NOTIFY_FAILED,
    CONF_NOTIFY_ON,
    CONF_NOTIFY_SUCCESS,
    CONF_NOTIFY_TARGETS,
    CONF_NOTIFY_WARNING,
    DOMAIN,
)

if TYPE_CHECKING:
    from .backup import BackupJob
    from .coordinator import ProxmoxCoordinator, ProxmoxData, TaskInfo

_LOGGER = logging.getLogger(__name__)

SERVICE_PREFIX = "service:"
ENTITY_PREFIX = "entity:"
# Backups, die länger zurückliegen, werden nach einem Neustart nicht nachgemeldet
MAX_AGE = timedelta(hours=12)
KEEP_UPIDS = 50

NOTIFY_RESULTS = ["success", "warning", "failed"]
DEFAULT_SETTINGS = {
    CONF_NOTIFY_ACTIONS: [],
    CONF_NOTIFY_ON: ["warning", "failed"],
}
# Frühere Einzelschalter (0.0.3/0.0.4) -> Ergebnis
_LEGACY_FLAGS = {
    CONF_NOTIFY_SUCCESS: "success",
    CONF_NOTIFY_WARNING: "warning",
    CONF_NOTIFY_FAILED: "failed",
}


def target_to_action(target: str) -> dict[str, Any]:
    """Empfänger im alten Format (0.0.3–0.0.7) als Aktion."""
    if target.startswith(ENTITY_PREFIX):
        return {
            "action": "notify.send_message",
            "target": {"entity_id": target[len(ENTITY_PREFIX):]},
            "data": {},
        }
    return {"action": f"notify.{target.removeprefix(SERVICE_PREFIX)}", "data": {}}


def _normalize(raw: dict[str, Any]) -> dict[str, Any]:
    actions = raw.get(CONF_NOTIFY_ACTIONS)
    if actions is None:
        actions = [target_to_action(t) for t in raw.get(CONF_NOTIFY_TARGETS) or []]
    result = {
        CONF_NOTIFY_ACTIONS: list(actions or []),
        CONF_NOTIFY_ON: list(DEFAULT_SETTINGS[CONF_NOTIFY_ON]),
    }
    if CONF_NOTIFY_ON in raw:
        result[CONF_NOTIFY_ON] = [r for r in raw[CONF_NOTIFY_ON] if r in NOTIFY_RESULTS]
    elif any(k in raw for k in _LEGACY_FLAGS):
        defaults = {"success": False, "warning": True, "failed": True}
        result[CONF_NOTIFY_ON] = [
            res for key, res in _LEGACY_FLAGS.items() if raw.get(key, defaults[res])
        ]
    return result


def _pretty_service(service: str) -> str:
    if service == "persistent_notification":
        return "Home Assistant (Benachrichtigung in der Oberfläche)"
    if service.startswith("mobile_app_"):
        return f"Handy-App: {service[11:].replace('_', ' ').title()}"
    return service.replace("_", " ").title()


def available_targets(hass: HomeAssistant) -> list[tuple[str, str]]:
    """Alle möglichen Empfänger als (Wert, Anzeigename)."""
    targets: list[tuple[str, str]] = []
    for service in sorted(hass.services.async_services_for_domain("notify")):
        if service in ("send_message", "notify"):
            continue
        targets.append((f"{SERVICE_PREFIX}{service}", _pretty_service(service)))
    for state in sorted(hass.states.async_all("notify"), key=lambda s: s.entity_id):
        name = state.attributes.get("friendly_name") or state.entity_id
        targets.append((f"{ENTITY_PREFIX}{state.entity_id}", str(name)))
    return targets


def job_settings(options: dict[str, Any], job_id: str | None) -> dict[str, Any]:
    """Einstellungen eines Jobs. Ohne eigene Einstellung gilt die alte globale (0.0.3)."""
    per_job = (options.get(CONF_JOB_NOTIFY) or {}).get(job_id or "")
    if per_job is not None:
        return _normalize(per_job)
    legacy = {k: options[k] for k in (CONF_NOTIFY_TARGETS, *_LEGACY_FLAGS) if k in options}
    return _normalize(legacy)


def parse_vzdump_line(lines: list[str]) -> dict[str, Any] | None:
    """'INFO: starting new backup job: vzdump 100 101 --storage nas --mode snapshot …'."""
    for line in lines:
        marker = "starting new backup job: vzdump"
        if marker not in line:
            continue
        try:
            tokens = shlex.split(line.split(marker, 1)[1])
        except ValueError:
            tokens = line.split(marker, 1)[1].split()
        result: dict[str, Any] = {"vmids": set(), "all": False, "storage": None, "mode": None}
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok.startswith("--"):
                value = tokens[i + 1] if i + 1 < len(tokens) else ""
                key = tok[2:]
                if key == "all":
                    result["all"] = value in ("1", "true")
                elif key == "storage":
                    result["storage"] = value
                elif key == "mode":
                    result["mode"] = value
                elif key == "vmid":
                    result["vmids"].update(int(v) for v in value.split(",") if v.isdigit())
                i += 2
                continue
            if tok.isdigit():
                result["vmids"].add(int(tok))
            i += 1
        return result
    return None


_PERL_SUFFIX = re.compile(r"\s+at /usr/share/perl5/\S+ line \d+\.?$")
_VM_RE = re.compile(r"\b(VM|CT) (\d+)\b")
MAX_REASONS = 5
MAX_REASON_LEN = 220


def extract_reasons(lines: list[str], guests: dict[int, str], warnings: bool = False) -> list[str]:
    """Fehlergründe (bzw. Warnungen) aus dem vzdump-Protokoll.

    Beispiel: 'ERROR: Backup of VM 100 failed - storage 'nas' is not online'
           -> 'Backup of VM 100 (homeassistant) failed - storage 'nas' is not online'
    """
    prefixes = ("WARN:", "WARNING:") if warnings else ("ERROR:", "TASK ERROR:")
    reasons: list[str] = []
    for raw in lines:
        line = raw.strip()
        prefix = next((p for p in prefixes if line.startswith(p)), None)
        if prefix is None:
            continue
        text = _PERL_SUFFIX.sub("", line[len(prefix):].strip())
        if text in ("job errors", ""):
            continue  # Sammelmeldung ohne Inhalt

        def _name(m: re.Match[str]) -> str:
            name = guests.get(int(m[2]))
            return f"{m[1]} {m[2]} ({name})" if name else m[0]

        text = _VM_RE.sub(_name, text, count=1)
        if len(text) > MAX_REASON_LEN:
            text = text[: MAX_REASON_LEN - 1] + "…"
        if text not in reasons:
            reasons.append(text)
    if len(reasons) > MAX_REASONS:
        rest = len(reasons) - MAX_REASONS
        reasons = reasons[:MAX_REASONS] + [f"… und {rest} weitere"]
    return reasons


def match_job(info: dict[str, Any] | None, data: ProxmoxData) -> BackupJob | None:
    """Passenden Backup-Job zu einem vzdump-Aufruf finden."""
    if info is None:
        return None
    candidates = []
    for job in data.backup_jobs:
        if info["storage"] and job.storage != info["storage"]:
            continue
        if info["all"] != job.all_guests:
            continue
        if not job.all_guests and set(job.vmids) != info["vmids"]:
            continue
        candidates.append(job)
    if len(candidates) > 1 and info["mode"]:
        same_mode = [j for j in candidates if j.mode == info["mode"]]
        candidates = same_mode or candidates
    if len(candidates) > 1 and data.managed_job in candidates:
        return data.managed_job
    return candidates[0] if candidates else None


class BackupNotifier:
    """Meldet jedes abgeschlossene Backup genau einmal."""

    def __init__(self, hass: HomeAssistant, coordinator: ProxmoxCoordinator) -> None:
        self.hass = hass
        self.coordinator = coordinator
        self._store: Store[dict[str, Any]] = Store(
            hass, 1, f"{DOMAIN}.{coordinator.config_entry.entry_id}.notify"
        )
        self._notified: list[str] = []
        self._loaded = False

    async def async_check(self, data: ProxmoxData) -> None:
        finished = [t for t in data.recent_backups if not t.running]
        if not self._loaded:
            stored = await self._store.async_load() or {}
            self._loaded = True
            if "notified" in stored:
                self._notified = list(stored["notified"])
            elif stored.get("last_upid"):  # Format aus 0.0.3
                self._notified = [stored["last_upid"]]
                # alles bis einschließlich last_upid gilt als gemeldet
                upids = [t.upid for t in finished]
                if stored["last_upid"] in upids:
                    self._notified += upids[upids.index(stored["last_upid"]):]
            else:
                # Erster Start: vorhandene Backups nicht nachträglich melden
                self._notified = [t.upid for t in finished]
                await self._save()
                return

        new = [t for t in finished if t.upid not in self._notified]
        if not new:
            return
        for task in reversed(new):  # älteste zuerst
            self._notified.append(task.upid)
            await self._save()
            if task.end and dt_util.utcnow() - task.end > MAX_AGE:
                continue
            await self._notify_task(data, task)

    async def _save(self) -> None:
        self._notified = self._notified[-KEEP_UPIDS:]
        await self._store.async_save({"notified": self._notified})

    async def _notify_task(self, data: ProxmoxData, task: TaskInfo) -> None:
        lines = await self.coordinator.async_task_log_head(task.upid)
        job_id = data.task_jobs.get(task.upid)
        job = data.job(job_id) if job_id else match_job(parse_vzdump_line(lines), data)
        settings = job_settings(dict(self.coordinator.config_entry.options), job.id if job else None)
        actions = settings[CONF_NOTIFY_ACTIONS] or []
        if not actions or task.result not in settings[CONF_NOTIFY_ON]:
            return
        reasons: list[str] = []
        if task.result == "failed":
            reasons = extract_reasons(lines, data.guests)
        elif task.result == "warning":
            reasons = extract_reasons(lines, data.guests, warnings=True)
        title, message = self._compose(data, task, job, reasons)
        for action in actions:
            await self._send(action, title, message)

    def _compose(
        self,
        data: ProxmoxData,
        task: TaskInfo,
        job: BackupJob | None,
        reasons: list[str] | None = None,
    ) -> tuple[str, str]:
        node = self.coordinator.node
        text = {
            "success": "erfolgreich",
            "warning": "mit Warnungen beendet",
            "failed": "FEHLGESCHLAGEN",
        }[task.result]
        lines = [f"Backup auf {node} {text}."]
        if job is not None:
            when = job.schedule.describe() if job.schedule else job.schedule_raw
            lines.append(f"Job: {when} ({job.guests_text(data.guests)})")
        if task.start:
            start = dt_util.as_local(task.start).strftime("%d.%m.%Y %H:%M")
            lines.append(f"Start: {start}")
        if task.start and task.end:
            minutes = max(1, round((task.end - task.start).total_seconds() / 60))
            lines.append(f"Dauer: {minutes} min")
        if job and job.storage:
            lines.append(f"Speicher: {job.storage}")
            info = data.storages.get(job.storage)
            if info and info.avail is not None:
                lines.append(f"Frei: {info.avail / 1024**3:.0f} GiB")
        if task.result != "success":
            label = "Grund" if task.result == "failed" else "Warnung"
            if reasons:
                lines.append(f"{label}:")
                lines.extend(f"• {r}" for r in reasons)
            elif task.status:
                lines.append(f"{label}: {task.status}")
        return f"Proxmox {node}: Backup {text}", "\n".join(lines)

    async def _send(self, action: dict[str, Any], title: str, message: str) -> None:
        """Eine in HA ausgewählte Aktion ausführen; Titel und Text setzt die Integration."""
        if action.get("enabled") is False:
            return
        name = str(action.get("action") or action.get("service") or "")
        if "." not in name:
            return
        domain, service = name.split(".", 1)
        data = dict(action.get("data") or {})
        if domain == "notify":
            data["title"] = title
            data["message"] = message
        target = action.get("target") or None
        try:
            await self.hass.services.async_call(
                domain, service, data, blocking=True, target=target
            )
        except Exception:  # noqa: BLE001 – eine kaputte Benachrichtigung darf nichts stoppen
            _LOGGER.exception("Benachrichtigung über %s fehlgeschlagen", name)
