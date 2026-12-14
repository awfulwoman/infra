# composition-n8n

Deploys [n8n](https://github.com/n8n-io/n8n) — a workflow automation tool — behind Traefik at `n8n.{{ domainname_infra }}`. Runs on storage.

The stack is two containers: n8n itself, and a Postgres 16 sidecar (`n8n-db`) it depends on. n8n data lives in `{{ composition_config }}/n8n-data`, the database in `{{ composition_config }}/n8n-db`.

Every image is pinned and updated by Renovate; the stack carries `com.centurylinklabs.watchtower.enable=false` so Watchtower never stops a `depends_on` chain it cannot recreate.

## Variables

| Variable | Default | Description |
|---|---|---|
| 1Password `App - n8n` › `db password` | *(1Password)* | PostgreSQL password for the n8n user |
| 1Password `App - n8n` › `encryption key` | *(1Password)* | n8n encryption key for credentials at rest |
| `n8n_mcp_auto_expose_new_workflows` | `true` | Expose newly created workflows to the instance-level MCP server |

## MCP server

n8n's instance-level MCP server (`/mcp-server/http`) is enabled through env vars (`N8N_MCP_MANAGED_BY_ENV=true`, `N8N_MCP_ACCESS_ENABLED=true`), which locks the UI/API toggle. New workflows are auto-exposed through the setting above; no env var exists for it and the UI toggle is locked, so `tasks/main.yaml` writes the `mcp.autoExposeNewWorkflows` settings row into the Postgres database directly, then restarts n8n (it caches the value).

## DNS

Registers subdomain: `n8n`
