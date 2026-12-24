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

The Authentik client secret for the OIDC provider is a separate field on the
`App - Authentik` item, provisioned with `playbooks/utility/provision-secrets/authentik-beszel.yaml`:

```bash
OP_CONNECT_TOKEN_WRITE=… ansible-playbook playbooks/utility/provision-secrets.yaml -e subject=authentik-beszel
```

## The read-only account

Agent sessions read the hub through the account in `beszel_agent_email` /
`beszel_agent_password` (1Password item `App - Beszel`, field `agent password`).
The role creates it with the `readonly` role on its first deploy, checks it can
sign in, and pushes the password when the 1Password field changes — rotating it
there is the way to rotate it.

The hub runs with `SHARE_ALL_SYSTEMS`, so a `readonly` user sees every system
without being added to each one. The role is still refused every write to
systems, tokens and other users and cannot promote itself; it may create alert
rules of its own, which only it can see. If someone promotes the account in the
hub's UI, the next deploy puts `readonly` back. Password sign-in must stay
enabled for this account: it cannot sign in through OIDC.

## OIDC sign-in

Set `composition_beszel_oidc: true` (the default) and the role writes the
provider into the hub's database through the superuser API: app, secret and
callback address all come from the app's entry in `authentik_oidc_apps`
(`group_vars/infra/authentik.yaml`), and Authentik must be deployed first. The
role owns the whole provider list, and detects a rotated secret by a hash of
the applied configuration in `{{ composition_config }}/oidc.sha256` — the
secret is write-only, so the hub never returns it.

Beszel refuses a sign-in unless the email claim reports `email_verified: true`,
which Authentik 2025.10 and later default to false; the app's entry sets
`email_verified: true` and the `composition-authentik` blueprint swaps in an
email scope mapping that asserts it. Only Authentik admins reach the app.
Signing in creates a Beszel user in the default `user` role. The role raises
`beszel_hub_owner_email`'s account to admin on the next deploy, once the
account exists — so the owner signs in once, and the promotion happens with the
next deploy. Password login stays on beside it.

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

An agent logs in with the read-only account and reads `systems`, `system_stats`,
`containers`, `container_stats`, `smart_devices`, `zfs_pools`,
`systemd_services`, `network_monitors` and `alerts_history`. Collection rules
block every write for that role. The role owns the read-only account and the
hub's OIDC provider list; it fixes a hand edit to either on the next deploy.

## Deploy

```bash
ansible-playbook playbooks/hosts/minipc-8gb-camina/core.yaml --tags composition -e target_composition=beszel
```

## DNS

Registers subdomain: `beszel`
