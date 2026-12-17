"""Tests mit simulierter Proxmox-API."""

import time as _time

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pve_manager.const import DOMAIN

BASE = "https://10.0.0.5:8006/api2/json"
NODE = "pve"

STATUS = {
    "pveversion": "pve-manager/8.4.1/2a5fa54a8503f96d",
    "current-kernel": {"release": "6.8.12-4-pve"},
    "kversion": "Linux 6.8.12-4-pve #1 SMP",
}
UPDATES = [
    {"Package": "pve-manager", "OldVersion": "8.4.1", "Version": "8.4.2", "Title": "x"},
    {"Package": "proxmox-kernel-6.8", "OldVersion": "6.8.12-9", "Version": "6.8.12-10", "Title": "k"},
    {"Package": "libssl3", "OldVersion": "3.0.14", "Version": "3.0.15", "Title": "s"},
]
VERSIONS = [
    {"Package": "proxmox-kernel-6.8.12-4-pve-signed", "CurrentState": "Installed", "Version": "6.8.12-4"},
    {"Package": "proxmox-kernel-6.8.12-9-pve-signed", "CurrentState": "Installed", "Version": "6.8.12-9"},
    {"Package": "proxmox-kernel-6.8", "CurrentState": "Installed", "Version": "6.8.12-9"},
]
STORAGE = [
    {"storage": "usb", "type": "dir", "content": "backup", "total": 4000 * 1024**3,
     "used": 100 * 1024**3, "avail": 3900 * 1024**3, "active": 1, "enabled": 1, "shared": 0},
    {"storage": "local", "type": "dir", "content": "iso,vztmpl,backup", "total": 100 * 1024**3,
     "used": 40 * 1024**3, "avail": 60 * 1024**3, "active": 1, "enabled": 1, "shared": 0},
    {"storage": "local-lvm", "type": "lvmthin", "content": "images,rootdir", "total": 400 * 1024**3,
     "used": 100 * 1024**3, "avail": 300 * 1024**3, "active": 1, "enabled": 1, "shared": 0},
    {"storage": "nas", "type": "nfs", "content": "backup", "total": 4000 * 1024**3,
     "used": 1000 * 1024**3, "avail": 3000 * 1024**3, "active": 1, "enabled": 1, "shared": 1},
]
GUESTS = [
    {"vmid": 100, "name": "homeassistant", "type": "qemu", "node": "pve", "status": "running", "cpu": 0.0523,
     "maxcpu": 2, "mem": 3 * 1024**3, "maxmem": 4 * 1024**3, "disk": 0, "maxdisk": 32 * 1024**3, "uptime": 7200},
    {"vmid": 101, "name": "win11", "type": "qemu", "node": "pve", "status": "stopped", "cpu": 0,
     "maxcpu": 4, "mem": 0, "maxmem": 8 * 1024**3, "disk": 0, "maxdisk": 64 * 1024**3, "uptime": 0},
    {"vmid": 200, "name": "pihole", "type": "lxc", "node": "pve", "status": "running", "cpu": 0.01,
     "maxcpu": 1, "mem": 256 * 1024**2, "maxmem": 512 * 1024**2, "disk": 2 * 1024**3, "maxdisk": 8 * 1024**3, "uptime": 99},
    {"vmid": 300, "name": "andere-node", "type": "qemu", "node": "pve2", "status": "running"},
    {"vmid": 9000, "name": "vorlage", "type": "qemu", "node": "pve", "template": 1, "status": "stopped"},
]
DISKS = [
    {"devpath": "/dev/nvme0n1", "model": "Samsung SSD 980 1TB", "serial": "S64ANS0T", "type": "nvme",
     "size": 1000 * 1024**3, "health": "PASSED", "wearout": 3, "used": "LVM"},
    {"devpath": "/dev/sda", "model": "WD Elements", "serial": "WX12345", "type": "hdd", "vendor": "WD",
     "size": 4000 * 1024**3, "health": "PASSED", "wearout": "N/A", "used": "ext4"},
    {"devpath": "/dev/sdb", "model": "Intenso USB", "serial": "USB999", "type": "hdd",
     "size": 500 * 1024**3, "health": "UNKNOWN", "wearout": "N/A", "used": ""},
]
STORAGE_CFG = [
    {"storage": "local", "type": "dir", "path": "/var/lib/vz"},
    {"storage": "local-lvm", "type": "lvmthin", "vgname": "pve", "thinpool": "data"},
    {"storage": "nas", "type": "nfs", "server": "192.168.1.10", "export": "/backup"},
    {"storage": "usb", "type": "dir", "path": "/mnt/pve/usb"},
]
LVM = {"children": [{"name": "pve", "children": [{"name": "/dev/nvme0n1p3", "leaf": 1}]}]}
DIRS = [{"path": "/mnt/pve/usb", "device": "/dev/sda1", "type": "ext4"}]
SMART_NVME = {"health": "PASSED", "type": "text", "text": "Temperature:                        41 Celsius\nPower On Hours:                     1,234\n"}
JOBS_WITH_HA = [
    {"id": "homeassistant", "enabled": 1, "storage": "nas", "schedule": "mon,thu 02:30", "all": 1,
     "mode": "snapshot", "prune-backups": "keep-daily=7,keep-weekly=4", "next-run": int(_time.time()) + 3600,
     "comment": "Verwaltet von Home Assistant (Proxmox PVE)"},
    {"id": "backup-abc", "enabled": 1, "storage": "local", "schedule": "sun 01:00", "vmid": "101", "mode": "stop"},
]
TASKS = [{"upid": "UPID:pve:1", "starttime": int(_time.time()) - 600, "endtime": int(_time.time()) - 300, "status": "OK"}]
FILES = [{"volid": "nas:backup/vzdump-qemu-100.vma.zst", "vmid": 100, "ctime": int(_time.time()) - 300, "size": 5 * 1024**3}]


