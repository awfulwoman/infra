# Paperless-ngx

Document management with full-text search, OCR, and (optionally) automatic
translation of non-English documents into English on ingest.

## Services

| Service | Purpose |
|---------|---------|
| `webserver` | Paperless-ngx (UI + consumer worker) |
| `db` | Postgres 16 |
| `broker` | Redis 8 (paperless celery) |
| `gotenberg` | Office/PDF conversion |
| `tika` | Text extraction |

Every image is pinned and updated by Renovate, and the whole stack carries
`com.centurylinklabs.watchtower.enable=false`: Watchtower updating a
`depends_on` target stops the containers that wait for it, which is exactly
how the stack once lost its webserver. Tika is pinned to 3.x deliberately —
Tika 4 returns 406 for the JSON Accept header paperless's client sends.

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/data` | Paperless data directory |
| `{{ paperless_ngx_translate_media_path }}` | Consumed and stored documents |
| `{{ composition_config }}/export` | Paperless exports |
| `{{ composition_config }}/consume` | Consume directory for new documents |
| `{{ composition_config }}/postgres` | Database files |
| `{{ composition_config }}/redis` | Broker data |

## Auto-translation

[`composition-translation-server`](../composition-translation-server/README.md)
translates new German documents into linked English companions. Paperless
calls its connector through the **Translate to English** workflow (webhook
action), which that role creates through the API. Nothing in this role
takes part.

## DNS

Registers subdomain: `paperless`

## Secrets

| Variable | Purpose |
|----------|---------|
| 1Password `App - Paperless-ngx` › `db password` | Postgres password |
| 1Password `App - Paperless-ngx` › `secret key` | Django secret key |
| 1Password `Infra - Paperless-ngx` › `password` | Initial admin password |
| `vault_paperless_ngx_admin_mail` | Initial admin email (still vault-encrypted) |
| 1Password `App - Paperless-ngx` › `api token` | Paperless REST API token (admin); also used by composition-translation-server |
