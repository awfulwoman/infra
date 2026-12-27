# mcp-karakeep

This role deploys the [`mcp-karakeep`](https://github.com/awfulwoman/mcp-karakeep)
MCP server, built and published to `ghcr.io/awfulwoman/mcp-karakeep`. It is
the Karakeep half of `mcp-knowledge` (awfulwoman/meta#77), split out so the
bookmark tools and the Obsidian vault tools have separate tokens, separate
usage logs and separate failure domains. The vault half is
[`composition-mcp-obsidian`](../composition-mcp-obsidian).

It serves one surface: `/mcp` (streamable HTTP, port 4207) with 20 tools for
Karakeep bookmarks, tags and lists, including permanent deletes
(`delete_bookmark`, `delete_tag`, `delete_list`). `list_tags` is paged because
the full tag list is hundreds of KB.

Every `/mcp` request is logged one JSON line per call (caller label, tool,
arguments, status, duration) — to `docker compose logs` prefixed `usage `,
and to `{{ composition_root }}/logs/usage.jsonl` (rotating).

## Key variables

| Variable | Default | Description |
|----------|---------|-------------|
| `composition_mcp_karakeep_base_url` | `https://karakeep.{{ domainname_infra }}` | Karakeep instance |
| `composition_mcp_karakeep_api_key` | 1Password `App - Karakeep` › `api token` | Reused from gateway and mcp-knowledge, not a new secret. Only this server holds it; agents never do |
| `composition_mcp_karakeep_server_auth_clients` | `opencode`, `claude`, `hermes`, `bubbles` — fields on 1Password `App - MCP Karakeep` | Labelled bearer tokens for `/mcp`; the label is the caller name in the usage log |
| `composition_mcp_karakeep_usage_log_container_path` | `/var/log/mcp-karakeep/usage.jsonl` | In-container usage-log path; bind-mounted from `{{ composition_root }}/logs` |

## Secrets

The per-caller `/mcp` tokens are generated inside 1Password by
`playbooks/utility/provision-secrets/mcp-karakeep.yaml` (`generate:
on_create`; no value ever lands in git). **That spec must have been run
before this role can deploy** — the lookups fail until the item exists.

On the client side the entry is named `karakeep`: opencode's token via
`system-opencode`, Claude Code's via the agents repo's
`mcp/mcp-karakeep-headers.py` headersHelper, Hermes' via
`composition_hermes_mcp_env` (the `hermes` label for the root profile,
`bubbles` for the secretary profile).

## Volumes

| Path | Purpose |
|------|---------|
| `{{ composition_root }}/logs` (host) → `/var/log/mcp-karakeep` | `usage.jsonl` request log, rotating |

The container runs as uid 1000 (`app` in the image's Dockerfile), matching
`ansible_user` on this host, so it can write the log directory.

## Deploy

Runs on server-64gb-storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mcp-karakeep
```

A new subdomain also needs bertha's zone re-render (`tags: [infra-named]`)
and, for its derived check, a gatus re-render (`target_composition: gatus`).

## DNS

Registers subdomain: `mcp-karakeep`