def mock_api(aioclient_mock, jobs):
    aioclient_mock.get(f"{BASE}/nodes", json={"data": [{"node": NODE}]})
    aioclient_mock.get(f"{BASE}/nodes/{NODE}/status", json={"data": STATUS})
    aioclient_mock.get(f"{BASE}/nodes/{NODE}/apt/update", json={"data": UPDATES})
    aioclient_mock.get(f"{BASE}/nodes/{NODE}/apt/versions", json={"data": VERSIONS})
    aioclient_mock.get(f"{BASE}/nodes/{NODE}/storage", json={"data": STORAGE})
    aioclient_mock.get(f"{BASE}/cluster/backup", json={"data": jobs})
    aioclient_mock.get(f"{BASE}/cluster/resources", json={"data": GUESTS})
    aioclient_mock.get(f"{BASE}/nodes/{NODE}/tasks", json={"data": TASKS})
    aioclient_mock.get(f"{BASE}/nodes/{NODE}/storage/nas/content", json={"data": FILES})
    for st in ("local", "usb", "local-lvm"):
        aioclient_mock.get(f"{BASE}/nodes/{NODE}/storage/{st}/content", json={"data": []})
    aioclient_mock.get(f"{BASE}/nodes/{NODE}/disks/list", json={"data": DISKS})
    aioclient_mock.get(f"{BASE}/nodes/{NODE}/disks/smart", json={"data": SMART_NVME})
    aioclient_mock.get(f"{BASE}/nodes/{NODE}/disks/lvm", json={"data": LVM})
    aioclient_mock.get(f"{BASE}/nodes/{NODE}/disks/zfs", json={"data": []})
    aioclient_mock.get(f"{BASE}/nodes/{NODE}/disks/directory", json={"data": DIRS})
    aioclient_mock.get(f"{BASE}/storage", json={"data": STORAGE_CFG})
    aioclient_mock.get(
        f"{BASE}/nodes/{NODE}/tasks/UPID:pve:1/log",
        json={"data": [{"n": 1, "t": "INFO: starting new backup job: vzdump --all 1 --storage nas --mode snapshot"}]},
    )
    aioclient_mock.post(f"{BASE}/cluster/backup", json={"data": None})
    aioclient_mock.put(f"{BASE}/cluster/backup/homeassistant", json={"data": None})
    aioclient_mock.post(f"{BASE}/nodes/{NODE}/vzdump", json={"data": "UPID:pve:2"})
    aioclient_mock.post(f"{BASE}/nodes/{NODE}/status", json={"data": None})


ENTRY_DATA = {
    "host": "10.0.0.5", "port": 8006, "token_id": "homeassistant@pve!ha",
    "token_secret": "secret", "verify_ssl": False, "node": NODE, "ssh_enabled": False,
}


