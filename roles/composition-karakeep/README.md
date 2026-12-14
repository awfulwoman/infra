# Karakeep

[Karakeep](https://karakeep.app) (formerly Hoarder) is a self-hosted bookmarking and read-it-later app with AI-assisted tagging. The composition runs three services: the Karakeep app (`ghcr.io/karakeep-app/karakeep`), a headless Chromium (`karakeep-chrome`) for full-page snapshots, and Meilisearch for full-text search.

AI tagging is enabled, pointed at the local Ollama instance: `OPENAI_BASE_URL` is set to `{{ llm_default_openai_uri }}` and both text and image inference use `{{ llm_default_model }}`. The app binds `127.0.0.1:8714` (container port 3000) and is exposed via Traefik at `karakeep.{{ domainname_infra }}`.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `composition_karakeep_search_job_timeout_sec` | `90` | Per-bookmark indexing timeout; raised from upstream's 30 s because some bookmarks time out indexing into Meilisearch |
| 1Password `App - Karakeep` › `nextauth secret` | *(1Password)* | NextAuth session secret |
| 1Password `App - Karakeep` › `meili master key` | *(1Password)* | Meilisearch master key |

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/karakeep` | Application data |
| `{{ composition_config }}/meilisearch` | Meilisearch index |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=karakeep
```

## DNS

Registers subdomain: `karakeep`
