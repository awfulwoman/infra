# mcp-pim

This role deploys the [`mcp-pim`](https://github.com/awfulwoman/mcp-pim) MCP
server, built and published to `ghcr.io/awfulwoman/mcp-pim` — calendar,
reminders and contacts split out of the gateway monolith
([meta#76](https://github.com/awfulwoman/meta/issues/76)).

It serves one surface: `/mcp` (streamable HTTP, port 4203) with 18 tools, 6 each
for calendar, reminders and contacts. The data lives in Charlie's real Apple
Calendar, Reminders and Contacts on Malcolm, fronted by
[`system-apple-calendar-server`](../system-apple-calendar-server),
[`system-apple-reminders-server`](../system-apple-reminders-server) and
[`system-apple-contacts-server`](../system-apple-contacts-server). Those run
natively on Malcolm, reached over the infra zone bertha serves. Writes are real
and sync to every Apple device.

Every `/mcp` request is logged one JSON line per call, to `docker compose logs`
prefixed `usage ` and to `{{ composition_root }}/logs/usage.jsonl` (rotating).

## Key variables

| Variable | Default | Description |
|----------|---------|-------------|
| `composition_mcp_pim_malcolm_host` | Malcolm's infra-zone FQDN | Backs the three base URLs below |
| `composition_mcp_pim_{reminders,calendar,contacts}_server_base_url` | Malcolm, ports 4100 / 4101 / 4102 | The three Apple servers |
| `composition_mcp_pim_*_server_bearer_token` | 1Password `App - Apple … Server` › `gateway token` | Reused from gateway — not new secrets |
| `composition_mcp_pim_reminders_nominatim_url` | `https://nominatim.openstreetmap.org` | Geocoding for reminder locations |
| `composition_mcp_pim_server_auth_clients` | `opencode`, `claude`, `hermes` — fields on 1Password `App - MCP Pim` | Labelled bearer tokens for `/mcp` |
| `composition_mcp_pim_usage_log_container_path` | `/var/log/mcp-pim/usage.jsonl` | In-container usage-log path |

## Secrets

The Apple-server tokens are reused. The per-caller `/mcp` tokens are generated
in 1Password by `playbooks/utility/provision-secrets/mcp-pim.yaml`. **That spec
must have run before this role can deploy.** Client entry name is `pim`:
opencode via `system-opencode`, Claude Code via the agents repo's
`mcp/mcp-pim-headers.py`, hermes-jarvis via `composition_hermes_jarvis_mcp_env`.

## Deploy

Runs on server-64gb-storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mcp-pim
```

A new subdomain also needs bertha's zone re-render (`tags: [infra-named]`) and a
gatus re-render (`target_composition: gatus`).

## DNS

Registers subdomain: `mcp-pim`
