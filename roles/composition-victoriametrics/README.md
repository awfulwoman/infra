# VictoriaMetrics

Single-node [VictoriaMetrics](https://victoriametrics.com/) — a Prometheus-compatible time-series database — providing long-term storage and querying of ZFS metrics for the whole infrastructure. It scrapes every `zfs-api` instance over HTTPS every 60 seconds and serves the built-in web UI (vmui) and a PromQL API at `zfs-metrics.{{ domainname_infra }}`. It also scrapes itself for self-monitoring metrics.

## Scrape configuration

`templates/prometheus.yaml.j2` renders one target per host in `composition_victoriametrics_scrape_targets` (default: `groups['zfs']`), as `zfs-api-{host}.{{ domainname_infra }}:443` over HTTPS, with certificate verification skipped (internal certificates). Retention defaults to one year.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `composition_victoriametrics_retention` | `1y` | `--retentionPeriod` |
| `composition_victoriametrics_scrape_interval` | `60s` | Global scrape interval |
| `composition_victoriametrics_scrape_timeout` | `30s` | Global scrape timeout |
| `composition_victoriametrics_scrape_targets` | `groups['zfs']` | Hosts whose `zfs-api` endpoints are scraped |

## Data

The database lives at `/slowpool/shared/metrics/zfs` on the host (mounted at `/victoriametrics-data`) — not under `{{ composition_config }}`, which holds only the rendered `config/prometheus.yaml`.

## Ports

| Port | Protocol | Purpose |
|---|---|---|
| 8428 | TCP | HTTP API and vmui (published; also routed via Traefik) |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=victoriametrics
```

## DNS

Registers subdomain: `zfs-metrics`
