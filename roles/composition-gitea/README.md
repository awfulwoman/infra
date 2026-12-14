# Gitea

[Gitea](https://gitea.io/) is a self-hosted Git service. This deployment runs Gitea with Actions (CI/CD) and repository indexing enabled. Actions jobs are executed by runners deployed separately through `composition-gitea-runners`.

## Ports

| Port | Service |
|------|---------|
| `3000` (localhost only) | Gitea web UI / API |
| `222` | Git over SSH |

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/gitea` | All Gitea data (repos, config, DB) |

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `gitea_runner_registration` | 1Password `App - Gitea` › `runner registration token` | Not used by this role's templates; declared here and consumed by `composition-gitea-runners`, which declares it too |

## Integrations

- **Traefik**: exposed at `https://gitea.{{ domainname_infra }}` with TLS (wildcard certificate on today's hosts).
- **composition-gitea-runners**: Act runners register against this instance using the shared 1Password token. Runners deploy separately and can run on different hosts.

## Notes

- `GITEA__actions__ENABLED=true` activates Gitea Actions.
- `GITEA__indexer__REPO_INDEXER_ENABLED=true` enables full-text code search.
- Pinned to `gitea/gitea:28.4`.

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=gitea
```

## DNS

Registers subdomain: `gitea`