async def test_config_flow(hass: HomeAssistant, aioclient_mock) -> None:
    mock_api(aioclient_mock, [])
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "token"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"host": "10.0.0.5", "port": 8006, "token_id": "homeassistant@pve!ha", "token_secret": "secret", "verify_ssl": False},
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "ssh"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"ssh_enabled": False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "PVE Manager: pve"
    assert result["data"]["node"] == NODE
    await hass.async_block_till_done()


async def test_entities_and_actions(hass: HomeAssistant, aioclient_mock) -> None:
    mock_api(aioclient_mock, JOBS_WITH_HA)
    entry = MockConfigEntry(domain=DOMAIN, data=ENTRY_DATA, title="PVE Manager: pve", unique_id="x")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    states = {s.entity_id: s for s in hass.states.async_all()}
    for eid, st in sorted(states.items()):
        print(eid, "=", st.state, dict(st.attributes))

    upd = [s for e, s in states.items() if e.endswith("available_updates")][0]
    assert upd.state == "3"
    kern = [s for e, s in states.items() if e.endswith("kernel_updates")][0]
    assert kern.state == "1"
    reboot = [s for e, s in states.items() if e.endswith("reboot_required")][0]
    assert reboot.state == "on"
    from homeassistant.helpers import entity_registry as er
    ent_reg = er.async_get(hass)
    def job_entity(job_id, key):
        return ent_reg.async_get_entity_id(
            {"sensor": "sensor", "switch": "switch", "button": "button"}[key.split(":")[0]],
            "pve_manager", f"{entry.entry_id}_job_{job_id}_{key.split(':')[1]}",
        )
    sched = states[job_entity("homeassistant", "sensor:job_schedule")]
    assert sched.state == "Mo, Do 02:30"
    assert states[job_entity("homeassistant", "sensor:job_last_result")].state == "success"  # UPID:pve:1
    assert states[job_entity("homeassistant", "sensor:job_backup_count")].state == "1"
    size = states[job_entity("homeassistant", "sensor:job_backup_size")]
    print("GROESSE", size.state, size.attributes)
    assert float(size.state) == 5.0
    assert states[job_entity("backup-abc", "sensor:job_last_result")].state == "unknown"  # noch nie gelaufen
    assert [v for k, v in states.items() if k.endswith("storage_nas_usage")][0].state == "25.0"
    assert not any("install_updates" in e for e in states)  # ohne SSH kein Install-Knopf

    # Namen / Geräte
    assert hass.config_entries.async_get_entry(entry.entry_id).title == "PVE Manager: pve"  # Migration
    from homeassistant.helpers import device_registry as dr
    names = sorted(d.name for d in dr.async_get(hass).devices.values())
    print("GERAETE", names)
    assert "1. Node: pve" in names and "2. VM 100 homeassistant" in names and "2. CT 200 pihole" in names
    assert "3. Storage nas" in names and "4. Disk Intenso USB" in names
    assert "5. Backup Mo, Do 02:30 → nas" in names and "5. Backup So 01:00 → local" in names
    assert not any("andere-node" in n or "vorlage" in n for n in names)

    st = {s.entity_id: s for s in hass.states.async_all()}
    def find(part):
        hits = [v for k, v in st.items() if part in k]
        assert hits, part
        return hits[0]
    assert find("homeassistant_cpu").state == "5.2"
    assert find("homeassistant_ram_usage").state == "75.0"
    assert find("win11_status").state == "stopped"
    assert find("pihole_disk_usage").state == "25.0"
    assert not any("homeassistant_disk_used" in k for k in st)  # VM: keine Belegung
    lvm_smart = find("storage_local_lvm_smart_status")
    assert lvm_smart.state == "ok", lvm_smart
    assert find("storage_local_lvm_temperature").state == "41"
    assert find("storage_local_smart_status").state == "ok"  # /var/lib/vz -> Root-Disk (VG pve)
    assert find("storage_usb_smart_status").attributes["datentraeger"][0]["modell"] == "WD Elements"
    assert find("storage_nas_smart_status").state == "network"
    assert not any("storage_nas_temperature" in k for k in st)
    assert find("intenso_usb_smart_status").state == "ok"
    assert find("intenso_usb_power_on").state == "1234"

    # Backup jetzt
    btn = job_entity("homeassistant", "button:job_backup_now")
    await hass.services.async_call("button", "press", {"entity_id": btn}, blocking=True)
    calls = [c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/vzdump")]
    assert calls and calls[-1][2]["all"] == 1 and calls[-1][2]["storage"] == "nas"

    # Schalter aus
    sw = job_entity("homeassistant", "switch:job_enabled")
    await hass.services.async_call("switch", "turn_off", {"entity_id": sw}, blocking=True)
    put = [c for c in aioclient_mock.mock_calls if c[0] == "PUT"]
    assert put[-1][2]["enabled"] == 0

    # Optionen: Backup ändern
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "backup"})
    assert result["step_id"] == "backup", result
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"job": "homeassistant"})
    assert result["step_id"] == "backup_edit", result
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"enabled": True, "storage": "nas", "weekdays": ["sat"], "time": "03:15:00", "guests": ["100"],
         "mode": "snapshot", "retention": {"keep_last": 0, "keep_daily": 0, "keep_weekly": 4, "keep_monthly": 6, "keep_yearly": 0}, "notification": {"notify_actions": [], "notify_on": []}},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    await hass.async_block_till_done()  # Optionen geändert -> Integration lädt neu
    put = [c for c in aioclient_mock.mock_calls if c[0] == "PUT"][-1][2]
    print("PUT", put)
    assert put["schedule"] == "sat 03:15"
    assert put["vmid"] == "100" and put["all"] == 0
    assert put["prune-backups"] == "keep-weekly=4,keep-monthly=6"

    # Fremden Job bearbeiten: hatte keine Aufbewahrung -> bleibt Speicher-Einstellung
    aioclient_mock.put(f"{BASE}/cluster/backup/backup-abc", json={"data": None})
    aioclient_mock.delete(f"{BASE}/cluster/backup/backup-abc", json={"data": None})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "backup"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"job": "backup-abc"})
    schema_defaults = {str(k): k.default() for k in result["data_schema"].schema if callable(getattr(k, "default", None))}
    assert schema_defaults["guests"] == ["101"] and schema_defaults["weekdays"] == ["sun"] and schema_defaults["mode"] == "stop"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"enabled": True, "storage": "local", "weekdays": ["sun"], "time": "04:00:00", "guests": ["101"],
         "mode": "stop", "retention": {"keep_last": 0, "keep_daily": 0, "keep_weekly": 0, "keep_monthly": 0, "keep_yearly": 0}, "notification": {"notify_actions": [], "notify_on": []}},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    await hass.async_block_till_done()
    put = [c for c in aioclient_mock.mock_calls if c[0] == "PUT" and str(c[1]).endswith("backup-abc")][-1][2]
    print("PUT fremd", put)
    assert put["schedule"] == "sun 04:00" and "prune-backups" not in put and "comment" not in put and "node" not in put

    # Job löschen
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "backup"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"job": "backup-abc"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"enabled": True, "storage": "local", "weekdays": ["sun"], "time": "04:00:00", "guests": [],
         "mode": "stop",
         "delete_job": True, "retention": {"keep_last": 0, "keep_daily": 0, "keep_weekly": 0, "keep_monthly": 0, "keep_yearly": 0}, "notification": {"notify_actions": [], "notify_on": []}},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert any(c[0] == "DELETE" and str(c[1]).endswith("backup-abc") for c in aioclient_mock.mock_calls)
    await hass.async_block_till_done()

    # Job ist in Proxmox weg -> Gerät und Entitäten werden entfernt
    aioclient_mock.clear_requests()
    mock_api(aioclient_mock, [JOBS_WITH_HA[0]])
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    names = sorted(d.name for d in dr.async_get(hass).devices.values())
    print("GERAETE nach Löschen", [n for n in names if n.startswith("5.")])
    assert not any(n.startswith("5. Backup So 01:00") for n in names)
    assert job_entity("backup-abc", "sensor:job_schedule") is None
    assert job_entity("homeassistant", "sensor:job_schedule") is not None

    # Neustart
    rb = [e for e in states if e.endswith("reboot_host")][0]
    await hass.services.async_call("button", "press", {"entity_id": rb}, blocking=True)
    post = [c for c in aioclient_mock.mock_calls if c[0] == "POST" and str(c[1]).endswith("/status")]
    assert post[-1][2]["command"] == "reboot"


