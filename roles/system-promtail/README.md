# system-promtail

Installs and configures [Grafana Promtail](https://grafana.com/docs/loki/latest/send-data/promtail/) as a systemd service that ships logs to Loki. The role downloads the correct binary for the host architecture (amd64, arm64, or arm) from GitHub releases. It configures log scraping for Docker container logs and the systemd journal, and registers a systemd service.

Only reinstalls the binary when the installed version differs from `promtail_version`.

Setting `state: absent` removes the binary, config, positions directory and service instead (`server-64gb-storage` runs it that way).

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `state` | `present` | `absent` removes Promtail entirely |
| `promtail_version` | `2.9.17` | Promtail release to download |
| `promtail_loki_url` | `https://loki.{{ domainname_infra }}/loki/api/v1/push` | Loki push endpoint |
| `promtail_journald_enabled` | `true` | Scrape the systemd journal |
| `promtail_journald_max_age` | `12h` | Oldest journal entries to ship |
| `promtail_docker_log_path` | `/var/lib/docker/containers` | Container log root for the Docker SD job |

## Decisions

- The Docker job discovers containers through the Docker socket and labels
  each stream with `host`, `container_name`, `container_id`, `composition`
  and `service`, so logs are queryable per compose project.
- The journald job only ships the most recent `promtail_journald_max_age`, so
  a fresh install does not replay the whole journal into Loki.
- The service runs as root with `SupplementaryGroups=docker` and hardened
  systemd options (`ProtectSystem=strict`, read-only access to the container
  log directory).

## Deploy

```bash
ansible-playbook playbooks/hosts/minipc-8gb-homebrain/core.yaml --tags system-promtail
```

Included by the host playbooks of the log-shipping hosts (homebrain, deedee,
backups, public01, resolute, noble).
