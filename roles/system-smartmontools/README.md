# system-smartmontools

Installs [smartmontools](https://www.smartmontools.org) and configures
`smartd` for drive health monitoring: it templates `/etc/smartd.conf` from
`smartmontools_drives` (`DEVICESCAN` by default, so every detected drive is
monitored), enables the service, and updates the drive database daily at
05:00 via cron. `smartd` mails `smartmontools_email` when a drive reports a
problem.

![A hard disk drive being washed under an unwanted stream of water.](cover.gif)

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `smartmontools_drives` | `['DEVICESCAN']` | Devices to monitor, as `smartd.conf` entries |
| `smartmontools_email` | `charlie@{{ domainname_personal }}` | Address `smartd` mails on problems |
| `smartmontools_scantype` | `-a -o on -S on -n standby,q` | `smartd` flags per device: monitor all attributes, offline testing, attribute autosave, skip disks in standby |
| `smartmontools_schedule` | `(S/../.././02\|L/../../6/03)` | Self-test schedule: short test daily 02:00–03:00, long test Saturday 03:00–04:00 |

## Deploy

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags system-smartmontools
```

Runs on storage and bertha.
