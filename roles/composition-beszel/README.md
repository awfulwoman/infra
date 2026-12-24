# Beszel hub

[Beszel](https://github.com/henrygd/beszel) is a lightweight monitoring hub:
host CPU, memory, disk, network and temperature, Docker container statistics,
S.M.A.R.T. and ZFS health, systemd units, and endpoint monitors, with
per-metric alerts. The hub runs on camina at `beszel.{{ domainname_infra }}`.

The agents are a separate composition, `composition-beszel-agent`, on camina
and on every other host. This role is the hub alone.

The hub is a PocketBase application, so its whole data set is also a REST API
(`/api/collections/<name>/records`) for an agent to read. See the notes on that
below.

## Addresses

| Address | Who uses it |
|---------|-------------|
| `https://beszel.<domainname_infra>` | People, through Traefik |
| `http://<camina tailnet address>:8090` | Agents, from `beszel_hub_api_url` |
| `127.0.0.1:8090` | The hub's own health checks on camina |

Agents use the tailnet address because it needs no DNS answer and no
certificate: bertha serves the private name, and public01 could not route to
the LAN address behind it.

## The first account

The hub creates it from `USER_EMAIL` / `USER_PASSWORD`, read once at the first
start. Both come from `group_vars/infra/core.yaml`; the password is the
generated field `admin password` in the 1Password item `App - Beszel`.
Provision it before the first deploy:

```bash
OP_CONNECT_TOKEN_WRITE=… ansible-playbook playbooks/utility/provision-secrets.yaml -e subject=beszel
```

Changing the 1Password value later does not change an initialised account.

## The token the agents use

The role logs in after the hub starts and turns on a **permanent universal
token**. That token is what lets an agent register itself without a system
record existing first, and every agent reads it from the API. It belongs to the
admin account, so any agent that holds it can join as that account; it lives
only in each agent's `0600` environment file.

Deploy this role before any agent: an agent with no token fails with a message
saying so.

## Data

`{{ composition_config }}/data` holds the hub's SQLite database, users, alert
rules and metric history. ZFS policy is `low`: the account and the agents
rebuild from these roles, and only the history is worth a snapshot.

## Notes

- **No shell in the image.** The health check uses the binary's own
  `beszel health` subcommand.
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

## DNS

Registers subdomain: `beszel`
