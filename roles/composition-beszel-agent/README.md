# Beszel agent

[Beszel](https://github.com/henrygd/beszel)'s agent for one host. It reports
CPU, memory, disk, network, temperature, Docker container statistics,
S.M.A.R.T. data for fixed disks, ZFS pool health, systemd units and endpoint
monitors to the hub in `composition-beszel` on camina.

No web UI, so no DNS label. The container name is `beszel-agent`.

## How it authenticates

The agent registers with the hub's **permanent universal token**, so no system
record is created by hand: the hub makes one named after `SYSTEM_NAME` on the
first connection. The role reads the token and the hub's public key from the
hub API at deploy time, using `beszel_admin_email` / `beszel_admin_password`
from `group_vars/infra/core.yaml`, and writes them into
`{{ composition_root }}/.environment_vars` with mode `0600`.

The hub must therefore be deployed first. A missing token fails the play with
that instruction rather than starting an agent that would sit idle.

Registration fills the system's `host` from the connection's source address,
which is not the address the hub would dial for SSH, so the role corrects the
record to `host_ipv4` afterwards.

## S.M.A.R.T.

`composition_beszel_agent_smart` reads the **fixed** disks from
`ansible_facts['devices']` and maps them under `devices:`, with `SYS_RAWIO` for
SATA and `SYS_ADMIN` when an NVMe namespace is present. An NVMe namespace is
mapped to its controller (`/dev/nvme0n1:/dev/nvme0`), which is what some drives
need before they report capacity.

Removable disks are skipped on purpose. Docker refuses a `devices:` path that
does not exist, so an unplugged USB disk would stop the container from starting
at all, and `smartctl` rarely reads S.M.A.R.T. through a USB bridge anyway. A
host that needs one mapped regardless sets
`composition_beszel_agent_smart_devices` to its own list of kernel names.

## Variables

| Variable | Default | Meaning |
|----------|---------|---------|
| `composition_beszel_agent_port` | `45876` | Agent listener |
| `composition_beszel_agent_hostname` | `host_name_short` | System name in the hub |
| `composition_beszel_agent_smart` | `true` | Collect S.M.A.R.T. |
| `composition_beszel_agent_smart_devices` | `[]` | Kernel names to use instead of detection |

## Host access

The agent needs host-level data, so the container is more privileged than most
compositions:

| What | Why |
|------|-----|
| `network_mode: host` | Interface statistics |
| `security_opt: apparmor:unconfined` | The docker-default profile denies the D-Bus `Hello`, so systemd collection silently returns nothing |
| `/var/run/docker.sock` (read-only) | Container statistics |
| `/var/run/dbus/system_bus_socket` (read-only) | systemd units and timers |
| `/dev/zfs`, when present | ZFS pools, datasets, scrub status |
| fixed disks, `SYS_RAWIO` / `SYS_ADMIN` | S.M.A.R.T. |

Character devices are declared under `devices:`, not `volumes:`: as a volume
the node appears in the container but the device cgroup still denies the open
(EPERM), which libzfs reports as "Failed to initialize the libzfs library".

## Data

`{{ composition_config }}/state` holds the agent fingerprint and cache. ZFS
policy is `none`: both are rebuilt on the next start.

## Deploy

```bash
ansible-playbook playbooks/hosts/<host>/core.yaml --tags composition -e target_composition=beszel-agent
```

One known noise source: Wiki.js reports "bad memory stats" to the agent
(upstream issue #144). It costs that container its statistics, not the others.
