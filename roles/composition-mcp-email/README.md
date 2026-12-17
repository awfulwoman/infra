# mcp-email

This role deploys the [`mcp-email`](https://github.com/awfulwoman/mcp-email)
MCP server, built and published to `ghcr.io/awfulwoman/mcp-email` — the email
split out of the gateway monolith ([meta#75](https://github.com/awfulwoman/meta/issues/75)).

It serves one surface: `/mcp` (streamable HTTP, port 4201) with the six email
tools (`search_emails`, `list_emails`, `fetch_email_body`, `mark_email_read`,
`fetch_unread_emails`, `list_email_accounts`). A thin proxy by design:
mail-archive-server stays the sole holder of mail credentials (handoff spec
§0) — this server holds none. Both compositions run on server-64gb-storage
sharing the default Docker network, so the archive is reached by container
name, exactly like gateway's own mail path was.

This is the most sensitive personal-data surface in the split. Every caller
has its own bearer token, and a caller's token is its off-switch: all three
(opencode, claude, hermes) keep the capability they had through gateway —
Charlie's call, split spec §6.3 — but revoking one is a one-line change here.

Every `/mcp` request is logged one JSON line per call (caller label, tool,
arguments, status, duration) — to `docker compose logs` prefixed `usage `,
and to `{{ composition_root }}/logs/usage.jsonl` (rotating), the same
contract as gateway's and mcp-devops's.

## Key variables

| Variable | Default | Description |
|----------|---------|-------------|
| `composition_mcp_email_mail_archive_server_base_url` | `http://mail-archive-server:4103` | Backend, by container name on the shared Docker network (see `composition-mail-archive-server`) |
| `composition_mcp_email_mail_archive_server_bearer_token` | 1Password `App - Mail Archive Server` › `gateway token` | The archive's own token, inherited from gateway's mail path — not a new secret |
| `composition_mcp_email_server_auth_clients` | `opencode`, `claude`, `hermes` — fields on 1Password `App - MCP Email` | Labelled bearer tokens for `/mcp`; the label is the caller name in the usage log |
| `composition_mcp_email_usage_log_container_path` | `/var/log/mcp-email/usage.jsonl` | In-container usage-log path; bind-mounted from `{{ composition_root }}/logs` |

## Secrets

Two items, no new secrets minted for backends: the archive token is reused
(`App - Mail Archive Server` › `gateway token`), and the per-caller `/mcp`
tokens are generated inside 1Password by
`playbooks/utility/provision-secrets/mcp-email.yaml` (`generate: on_create`;
no value ever lands in git). **That spec must have been run before this role
can deploy** — the lookups fail until the item exists.

On the client side: opencode's token via `system-opencode` (its own env
file), Claude Code's via the agents repo's `mcp/mcp-email-headers.py`
headersHelper, hermes-jarvis's via its `composition_hermes_jarvis_mcp_env`
on agatha.

## Volumes

| Path | Purpose |
|------|---------|
| `{{ composition_root }}/logs` (host) → `/var/log/mcp-email` | `usage.jsonl` request log, rotating |

The container runs as uid 1000 (`app` in the image's Dockerfile), matching
`ansible_user` on this host, so it writes the log directory directly.

## Deploy

Runs on server-64gb-storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mcp-email
```

A new subdomain also needs bertha's zone re-render (`tags: [infra-named]`)
and, for its derived check, a gatus re-render (`target_composition: gatus`).

## DNS

Registers subdomain: `mcp-email`
