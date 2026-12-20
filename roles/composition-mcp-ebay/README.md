# mcp-ebay

This role deploys the [`mcp-ebay`](https://github.com/awfulwoman/mcp-ebay) MCP
server, built and published to `ghcr.io/awfulwoman/mcp-ebay` — read-only eBay listings and search (Browse API, application token, no user login),
split out of the gateway monolith ([meta#78](https://github.com/awfulwoman/meta/issues/78)).

It serves one surface: `/mcp` (streamable HTTP, port 4206) with 2 tools: get a listing, search.

Every `/mcp` request is logged one JSON line per call, to `docker compose logs`
prefixed `usage ` and to `{{ composition_root }}/logs/usage.jsonl` (rotating).

## Key variables

| Variable | Default | Description |
|----------|---------|-------------|
| `composition_mcp_ebay_client_id/client_secret/marketplace` | 1Password `External - eBay` + `EBAY_DE` | eBay Browse API keyset |
| `composition_mcp_ebay_server_auth_clients` | `opencode`, `claude`, `hermes` — fields on 1Password `App - MCP Ebay` | Labelled bearer tokens for `/mcp` |
| `composition_mcp_ebay_usage_log_container_path` | `/var/log/mcp-ebay/usage.jsonl` | In-container usage-log path |

## Secrets

Backend secrets are reused from gateway. The per-caller `/mcp` tokens are
generated in 1Password by `playbooks/utility/provision-secrets/mcp-phase5.yaml`.
**That spec must have run before this role can deploy.** Client entry name is
`ebay`: opencode via `system-opencode`, Claude Code via the agents repo's
`mcp/mcp-ebay-headers.py`, hermes-jarvis via `composition_hermes_jarvis_mcp_env`.

## Deploy

Runs on server-64gb-storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mcp-ebay
```

A new subdomain also needs bertha's zone re-render (`tags: [infra-named]`) and a
gatus re-render (`target_composition: gatus`).

## DNS

Registers subdomain: `mcp-ebay`