async def test_create_job_when_missing(hass: HomeAssistant, aioclient_mock) -> None:
    mock_api(aioclient_mock, [])
    entry = MockConfigEntry(domain=DOMAIN, data=ENTRY_DATA, title="PVE Manager: pve", unique_id="y")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "backup"})
    schema_defaults = {str(k): k.default() for k in result["data_schema"].schema if hasattr(k, "default") and callable(k.default)}
    assert schema_defaults["storage"] == "usb"  # erster Backup-Speicher außer local
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"enabled": True, "storage": "nas", "weekdays": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
         "time": "02:00:00", "guests": [], "mode": "snapshot", "retention": {"keep_last": 0, "keep_daily": 7, "keep_weekly": 4, "keep_monthly": 3, "keep_yearly": 0}, "notification": {"notify_actions": [], "notify_on": []}},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    post = [c for c in aioclient_mock.mock_calls if c[0] == "POST" and str(c[1]).endswith("/cluster/backup")][-1][2]
    print("POST", post)
    assert post["id"] == "homeassistant" and post["schedule"] == "02:00" and post["all"] == 1


async def test_auto_setup_with_root_password(hass: HomeAssistant, aioclient_mock) -> None:
    from unittest.mock import patch

    mock_api(aioclient_mock, [])
    aioclient_mock.post(
        f"{BASE}/access/ticket",
        json={"data": {"ticket": "PVE:root@pam:ABC::sig", "CSRFPreventionToken": "csrf", "username": "root@pam"}},
    )
    aioclient_mock.post(f"{BASE}/access/roles", status=500, json={"data": None, "message": "role 'HomeAssistant' already exists"})
    aioclient_mock.put(f"{BASE}/access/roles/HomeAssistant", json={"data": None})
    aioclient_mock.post(f"{BASE}/access/users", json={"data": None})
    aioclient_mock.put(f"{BASE}/access/acl", json={"data": None})
    import re as _re
    aioclient_mock.post(
        _re.compile(r".*/access/users/homeassistant@pve/token/ha-.*"),
        json={"data": {"full-tokenid": "homeassistant@pve!ha-abc123", "value": "1111-2222"}},
    )

    async def fake_ssh(hass_, host, password, username="root"):
        assert password == "geheim" and host == "10.0.0.5"
        return {"key_file": "/config/.ssh/pve_manager_10.0.0.5", "known_hosts": "/config/.ssh/kh"}

    with patch("custom_components.pve_manager.config_flow.async_setup_ssh_key", fake_ssh), patch(
        "custom_components.pve_manager.config_flow._validate_ssh", return_value={}
    ), patch("custom_components.pve_manager.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "auto"})
        assert result["step_id"] == "auto"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"host": "10.0.0.5", "port": 8006, "password": "geheim", "ssh_enabled": True, "verify_ssl": False},
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY, result
    data = result["data"]
    print("ENTRY", data)
    assert data["token_id"] == "homeassistant@pve!ha-abc123" and data["token_secret"] == "1111-2222"
    assert data["ssh_enabled"] and data["key_file"].endswith("pve_manager_10.0.0.5")
    assert "password" not in data and "geheim" not in str(data)
    ticket_call = [c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/access/ticket")][0]
    assert ticket_call[2]["username"] == "root@pam"
    acl = [c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/access/acl")][0]
    assert acl[2]["users"] == "homeassistant@pve" and acl[2]["path"] == "/"
    assert acl[3]["Cookie"].startswith("PVEAuthCookie=") and acl[3]["CSRFPreventionToken"] == "csrf"
    role_put = [c for c in aioclient_mock.mock_calls if c[0] == "PUT" and "roles" in str(c[1])]
    assert role_put  # vorhandene Rolle wurde aktualisiert


async def test_auto_setup_wrong_password(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(f"{BASE}/access/ticket", status=401, json={"data": None})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "auto"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"host": "10.0.0.5", "port": 8006, "password": "falsch", "ssh_enabled": True, "verify_ssl": False},
    )
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "invalid_password"}


