# mcp-devops

This role deploys the [`mcp-devops`](https://github.com/awfulwoman/mcp-devops)
MCP server, built and published to `ghcr.io/awfulwoman/mcp-devops` — the first
split-out MCP from the gateway monolith ([meta#72](https://github.com/awfulwoman/meta/issues/72),
[meta#74](https://github.com/awfulwoman/meta/issues/74)).

It serves one surface: `/mcp` (streamable HTTP, port 4200) with the read-only
dev-ops trio — Semaphore inspection (7 tools), GitHub repos overview (2) and
issues in `awfulwoman/meta` (8), 17 tools total. Read-only on purpose:
starting a privileged Ansible run is playrunner's job, so the tools keep no
such capability; `redact.py` inside the server masks Ansible-vault ciphertext
and PEM keys in Semaphore output as a last resort (the control is `no_log` in
this repo).

Every `/mcp` request is logged one JSON line per call (caller label, tool,
arguments, status, duration) — to `docker compose logs` prefixed `usage `, and
to `{{ composition_root }}/logs/usage.jsonl` (rotating), the same contract as
gateway's.

## Key variables

| Variable | Default | Description |
|----------|---------|-------------|
| `composition_mcp_devops_semaphore_base_url` | `https://semaphore.{{ domainname_infra }}` | Ansible Semaphore UI (see `composition-semaphore`) |
| `composition_mcp_devops_semaphore_token` | 1Password `App - Semaphore` › `gateway api token` | Same field gateway used — inherited consumer, not a new secret |
| `composition_mcp_devops_github_repo` | `awfulwoman/meta` | Repo the issues/repos tools target (`MCP_DEVOPS_GITHUB__REPO`) |
| `composition_mcp_devops_github_item` / `..._token_field` | `External - GitHub` / `gateway issues token` | 1Password item and field read into `MCP_DEVOPS_GITHUB__TOKEN` |
| `composition_mcp_devops_server_auth_clients` | `opencode`, `claude`, `hermes` — fields on 1Password `App - MCP Devops` | Labelled bearer tokens for `/mcp`; the label is the caller name in the usage log |
| `composition_mcp_devops_usage_log_container_path` | `/var/log/mcp-devops/usage.jsonl` | In-container usage-log path; bind-mounted from `{{ composition_root }}/logs` |

## Secrets

Backend secrets are reused from gateway's era, not re-minted: the Semaphore API
token and the GitHub PAT keep their 1Password items and fields. Only the
per-caller `/mcp` tokens are new — one item, `App - MCP Devops`, with fields
`mcp token opencode` / `mcp token claude` / `mcp token hermes`, generated
inside 1Password by the provision-secrets spec in
`playbooks/utility/provision-secrets/apps.yaml` (`generate: on_create`; no
value ever lands in git). **That spec must have been run before this role can
deploy** — the lookups fail until the item exists.

On the client side each token is set where the client reads it: opencode's via
`system-opencode` (its own env file), Claude Code's via the agents repo's
`mcp/mcp-devops-headers.py` headersHelper, and hermes-jarvis's via its
`composition_hermes_jarvis_mcp_env` on agatha.

## Volumes

| Path | Purpose |
|------|---------|
| `{{ composition_root }}/logs` (host) → `/var/log/mcp-devops` | `usage.jsonl` request log, rotating |

The container runs as uid 1000 (`app` in the image's Dockerfile), matching
`ansible_user` on this host, so it writes the log directory directly.

## Deploy

Runs on server-64gb-storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mcp-devops
```

(or via playrunner: `hosts/server-64gb-storage/core` with `tags=["composition"]`,
`extra_vars={"target_composition":"mcp-devops"}`)

## DNS

Registers subdomain: `mcp-devops`
