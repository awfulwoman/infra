# mcp-obsidian

This role deploys the [`mcp-obsidian`](https://github.com/awfulwoman/mcp-obsidian)
MCP server, built and published to `ghcr.io/awfulwoman/mcp-obsidian`. It is
the Obsidian half of `mcp-knowledge` (awfulwoman/meta#77), split out so the
vault tools and the Karakeep bookmark tools have separate tokens, separate
usage logs and separate failure domains. The bookmark half is
[`composition-mcp-karakeep`](../composition-mcp-karakeep).

It serves one surface: `/mcp` (streamable HTTP, port 4208) with 8 tools
(list, read, search, create, update, append, move, delete).

The tools read and write a vault bind-mounted from the host at `/vault`. This
role does **not** sync that vault. It is a directory that
[`composition-obsidian-headless`](../composition-obsidian-headless) keeps in sync with
Obsidian Sync; point `composition_mcp_obsidian_vault_path` at its path on this
host. Writes are real: Obsidian Sync carries them to Charlie's devices.

Every `/mcp` request is logged one JSON line per call (caller label, tool,
arguments, status, duration) — to `docker compose logs` prefixed `usage `,
and to `{{ composition_root }}/logs/usage.jsonl` (rotating).

## Key variables

| Variable | Default | Description |
|----------|---------|-------------|
| `composition_mcp_obsidian_vault_path` | *(none — required)* | Host path to the synced Obsidian vault, bind-mounted at `/vault` |
| `composition_mcp_obsidian_server_auth_clients` | `opencode`, `claude`, `hermes`, `bubbles` — fields on 1Password `App - MCP Obsidian` | Labelled bearer tokens for `/mcp`; the label is the caller name in the usage log |
| `composition_mcp_obsidian_usage_log_container_path` | `/var/log/mcp-obsidian/usage.jsonl` | In-container usage-log path; bind-mounted from `{{ composition_root }}/logs` |

## Secrets

The per-caller `/mcp` tokens are generated inside 1Password by
`playbooks/utility/provision-secrets/mcp-obsidian.yaml` (`generate:
on_create`; no value ever lands in git). **That spec must have been run
before this role can deploy** — the lookups fail until the item exists. The
server holds no other credential.

On the client side the entry is named `obsidian`: opencode's token via
`system-opencode`, Claude Code's via the agents repo's
`mcp/mcp-obsidian-headers.py` headersHelper, Hermes' via
`composition_hermes_mcp_env` (the `hermes` label for the root profile,
`bubbles` for the secretary profile).

## Volumes

| Path | Purpose |
|------|---------|
| `composition_mcp_obsidian_vault_path` (host) → `/vault` | Obsidian vault, read/write |
| `{{ composition_root }}/logs` (host) → `/var/log/mcp-obsidian` | `usage.jsonl` request log, rotating |

The container runs as uid 1000 (`app` in the image's Dockerfile), matching
`ansible_user` on this host, so it can write both the vault and the log
directory.

## Deploy

Runs on server-64gb-storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mcp-obsidian
```

A new subdomain also needs bertha's zone re-render (`tags: [infra-named]`)
and, for its derived check, a gatus re-render (`target_composition: gatus`).

## DNS

Registers subdomain: `mcp-obsidian`