async def test_backup_notifications_per_job(hass: HomeAssistant, aioclient_mock) -> None:
    from homeassistant.core import ServiceCall

    calls: list[tuple[str, ServiceCall]] = []

    def register(name):
        async def _svc(call: ServiceCall) -> None:
            calls.append((name, call))
        hass.services.async_register("notify", name, _svc)

    register("handy")
    register("pushover")

    now = int(_time.time())
    tasks: list[dict] = []
    logs: dict[str, str] = {}

    def install_mocks():
        aioclient_mock.clear_requests()
        aioclient_mock.get(f"{BASE}/nodes/{NODE}/tasks", json={"data": list(tasks)})
        for upid, line in logs.items():
            aioclient_mock.get(
                f"{BASE}/nodes/{NODE}/tasks/{upid}/log",
                json={"data": [{"n": i + 1, "t": t} for i, t in enumerate(line.split("\n"))]},
            )
        mock_api(aioclient_mock, JOBS_WITH_HA)

    # vorhandenes, altes Backup beim Start
    tasks.append({"upid": "UPID:pve:1", "starttime": now - 9000, "endtime": now - 8000, "status": "OK"})
    install_mocks()
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, title="PVE Manager: pve", unique_id="n",
        options={"job_notify": {
            "homeassistant": {"notify_targets": ["service:handy"], "notify_success": False,
                              "notify_warning": True, "notify_failed": True},
            "backup-abc": {"notify_targets": ["service:pushover"], "notify_success": True,
                           "notify_warning": True, "notify_failed": True},
        }},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    assert calls == []

    async def add(upid, status, line, ended=True):
        task = {"upid": upid, "starttime": now - 900}
        if ended:
            task.update(endtime=now - 60, status=status)
        tasks.insert(0, task)
        logs[upid] = line
        install_mocks()
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    ha_line = "INFO: starting new backup job: vzdump --all 1 --storage nas --mode snapshot --compress zstd --node pve"
    abc_line = "INFO: starting new backup job: vzdump 101 --mode stop --storage local --node pve"

    # HA-Job läuft (Status „running“, kein Ende) -> nichts
    await add("UPID:pve:10", None, ha_line, ended=False)
    tasks[0]["status"] = "running"
    install_mocks()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert calls == []
    run = [s for s in hass.states.async_all() if s.entity_id.startswith("sensor.5_backup_mo_do") and s.entity_id.endswith("last_result")][0]
    assert run.state == "running"
    tasks.pop(0)
    await add("UPID:pve:10", "OK", ha_line)
    assert calls == []
    # HA-Job fehlgeschlagen -> handy; zweite Abfrage -> keine Wiederholung
    await add(
        "UPID:pve:11",
        "job errors",
        ha_line + "\nINFO: Starting Backup of VM 100 (qemu)"
        "\nERROR: Backup of VM 100 failed - storage 'nas' is not online at /usr/share/perl5/PVE/VZDump.pm line 1055."
        "\nTASK ERROR: job errors",
    )
    await coordinator.async_refresh()
    assert [c[0] for c in calls] == ["handy"]
    assert "FEHLGESCHLAGEN" in calls[0][1].data["title"]
    assert "Job: Mo, Do 02:30 (alle)" in calls[0][1].data["message"]
    print("FEHLER-NACHRICHT", calls[0][1].data["message"])
    assert "Grund:\n• Backup of VM 100 (homeassistant) failed - storage 'nas' is not online" in calls[0][1].data["message"]
    assert "perl5" not in calls[0][1].data["message"]
    # anderer Job erfolgreich -> pushover
    await add("UPID:pve:12", "OK", abc_line)
    assert [c[0] for c in calls] == ["handy", "pushover"]
    print("NACHRICHT", calls[1][1].data)
    assert "Speicher: local" in calls[1][1].data["message"]
    # unbekannter Aufruf (keinem Job zuzuordnen) -> keine Nachricht
    await add("UPID:pve:13", "job errors", "INFO: starting new backup job: vzdump 999 --storage usb")
    assert len(calls) == 2

    # Formular: Benachrichtigung für den HA-Job ändern
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "backup"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"job": "homeassistant"})
    notif_key = [k for k in result["data_schema"].schema if str(k) == "notification"][0]
    notif = result["data_schema"].schema[notif_key].schema
    defaults = {str(k): k.default() for k in notif.schema if callable(getattr(k, "default", None))}
    assert defaults["notify_actions"] == [{"action": "notify.handy", "data": {}}]  # aus altem Format
    assert defaults["notify_on"] == ["warning", "failed"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"enabled": True, "storage": "nas", "weekdays": ["mon", "thu"], "time": "02:30:00", "guests": [],
         "mode": "snapshot", "retention": {"keep_last": 0, "keep_daily": 7, "keep_weekly": 4, "keep_monthly": 0, "keep_yearly": 0}, "notification": {"notify_actions": [{"action": "notify.handy", "data": {"message": ""}}, {"action": "notify.pushover", "data": {"message": "", "data": {"sound": "siren"}}}], "notify_on": ["success", "warning", "failed"]}},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    await hass.async_block_till_done()
    saved = hass.config_entries.async_get_entry(entry.entry_id).options["job_notify"]
    assert saved["homeassistant"]["notify_actions"][1]["action"] == "notify.pushover"
    assert saved["homeassistant"]["notify_on"] == ["success", "warning", "failed"]

    # gespeicherte Aktion wird ausgeführt: Titel/Text gesetzt, eigene Zusatzdaten bleiben
    coordinator = entry.runtime_data
    calls.clear()
    await add("UPID:pve:20", "OK", ha_line)
    by = {n: c.data for n, c in calls}
    print("AKTIONEN", by)
    assert set(by) == {"handy", "pushover"}
    assert by["pushover"]["data"] == {"sound": "siren"} and "erfolgreich" in by["pushover"]["title"]
    assert saved["backup-abc"]["notify_targets"] == ["service:pushover"]  # anderer Job unverändert


