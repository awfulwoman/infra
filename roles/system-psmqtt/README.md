# system-psmqtt

Installs [psmqtt](https://github.com/eschava/psmqtt), which publishes host
metrics (CPU, memory, load, uptime, disk usage) to the MQTT broker, and runs it
as a service: a systemd unit on Linux, a LaunchAgent on macOS. It speaks Home
Assistant's MQTT discovery protocol, so every host turns up in Home Assistant as
a device named after the inventory name, with an entity per metric and no manual
configuration in HA.

psmqtt is installed from PyPI into its own virtualenv and runs unprivileged —
as the `psmqtt` system user on Linux, as the login user on macOS. It reads the
host's counters and its config and writes nothing, so the Linux unit is
sandboxed accordingly.

The role is included by `bootstrap-ubuntu-server` and `bootstrap-macos-server`,
which puts it on every managed host in the inventory.

## Published metrics

Each row is one Home Assistant entity: `sensor.<host>_<name>`.

| Metric | Task | Topic | Every |
|---|---|---|---|
| CPU Usage (%) | `cpu_percent total` | `cpu/percent` | 1 min |
| Load Average, 1 minute (%) | `getloadavg last1min` | `load/1min` | 1 min |
| Memory Usage (%) | `virtual_memory percent` | `memory/percent` | 1 min |
| Memory Free (%) | `virtual_memory percent`, `100 - x` formatter | `memory/free/percent` | 1 min |
| Memory Available (bytes) | `virtual_memory available` | `memory/available` | 1 min |
| Swap Usage (%) | `swap_memory percent` | `memory/swap/percent` | 1 min |
| Uptime (seconds) | `boot_time` | `boot_time/uptime` | 5 min |
| Root Disk Usage (%) | `disk_usage percent <path>` | `disk/<pool>/percent` | 5 min |
| Disk Free (bytes) | `disk_usage free <path>` | `disk/<pool>/free` | 5 min |

Topics are published under `psmqtt/<host_name>/`. The load average is a
percentage of all cores, which is what psmqtt's `percent` mode reports.

Only mounted filesystems are published: a host without `/fastpool` or
`/slowpool` gets no entity for it. psmqtt itself is strict — a task pointing at
a path that does not exist only ends up in its error topic — and `disk_usage`
on a plain directory reports the filesystem above it, so measuring an unmounted
`/fastpool` would just repeat Root's numbers.

A ZFS pool root is not always a mount point: camina mounts
`fastpool/compositions`, not `/fastpool`. Each candidate therefore resolves to
the shallowest mount at or below it, and free space is pool-wide, so the pool is
measured whichever dataset happens to be mounted.

On Linux the mount table is read from `findmnt`, not from
`ansible_facts.mounts`. The fact collector drops every ZFS mount, because
`/proc/mounts` gives the dataset name (`fastpool`) as the device and it skips
devices that are neither a path nor `host:/path`. macOS has no `findmnt`; the
role rewrites `mount` output into the same one-line-per-mount shape.

ZFS pools get a free-space entity but no percentage. `statvfs` on a dataset
counts only that dataset's own referenced bytes as used, so `disk_usage percent`
on `/fastpool/compositions` reads 0.0 while the pool holds 4.4 GB. Free space is
pool-wide and correct (24.8 GB on camina, matching `zfs-api`), so the percentage
is rendered only for non-ZFS filesystems. For pool size and allocation, `zfs-api`
already has the authoritative numbers.

Memory Free is derived rather than read: it formats `virtual_memory percent`
(used) as `100 - x`, which is available/total. psutil's own `free` field is
deliberately not used — on Linux it is `MemFree`, which excludes the reclaimable
page cache and therefore reads far lower than the memory a process can actually
use.

psmqtt sets `expire_after` on every entity it discovers, to 1.5× that metric's
interval. If psmqtt stops (or the broker cannot be reached), the entities turn
`unavailable` rather than showing a stale value.

## Variables

| Variable | Default | Description |
|---|---|---|
| `system_psmqtt_version` | pinned in `defaults` | psmqtt version to install |
| `system_psmqtt_broker_host` | `mqtt.{{ domainname_infra }}` | MQTT broker |
| `system_psmqtt_broker_port` | `1883` | MQTT broker port |
| `system_psmqtt_user` | `psmqtt` | Linux: user the systemd unit runs as |
| `system_psmqtt_topic_prefix` | `psmqtt/<host_name>` | Root of every published topic |
| `system_psmqtt_ha_device_name` | `<host_name>` | HA device name and discovery ID |
| `system_psmqtt_interval_fast` | `every 1 minute` | Period for CPU, load and memory |
| `system_psmqtt_interval_slow` | `every 5 minutes` | Period for disks and uptime |
| `system_psmqtt_disk_candidates` | `/`, `/fastpool`, `/slowpool` | Filesystems to report, with the HA name and topic segment for each |
| `system_psmqtt_base_dir` | `/opt/psmqtt`, or `/opt/awfulwoman/psmqtt` on macOS | Virtualenv and log location |
| `system_psmqtt_config_dir` | `/etc/psmqtt`, or `/usr/local/etc/psmqtt` on macOS | Where the config is written |
| `system_psmqtt_python_version` | `3.13` | macOS: interpreter `uv` builds the venv with |
| `system_psmqtt_plist_label` | `com.awfulwoman.psmqtt` | macOS: LaunchAgent label |

The two interval variables must stay different: psmqtt uses the cron expression
as the schedule key, so two schedules with the same period collapse into one
and the first is silently dropped.

The broker is anonymous, like the other publishers in this repository. There is
no credential to set.

## Deploy

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags system-psmqtt
ansible-playbook playbooks/hosts/apple-macmini-m4-16gb-malcolm/core.yaml --tags system-psmqtt
```

Then check the service and, on the broker, that data is arriving:

```bash
systemctl status psmqtt                      # Linux
launchctl print gui/$(id -u)/com.awfulwoman.psmqtt   # macOS
mosquitto_sub -h mqtt.<domain> -t 'psmqtt/<host>/#'
```

In Home Assistant the sensors appear under **Settings → Devices** as a device
named after the host. Discovery messages are published when psmqtt starts and
whenever it sees HA restart, so a renamed device or a new metric shows up after
`systemctl restart psmqtt`.

## Adding a metric

Add the task to `templates/psmqtt.yaml.j2` in the schedule block for the period
you want, give it a `topic` (it must be unique — without one, two tasks of the
same name collide on a single topic) and an `ha_discovery` block. Every option
in `ha_discovery` is validated by psmqtt on startup, including the unit of
measurement against Home Assistant's constant list, so a bad value fails the
service rather than silently publishing nothing.

## Design notes

- The version is pinned and marked for Renovate, so upgrades arrive as PRs
  rather than on the next unattended nightly run.
- `/opt/psmqtt` rather than a distro package: psmqtt is not packaged for
  Ubuntu, and a virtualenv keeps its pinned dependency set off the system
  Python.
- SMART data is deliberately not published. `smartctl` needs root, and the
  role keeps the service unprivileged; `system-smartmontools` covers drive
  health by mail. It would not work on Apple hardware either: internal NVMe
  wants `-d nvme` and root, and USB bridges usually pass nothing through.
- The macOS LaunchAgent lives in the login session, like every other Mac
  service role here, so it needs someone logged in. Malcolm always is — the
  apple-*-server roles require the same session for EventKit.
- macOS temperature and fan sensors are not published: psutil implements
  `sensors_temperatures`/`sensors_fans` on Linux and FreeBSD only.
- macOS swap reads high (95 % on Malcolm). That is psutil's `swap_memory` on the
  dynamic swap file, which grows under memory pressure instead of staying a fixed
  size, so the percentage is not comparable with Linux swap.
