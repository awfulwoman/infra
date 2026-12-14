# Logtide

[Logtide](https://logtide.dev) is a self-hosted log management application: a web UI for searching and filtering ingested logs, with an ingest API. This role deploys the whole server stack — the backend API and a background worker (`logtide/backend`), the web frontend (`logtide/frontend`), TimescaleDB for storage, Redis for queues, and a Fluent Bit syslog collector.

This composition is the syslog ingress for the fleet. Fluent Bit listens on host port 514 (UDP and TCP), parses RFC 3164 messages, maps syslog severities to log levels and POSTs them to the ingest API. System logs arrive from `system-logtide-syslog` on each Linux host. Container logs are deliberately not collected here — every Docker host, storage included, ships its own via `composition-logtide-agent`.

UI and API are exposed via Traefik at `logtide.{{ domainname_infra }}` (UI at `/`, API under `/api`). Every image is pinned and updated by Renovate, and the stack is skipped by Watchtower (`com.centurylinklabs.watchtower.enable=false`): watchtower restarting a `depends_on` target stops the containers waiting on it and cannot always recreate them.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `composition_logtide_syslog_port` | `514` | Host port (UDP + TCP) the syslog listener binds |
| `composition_logtide_syslog_tz_offset` | `2` | Hours from UTC applied to RFC 3164 timestamps, which carry no timezone of their own |
| `composition_logtide_backend_port` | `8080` | Backend API port (internal; Traefik fronts it) |
| `composition_logtide_frontend_port` | `8080` | Frontend port (internal) |
| `composition_logtide_traefik_enabled` | `true` | Toggle the Traefik routers |
| 1Password `App - Logtide` › `db password` | *(1Password)* | PostgreSQL password |
| 1Password `App - Logtide` › `redis password` | *(1Password)* | Redis password |
| 1Password `App - Logtide` › `api key secret` | *(1Password)* | Backend API key secret |
| 1Password `App - Logtide` › `fluent bit api key` | *(1Password)* | Ingest API key — used by the syslog Fluent Bit here and by `composition-logtide-agent` on every host |

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/postgres` | TimescaleDB data |
| `{{ composition_config }}/redis` | Redis data |
| `{{ composition_config }}/fluent-bit` | Fluent Bit config, parsers and Lua scripts |

On storage the dataset uses `policy: low` — small live data, rewritten constantly, like the other monitoring history stores.

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=logtide
```

## DNS

Registers subdomain: `logtide`
