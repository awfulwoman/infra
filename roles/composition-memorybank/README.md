# Memorybank

Memorybank is a self-hosted expense-splitting application (Django backend, Vue 3 frontend). The role deploys it from images built and published by GitHub Actions to `ghcr.io/awfulwoman/memorybank-*`; nothing is checked out or built on the host.

The backend stores its SQLite database in `{{ composition_config }}/db` and media uploads in `{{ composition_config }}/media`. The frontend is the only publicly routed service, exposed via Traefik at `memorybank.{{ domainname_infra }}`.

## Variables

| Variable | Default | Description |
|----------|---------|-------------|
| 1Password `App - Memorybank` › `django secret key` | *(1Password)* | Django `SECRET_KEY` for the backend |

`memorybank_repo_url` and `memorybank_repo_version` exist in defaults but are currently unused: the local build and clone tasks are commented out in favour of the published images.

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/db` | SQLite database files |
| `{{ composition_config }}/media` | Uploaded media |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=memorybank
```

## DNS

Registers subdomain: `memorybank`
