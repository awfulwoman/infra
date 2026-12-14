# SearXNG

[SearXNG](https://docs.searxng.org/) is a self-hosted metasearch engine: it aggregates results from other search engines without tracking its users. The role deploys the pinned upstream image together with a Redis container (SearXNG's `valkey` store), exposed via Traefik at `searxng.{{ domainname_infra }}` and `search.{{ domainname_infra }}`.

`settings.yml` enables the JSON output format in addition to HTML, so API consumers (such as `composition-mcp-searxng`) get structured results. The bot-detection `link_token` challenge is disabled — this is a private instance, so no JS-gated access is needed. The whole stack carries `com.centurylinklabs.watchtower.enable=false`: images are pinned and updated by Renovate, and Watchtower recreating the redis container would stop the searxng container waiting on it (see `composition-paperless-ngx`).

## Variables

| Variable | Default | Purpose |
|---|---|---|
| 1Password `App - SearXNG` › `secret key` | *(1Password)* | SearXNG server `secret_key` |

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/searxng` | `settings.yml` and `limiter.toml`, mounted at `/etc/searxng` |
| `{{ composition_config }}/redis` | Redis data (`--save 30 1`) |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=searxng
```

## DNS

Registers subdomains: `searxng`, `search`
