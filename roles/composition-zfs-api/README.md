# ZFS API

Deploys [zfs-api](https://github.com/awfulwoman/zfs-api): our FastAPI-based, read-only REST API for monitoring ZFS pools, datasets, snapshots and backups. It runs on every ZFS host, exposed via Traefik at `zfs-api-{host}.{{ domainname_infra }}`, and `composition-victoriametrics` scrapes each instance's `/metrics` endpoint for long-term ZFS metrics.

The container is privileged, with `/dev/zfs` mounted read-only: the API runs ZFS commands but can modify nothing. It also mounts the host's `zfs-policy` tooling read-only (`/opt/zfs-policy`, `/var/log/zfs-policy` and the policy cache directory, which the snapshot report reads). The image tracks `ghcr.io/awfulwoman/zfs-api:latest` and is pulled on every deploy.

## Endpoints

- `GET /api/v1/pools` — pools with health and capacity metrics (`/{pool}`, `/{pool}/status`, `/{pool}/iostat`, `/_version`)
- `GET /api/v1/datasets` — datasets and properties (`/{dataset}`, `/{dataset}/snapshots`)
- `GET /api/v1/snapshots` — policy-aware snapshot compliance report, built on `zfs-snapshot-report` (`/{dataset}`, `/_all`)
- `GET /api/v1/backups` — backup status overview (`/logs`, `/logs/{filename}`)
- `GET /metrics` — Prometheus metrics (scraped by VictoriaMetrics)
- `GET /api/docs`, `GET /api/redoc` — interactive API documentation

## Requirements

- the `zfs` variable defined in host_vars (the role asserts this);
- `system-zfs-policy` deployed, for the snapshot report.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `composition_zfs_api_enabled` | `true` | Assert guard; set `false` to skip the role |
| `composition_zfs_api_port` | `8000` | Container port Traefik routes to |
| `composition_zfs_api_log_level` | `info` | App log level |
| `composition_zfs_api_command_timeout` | `30` | ZFS command timeout (seconds) |
| `composition_zfs_api_cors_origins` | `*` | CORS origins |

## Deploy

Runs on backups, camina, deedee, homebrain, noble, public01, randolph, resolute and storage.

```bash
ansible-playbook playbooks/hosts/<host>/core.yaml --tags composition -e target_composition=zfs-api
```

## DNS

Registers label `zfs-api-{host}` — a single hyphenated label, because a `*.{{ domainname_infra }}` wildcard cannot cover a multi-level name (see #271).
