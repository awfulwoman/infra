# Beszel

[Beszel](https://github.com/henrygd/beszel) is a lightweight monitoring hub:
host CPU, memory, disk, network and temperature, Docker container statistics,
S.M.A.R.T. and ZFS health, systemd units, and endpoint monitors, with
per-metric alerts. It runs on camina at `beszel.{{ domainname_infra }}`.

The hub is a PocketBase application, so its whole data set is also a REST API
(`/api/collections/<name>/records`) for an agent to read. See the notes on that
below.

## What runs

| Service | Image | Notes |
|---------|-------|-------|
| `beszel-hub` | `henrygd/beszel:0.21.2` | Web UI and API on 8090. Published on `127.0.0.1` only; Traefik serves it. |
| `beszel-agent` | `henrygd/beszel-agent:0.21.2-alpine` | Monitors camina. Host network for interface statistics. |

Only camina has an agent today. To monitor another host, either add a
`composition-beszel-agent` role that reuses `composition_beszel_agent_port` and
the token, or copy the agent service into that host's own composition list.

## First start

The hub needs two values that only exist after it runs: its public key, and a
token for the agent. The role therefore starts the hub alone, reads both from
the hub API, writes them into the agent's environment file, and then starts the
agent.

Registration uses a **permanent universal token**. The hub creates the system
record on the agent's first connection, so nothing is added by hand. The token
belongs to the admin account, and any agent that holds it can join as that
account. The agent environment file is `0600`.

Universal-token registration fills the system's `host` from the connection's
source address, which is the Docker gateway. The role corrects it to
`host_ipv4` afterwards, so the hub's SSH fallback reaches the agent.

The account comes from `USER_EMAIL` / `USER_PASSWORD`, read once at the first
start. `App - Beszel` / `admin password` in 1Password holds the password:
provision it before the first deploy, and note that changing it later does not
change an initialised account.

## Variables

| Variable | Default | Meaning |
|----------|---------|---------|
| `composition_beszel_hub_port` | `8090` | Hub port on the host's loopback |
| `composition_beszel_hub_url` | `https://beszel.<domainname_infra>` | `APP_URL`, used in notification links |
| `composition_beszel_admin_email` | `admin@<domainname_personal>` | First account |
| `composition_beszel_agent_enabled` | `true` | Run the agent on this host |
| `composition_beszel_agent_port` | `45876` | Agent listener |
| `composition_beszel_agent_hostname` | `host_name_short` | System name in the hub |

## Data

`{{ composition_config }}/data` holds the hub's SQLite database, users, alert
rules and metric history. `{{ composition_config }}/agent` holds the agent's
fingerprint and cache. ZFS policy is `low`: the account and the agent rebuild
from this role, and only the history is worth a snapshot.

## Notes

- **No shell in the hub image.** Its health check uses the binary's own
  `beszel health` subcommand. The agent's uses `agent health`.
- **The alpine agent image** carries `zpool` and `zfs`; the plain image does
  not. `/dev/zfs` is declared under `devices:`, not `volumes:`: mounted as a
  volume the node appears but the device cgroup still denies the open, and
  libzfs reports only "Failed to initialize the libzfs library".
- **systemd monitoring needs `apparmor:unconfined`.** The docker-default
  profile denies the agent's D-Bus `Hello`, so it collects no services and
  says so only at `LOG_LEVEL=debug`. Upstream documents the same switch.
- **One container reports no stats.** Wiki.js returns "bad memory stats" to the
  agent every minute (upstream issue #144). The rest of the containers are
  unaffected, and the error is in the agent log only.
- **S.M.A.R.T. is not enabled.** `smartmontools` on camina already publishes
  disk health to MQTT, and enabling it needs `SYS_RAWIO` plus mapped block
  devices. Add the capability and devices if Beszel's own view is wanted.
- **The agent listens on the LAN** because host networking is required for
  interface statistics. It accepts only the hub's SSH key, and the WebSocket
  connection is the path in use.
- **Pinned versions.** Renovate updates the tags in `docker-compose.yaml.j2`.
  The MCP server and static API keys are on upstream `main` but not in any
  release; this role will gain them when 0.22 ships.

## API for an agent

Create a user with the `readonly` role and share the systems it may read. An
agent then logs in, keeps the session token, and reads `systems`,
`system_stats`, `containers`, `container_stats`, `smart_devices`, `zfs_pools`,
`systemd_services`, `network_monitors` and `alerts_history`. Collection rules
block every write for that role.

## Deploy

```bash
ansible-playbook playbooks/hosts/minipc-8gb-camina/core.yaml --tags composition -e target_composition=beszel
```

Provision the password first:

```bash
OP_CONNECT_TOKEN_WRITE=… ansible-playbook playbooks/utility/provision-secrets.yaml -e subject=beszel
```

## DNS

Registers subdomain: `beszel`
