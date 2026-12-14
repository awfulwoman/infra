# Gateway

This role deploys the [`gateway`](https://github.com/awfulwoman/gateway) MCP server and reminders
API as a Docker container, built and published to `ghcr.io/awfulwoman/gateway`.

It serves two surfaces on one port (4000), fronted by a single Traefik router:

- `/mcp` — streamable-HTTP MCP for the callers in
  `composition_gateway_server_auth_clients` (Claude Code, opencode, hermes,
  chives, laptop, `gw` CLI), with bearer auth: one labelled token per caller.
- `/v1/*` — the native reminders JSON-HTTP API for phone and iPad clients, with auth through
  `composition_gateway_reminders_api_tokens`.

Every `/mcp` request is logged one-JSON-line-per-call (caller label, tool, full arguments,
status, duration) — to `docker compose logs gateway` prefixed `usage `, and to
`{{ composition_root }}/logs/usage.jsonl` (rotating). `/v1/*` is not logged; it is slated for
removal (gateway issue [#1](https://github.com/awfulwoman/gateway/issues/1)).

[`system-apple-reminders-server`](../system-apple-reminders-server),
[`system-apple-calendar-server`](../system-apple-calendar-server), and
[`system-apple-contacts-server`](../system-apple-contacts-server) back Reminders,
Calendar, and Contacts. All three run natively on **Malcolm**, a different host,
because EventKit and Contacts need a macOS GUI session for their permission grant. None
of the three can move into the container. Gateway reaches all three over the infra zone
that bertha serves, not the shared Docker network. Calendar replaces the previous
Google Calendar OAuth backend. Contacts replaces the previous Radicale/CardDAV backend.

The Obsidian notes and issues tools read and write a vault bind-mounted from the host.
This role does **not** sync that vault. It is a Syncthing folder declared in
`syncthing_folders` (see [`system-syncthing-config`](../system-syncthing-config));
point `composition_gateway_obsidian_vault_path` at its path on this host.

## Key variables

| Variable | Default | Description |
|----------|---------|-------------|
| `composition_gateway_obsidian_vault_path` | *(none — required)* | Host path to a synced Obsidian vault, bind-mounted at `/vault` |
| `composition_gateway_mail_archive_server_base_url` | `http://mail-archive-server:4103` | Email tool backend (`composition-mail-archive-server`), reached by container name on the shared Docker network — the archive is the sole holder of mail credentials |
| `composition_gateway_mail_archive_server_bearer_token` | 1Password `App - Mail Archive Server` › `gateway token` | Bearer token the archive checks |
| `composition_gateway_malcolm_host` | Malcolm's infra-zone FQDN | Name bertha answers split-horizon; backs the three Apple-server base URLs below |
| `composition_gateway_calendar_server_base_url` | Malcolm's infra-zone FQDN, port 4101 | apple-calendar-server backend for Calendar (see `system-apple-calendar-server`) |
| `composition_gateway_calendar_server_bearer_token` | 1Password `App - Apple Calendar Server` › `gateway token` | Shared secret with `system-apple-calendar-server` |
| `composition_gateway_github_repo` | `awfulwoman/meta` | Repo backing the issues tools (`GATEWAY_GITHUB__REPO`) |
| `composition_gateway_github_item` / `composition_gateway_github_token_field` | `External - GitHub` / `gateway issues token` | 1Password item and field read into `GATEWAY_GITHUB__TOKEN` |
| `composition_gateway_karakeep_base_url/api_key` | karakeep subdomain + 1Password `App - Karakeep` › `api token` | Karakeep bookmarking service |
| `composition_gateway_micropub_base_url/token` | `indie.{{ domainname_personal }}` + 1Password `App - Micropub Server` › `gateway token` | Draft-post tools; token carries `draft update media` scopes, not `delete` |
| `composition_gateway_webmentions_base_url/token` | `webmention.{{ domainname_personal }}` + 1Password `App - Webmention Server` › `admin api token` | Webmention review tools: list, approve, reject, send |
| `composition_gateway_ebay_client_id/client_secret/marketplace` | 1Password `External - eBay` + `EBAY_DE` | eBay Browse API (read-only listings and search) |
| `composition_gateway_owntracks_*` | owntracks-recorder subdomain | Location tool |
| `composition_gateway_reminders_api_tokens` | 1Password `App - Gateway` › `reminders api token iphone` | Bearer tokens for `/v1/*` (device clients) |
| `composition_gateway_reminders_nominatim_url` | `https://nominatim.openstreetmap.org` | Geocoding for the reminders API (hosted public API; the local composition never worked, #299) |
| `composition_gateway_reminders_server_base_url` | Malcolm's infra-zone FQDN, port 4100 | apple-reminders-server backend for Reminders (see `system-apple-reminders-server`) |
| `composition_gateway_reminders_server_bearer_token` | 1Password `App - Apple Reminders Server` › `gateway token` | Shared secret with `system-apple-reminders-server` |
| `composition_gateway_contacts_server_base_url` | Malcolm's infra-zone FQDN, port 4102 | apple-contacts-server backend for Contacts (see `system-apple-contacts-server`) |
| `composition_gateway_contacts_server_bearer_token` | 1Password `App - Apple Contacts Server` › `gateway token` | Shared secret with `system-apple-contacts-server` |
| `composition_gateway_semaphore_base_url` | `https://semaphore.{{ domainname_infra }}` | Ansible Semaphore UI (see `composition-semaphore`) |
| `composition_gateway_semaphore_token` | 1Password `App - Semaphore` › `gateway api token` | Semaphore API token (Admin → API Tokens), not the admin password. Read-only inspection tools; starting a run is playrunner's job. Empty drops the tools |
| `composition_gateway_server_auth_clients` | `jarvis`, `laptop`, `gw-cli`, `hermes`, `claude`, `opencode` — each a field on 1Password `App - Gateway` | Labelled bearer tokens for `/mcp`; the label is the caller name in the usage log. Empty-valued entries are dropped |
| `composition_gateway_usage_log_container_path` | `/var/log/gateway/usage.jsonl` | In-container path for the JSONL usage log; bind-mounted from `{{ composition_root }}/logs` |

## Secrets

Every credential is read from 1Password at playbook runtime through
`onepassword_connect` lookups — nothing is vaulted in the repo anymore. The
GitHub PAT for the Issues tool is fetched on the controller, so the Connect
token never reaches the target (`op://Infra/External - GitHub/gateway issues
token`). To rotate any secret, change it in 1Password and run the role again.

`composition_gateway_server_auth_clients` holds one labelled secret per
`/mcp` caller, each a field on the `App - Gateway` item in 1Password:
`mcp token` (jarvis), `mcp token laptop`, `mcp token gw-cli`,
`mcp token hermes`, `mcp token claude` and `mcp token opencode`. Make each
with `openssl rand -hex 32`.

Each new secret must also be set on the client: `Authorization: Bearer
<secret>` in the client's `mcpServers.gateway` config (laptop, Claude Code),
`GATEWAY_TOKEN=<secret>` where the `gw` CLI runs, `mcp token hermes` is
consumed by [`composition-hermes-agent`](../composition-hermes-agent), and
`mcp token opencode` by [`system-opencode`](../system-opencode) —
`jarvis` reuses the original `mcp token` so
[`composition-jarvis`](../composition-jarvis) is unchanged.

The Semaphore token is a *Semaphore API token* minted in the Semaphore UI under
Admin → API Tokens for the admin account — it is not the admin password and not the
`fleet_key` SSH key that `composition-semaphore` installs. It belongs on the `App - Semaphore` item in 1Password, in the field `gateway api token`.

## Volumes

| Path | Purpose |
|------|---------|
| `composition_gateway_obsidian_vault_path` (host) → `/vault` | Obsidian vault, read/write |
| `{{ composition_root }}/logs` (host) → `/var/log/gateway` | `usage.jsonl` request log, rotating |

Reminders, Calendar, and Contacts have no local volume here. They live in the real
Reminders, Calendar, and Contacts apps on Malcolm, fronted by their own sidecar services.

## Deploy

Runs on homebrain and storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=gateway
```

## DNS

Registers subdomain: `gateway`
