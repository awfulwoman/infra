# Grafana

[Grafana OSS](https://grafana.com/oss/grafana/) is a visualization platform. This role deploys it with VictoriaMetrics (Prometheus-compatible) and Loki datasources, pre-built dashboards for ZFS and infrastructure monitoring, and email alerting.

Not currently in any host's composition list — the role is ready to deploy but nothing runs it today.

## Ports

| Port | Service |
|------|---------|
| `3100` (`composition_grafana_port`) → `3000` | Grafana web UI |

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/data` | Grafana database and persistent state |
| `{{ composition_config }}/provisioning` | Datasources, dashboards, and alerting config |

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `composition_grafana_port` | `3100` | Host port for the web UI |
| `composition_grafana_admin_user` | `admin` | Admin username |
| `composition_grafana_admin_password` | 1Password `Infra - Grafana` › `password` | Admin password |
| `composition_grafana_victoriametrics_url` | `https://zfs-metrics.{{ domainname_infra }}` | VictoriaMetrics datasource URL |
| `composition_grafana_loki_url` | `https://loki.{{ domainname_infra }}` | Loki datasource URL |
| `composition_grafana_traefik_enabled` | `true` | Toggle Traefik labels |
| `composition_grafana_default_theme` | `dark` | UI theme |

## Provisioned Datasources

- **VictoriaMetrics** — default Prometheus-compatible datasource, 60s interval.
- **Loki** — log aggregation datasource, max 1000 lines.

## Provisioned Dashboards

Static dashboards in `files/dashboards/`:

- `zfs-overview.json` — cluster-wide ZFS pool health, capacity, dataset usage, and snapshot compliance.
- `loki-docker-health.json` — Docker container health from Loki logs.
- `loki-infrastructure-overview.json` — infrastructure-wide log overview.
- `loki-security-audit.json` — security-relevant log events.
- `nginx-web-traffic.json` — nginx access log metrics.

`templates/generate_host_dashboards.py.j2` runs at deploy time and generates a per-host ZFS dashboard for every host in the Ansible `zfs` inventory group, then deletes itself.

## Alerting

- Contact point: email to `alert@{{ domainname_personal }}` via SMTP (`mail_account_personal`).
- Alert rule: **ZFS Pool Not ONLINE** — fires when `zfs_pool_health < 1` for 2+ minutes.
- Notification policy: group by folder + alertname, repeat every 4h.

## Integrations

- **Traefik**: exposed at `https://grafana.{{ domainname_infra }}` with TLS (wildcard certificate on today's hosts).
- **composition-victoriametrics**: primary metrics datasource.
- **Loki** (`composition-loki`): log datasource.
- **network-register-subdomain**: registers the `grafana` subdomain.

## Deploy

No host runs this composition today. To deploy it, add `grafana` to a host's `compositions` list and run:

```bash
ansible-playbook playbooks/hosts/<host>/core.yaml --tags composition -e target_composition=grafana
```