async def test_backup_now_without_ha_job(hass: HomeAssistant, aioclient_mock) -> None:
    """In Proxmox angelegter Job (ohne HA-Kennung) – Knöpfe müssen trotzdem gehen."""
    from homeassistant.exceptions import HomeAssistantError
    import pytest

    foreign = [{"id": "backup-6f1e2d", "enabled": 1, "storage": "nas", "schedule": "02:00",
                "all": 1, "mode": "snapshot", "prune-backups": "keep-last=3"}]
    mock_api(aioclient_mock, foreign)
    entry = MockConfigEntry(domain=DOMAIN, data=ENTRY_DATA, title="PVE Manager: pve", unique_id="f")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    st = {s.entity_id: s for s in hass.states.async_all()}

    assert not any(e.startswith("button.1_node") and "backup" in e for e in st)  # kein allgemeiner Knopf
    main = [e for e in st if e.startswith("button.5_backup") and e.endswith("backup_now")][0]
    await hass.services.async_call("button", "press", {"entity_id": main}, blocking=True)
    vz = [c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/vzdump")]
    assert vz and vz[-1][2]["storage"] == "nas" and vz[-1][2]["all"] == 1
    sched = [s for e, s in st.items() if e.startswith("sensor.5_backup") and e.endswith("schedule")][0]
    assert sched.state == "täglich 02:00"
    per_job = [e for e in st if e.startswith("button.5_backup")]
    print("KNOEPFE", per_job)
    assert len(per_job) == 1


async def test_backup_now_two_foreign_jobs(hass: HomeAssistant, aioclient_mock) -> None:
    from homeassistant.exceptions import HomeAssistantError
    import pytest

    jobs = [
        {"id": "backup-aaa", "enabled": 1, "storage": "nas", "schedule": "sat 02:00", "all": 1, "mode": "snapshot"},
        {"id": "backup-bbb", "enabled": 1, "storage": "usb", "schedule": "sun 03:00", "vmid": "100", "mode": "stop"},
        {"id": "backup-ccc", "enabled": 1, "storage": "nas", "schedule": "sun 03:00", "all": 1, "node": "anderer"},
    ]
    mock_api(aioclient_mock, jobs)
    entry = MockConfigEntry(domain=DOMAIN, data=ENTRY_DATA, title="PVE Manager: pve", unique_id="g")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    st = {s.entity_id: s for s in hass.states.async_all()}

    assert not any(e.startswith("button.1_node") and "backup" in e for e in st)

    from homeassistant.helpers import entity_registry as er
    ent_reg = er.async_get(hass)
    per_job = {}
    for jid in ("backup-aaa", "backup-bbb", "backup-ccc"):
        eid = ent_reg.async_get_entity_id("button", "pve_manager", f"{entry.entry_id}_job_{jid}_job_backup_now")
        if eid:
            per_job[jid] = eid
    print("KNOEPFE", per_job)
    assert set(per_job) == {"backup-aaa", "backup-bbb"}  # Job eines anderen Nodes nicht
    await hass.services.async_call("button", "press", {"entity_id": per_job["backup-bbb"]}, blocking=True)
    vz = [c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/vzdump")][-1][2]
    assert vz["storage"] == "usb" and vz["vmid"] == "100" and vz["mode"] == "stop"
