# Vikunja

[Vikunja](https://vikunja.io/) is a self-hosted task management and to-do app. It supports projects, teams, labels, due dates, and a Kanban board view.

## Ports

| Port | Service |
|------|---------|
| `3456` (internal only) | Vikunja web UI + API |

## Volumes

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/files` | Task attachments and project backgrounds |
| `{{ composition_config }}/postgres` | PostgreSQL database data |

## Secrets

| Vault variable | Purpose |
|---|---|
| 1Password `App - Vikunja` › `db password` | PostgreSQL password (shared by app and db) |
| 1Password `App - Vikunja` › `secret key` | Session signing secret |

## Integrations

- **Traefik**: Exposed at `vikunja.{{ domainname_infra }}` via Traefik, with the host's default certificate (internal wildcard).
- **PostgreSQL**: Runs as a sidecar (`vikunja_db`) on the same Docker network.

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=vikunja
```
