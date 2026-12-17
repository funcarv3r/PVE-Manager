"""Basisklassen für Entitäten.

Geräte je Config-Entry:
- 1. Node: <node>              (Updates, Neustart, Backups)
- 2. VM <id> <name> / 2. CT … (CPU, RAM, Disk)
- 3. Storage <name>           (Belegung, SMART)
- 4. Disk <modell>            (Datenträger, die keinem Storage zugeordnet sind)
- 5. Backup <zeitplan> → <speicher> (je Backup-Job)
Die Nummern sorgen für die Reihenfolge in der Geräteliste.
"""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .backup import BackupJob
from .coordinator import GuestInfo, ProxmoxCoordinator, StorageInfo
from .disks import DiskInfo

MANUFACTURER = "Proxmox Server Solutions"


def node_device_id(coordinator: ProxmoxCoordinator) -> tuple[str, str]:
    return (DOMAIN, f"{coordinator.config_entry.entry_id}_node")


class ProxmoxEntity(CoordinatorEntity[ProxmoxCoordinator]):
    """Entität am Gerät „Node: …“."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ProxmoxCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_translation_key = key
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{key}"
        data = coordinator.data
        self._attr_device_info = DeviceInfo(
            identifiers={node_device_id(coordinator)},
            name=f"1. Node: {coordinator.node}",
            manufacturer=MANUFACTURER,
            model="Proxmox VE",
            sw_version=data.pve_version if data else None,
            configuration_url=coordinator.api.web_url,
        )


class ProxmoxStorageEntity(CoordinatorEntity[ProxmoxCoordinator]):
    """Entität am Gerät „Storage: …“."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ProxmoxCoordinator, storage: str, key: str) -> None:
        super().__init__(coordinator)
        self.storage_name = storage
        entry_id = coordinator.config_entry.entry_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry_id}_storage_{storage}_{key}"
        info = coordinator.data.storages.get(storage)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_storage_{storage}")},
            name=f"3. Storage {storage}",
            manufacturer=MANUFACTURER,
            model=f"Storage ({info.type})" if info else "Storage",
            via_device=node_device_id(coordinator),
        )

    @property
    def info(self) -> StorageInfo | None:
        return self.coordinator.data.storages.get(self.storage_name)

    @property
    def available(self) -> bool:
        return super().available and self.info is not None


class ProxmoxGuestEntity(CoordinatorEntity[ProxmoxCoordinator]):
    """Entität am Gerät „VM: …“ bzw. „CT: …“."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ProxmoxCoordinator, vmid: int, key: str) -> None:
        super().__init__(coordinator)
        self.vmid = vmid
        entry_id = coordinator.config_entry.entry_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry_id}_guest_{vmid}_{key}"
        guest = coordinator.data.guest_info[vmid]
        kind = "lxc" if guest.is_container else "qemu"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_guest_{vmid}")},
            name=guest.label,
            manufacturer=MANUFACTURER,
            model="LXC-Container" if guest.is_container else "QEMU-VM",
            serial_number=str(vmid),
            via_device=node_device_id(coordinator),
            configuration_url=(
                f"{coordinator.api.web_url}/#v1:0:={kind}%2F{vmid}:4:::::::"
            ),
        )

    @property
    def guest(self) -> GuestInfo | None:
        return self.coordinator.data.guest_info.get(self.vmid)

    @property
    def available(self) -> bool:
        return super().available and self.guest is not None


class ProxmoxDiskEntity(CoordinatorEntity[ProxmoxCoordinator]):
    """Entität am Gerät „Disk: …“ (Datenträger ohne Storage-Zuordnung)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ProxmoxCoordinator, devpath: str, key: str) -> None:
        super().__init__(coordinator)
        self.devpath = devpath
        entry_id = coordinator.config_entry.entry_id
        disk = coordinator.data.disks[devpath]
        ident = disk.serial or disk.name
        self._serial = disk.serial
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry_id}_disk_{ident}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_disk_{ident}")},
            name=f"4. Disk {disk.model or disk.name}",
            manufacturer=disk.vendor or None,
            model=disk.model or None,
            serial_number=disk.serial or None,
            via_device=node_device_id(coordinator),
        )

    @property
    def disk(self) -> DiskInfo | None:
        disks = self.coordinator.data.disks
        if self._serial:  # Gerätenamen (sda/sdb) können sich nach Neustart vertauschen
            return next((d for d in disks.values() if d.serial == self._serial), None)
        return disks.get(self.devpath)

    @property
    def available(self) -> bool:
        return super().available and self.disk is not None


def job_device_ident(coordinator: ProxmoxCoordinator, job_id: str) -> str:
    return f"{coordinator.config_entry.entry_id}_job_{job_id}"


def job_label(job: BackupJob) -> str:
    when = job.schedule.describe() if job.schedule else job.schedule_raw
    return f"{when} → {job.storage}"


class ProxmoxJobEntity(CoordinatorEntity[ProxmoxCoordinator]):
    """Entität am Gerät „5. Backup …“ – ein Gerät je Backup-Job."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ProxmoxCoordinator, job_id: str, key: str) -> None:
        super().__init__(coordinator)
        self.job_id = job_id
        entry_id = coordinator.config_entry.entry_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry_id}_job_{job_id}_{key}"
        job = coordinator.data.job(job_id)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, job_device_ident(coordinator, job_id))},
            name=f"5. Backup {job_label(job)}" if job else f"5. Backup {job_id}",
            manufacturer=MANUFACTURER,
            model="Backup-Job",
            serial_number=job_id,
            via_device=node_device_id(coordinator),
            configuration_url=f"{coordinator.api.web_url}/#v1:0:=dc:4:::::::",
        )

    @property
    def job(self) -> BackupJob | None:
        return self.coordinator.data.job(self.job_id)

    @property
    def available(self) -> bool:
        return super().available and self.job is not None


def current_job_ids(coordinator: ProxmoxCoordinator) -> set[str] | None:
    """IDs der Jobs dieses Nodes; None, wenn die Jobliste gerade nicht lesbar war."""
    data = coordinator.data
    if data is None or not data.jobs_loaded:
        return None
    return {j.id for j in data.jobs_for_node(coordinator.node)}
