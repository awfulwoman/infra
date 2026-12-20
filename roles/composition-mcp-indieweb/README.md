# mcp-indieweb

This role deploys the [`mcp-indieweb`](https://github.com/awfulwoman/mcp-indieweb) MCP
server, built and published to `ghcr.io/awfulwoman/mcp-indieweb` — Micropub drafts and Webmentions for awfulwoman.com,
split out of the gateway monolith ([meta#78](https://github.com/awfulwoman/meta/issues/78)).

It serves one surface: `/mcp` (streamable HTTP, port 4204) with 8 tools: 5 Micropub (draft posts and media) and 3 Webmentions (list, reject, send).

Every `/mcp` request is logged one JSON line per call, to `docker compose logs`
prefixed `usage ` and to `{{ composition_root }}/logs/usage.jsonl` (rotating).

## Key variables

| Variable | Default | Description |
|----------|---------|-------------|
| `composition_mcp_indieweb_micropub_base_url/token` | `indie.{{ domainname_personal }}` + 1Password `App - Micropub Server` › `gateway token` | Draft-post tools; token has `draft update media`, not `delete` |
| `composition_mcp_indieweb_webmentions_base_url/token` | `webmention.{{ domainname_personal }}` + 1Password `App - Webmention Server` › `admin api token` | List, reject, send |
| `composition_mcp_indieweb_server_auth_clients` | `opencode`, `claude`, `hermes` — fields on 1Password `App - MCP Indieweb` | Labelled bearer tokens for `/mcp` |
| `composition_mcp_indieweb_usage_log_container_path` | `/var/log/mcp-indieweb/usage.jsonl` | In-container usage-log path |

## Secrets

Backend secrets are reused from gateway. The per-caller `/mcp` tokens are
generated in 1Password by `playbooks/utility/provision-secrets/mcp-phase5.yaml`.
**That spec must have run before this role can deploy.** Client entry name is
`indieweb`: opencode via `system-opencode`, Claude Code via the agents repo's
`mcp/mcp-indieweb-headers.py`, hermes-jarvis via `composition_hermes_jarvis_mcp_env`.

## Deploy

Runs on server-64gb-storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mcp-indieweb
```

A new subdomain also needs bertha's zone re-render (`tags: [infra-named]`) and a
gatus re-render (`target_composition: gatus`).

## DNS

Registers subdomain: `mcp-indieweb`
