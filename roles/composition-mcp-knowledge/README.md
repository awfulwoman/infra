# mcp-knowledge

This role deploys the [`mcp-knowledge`](https://github.com/awfulwoman/mcp-knowledge)
MCP server, built and published to `ghcr.io/awfulwoman/mcp-knowledge` — the
notes and bookmarks split out of the gateway monolith
([meta#77](https://github.com/awfulwoman/meta/issues/77)).

It serves one surface: `/mcp` (streamable HTTP, port 4202) with 20 tools:
8 for the Obsidian vault (list, read, search, create, update, append, move,
delete) and 12 for Karakeep bookmarks, tags and lists.

The Obsidian tools read and write a vault bind-mounted from the host at
`/vault`. This role does **not** sync that vault. It is a directory that
[`composition-obsidian-headless`](../composition-obsidian-headless) keeps in sync with
Obsidian Sync; point `composition_mcp_knowledge_vault_path` at its path on
this host. Writes are real: Obsidian Sync carries them to Charlie's devices.

Every `/mcp` request is logged one JSON line per call (caller label, tool,
arguments, status, duration) — to `docker compose logs` prefixed `usage `,
and to `{{ composition_root }}/logs/usage.jsonl` (rotating), the same
contract as gateway's.

## Key variables

| Variable | Default | Description |
|----------|---------|-------------|
| `composition_mcp_knowledge_vault_path` | *(none — required)* | Host path to the synced Obsidian vault, bind-mounted at `/vault` |
| `composition_mcp_knowledge_karakeep_base_url` | `https://karakeep.{{ domainname_infra }}` | Karakeep instance |
| `composition_mcp_knowledge_karakeep_api_key` | 1Password `App - Karakeep` › `api token` | Reused from gateway — not a new secret |
| `composition_mcp_knowledge_server_auth_clients` | `opencode`, `claude`, `hermes` — fields on 1Password `App - MCP Knowledge` | Labelled bearer tokens for `/mcp`; the label is the caller name in the usage log |
| `composition_mcp_knowledge_usage_log_container_path` | `/var/log/mcp-knowledge/usage.jsonl` | In-container usage-log path; bind-mounted from `{{ composition_root }}/logs` |

## Secrets

The Karakeep API key is reused. The per-caller `/mcp` tokens are generated
inside 1Password by `playbooks/utility/provision-secrets/mcp-knowledge.yaml`
(`generate: on_create`; no value ever lands in git). **That spec must have
been run before this role can deploy** — the lookups fail until the item
exists.

On the client side the entry is named `knowledge`: opencode's token via
`system-opencode`, Claude Code's via the agents repo's
`mcp/mcp-knowledge-headers.py` headersHelper, hermes-jarvis's via its
`composition_hermes_jarvis_mcp_env` on agatha.

## Volumes

| Path | Purpose |
|------|---------|
| `composition_mcp_knowledge_vault_path` (host) → `/vault` | Obsidian vault, read/write |
| `{{ composition_root }}/logs` (host) → `/var/log/mcp-knowledge` | `usage.jsonl` request log, rotating |

The container runs as uid 1000 (`app` in the image's Dockerfile), matching
`ansible_user` on this host, so it can write both the vault and the log
directory.

## Deploy

Runs on server-64gb-storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mcp-knowledge
```

A new subdomain also needs bertha's zone re-render (`tags: [infra-named]`)
and, for its derived check, a gatus re-render (`target_composition: gatus`).

## DNS

Registers subdomain: `mcp-knowledge`
