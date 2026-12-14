# Loki

> Decommissioned (commit 58dd9cdf): no host deploys this role today. Storage,
> its only host, runs it with `state: absent`, which stops the compose project
> and removes the config directory. The role stays in the repository for
> redeployment; log aggregation today runs through `composition-logtide`.

[Grafana Loki](https://grafana.com/oss/loki/) is a log aggregation store. The role runs a single `grafana/loki` container with a templated config: filesystem storage, compactor-driven retention (30 days by default) and tunable ingestion limits. Traefik fronts it at `loki.{{ domainname_infra }}`.

Storage lives outside the composition dataset at `{{ composition_loki_storage_path }}` (default `/slowpool/shared/logs/loki`) and must be provisioned by hand; the role sets its ownership to Loki's uid/gid `10001`.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `composition_loki_storage_path` | `/slowpool/shared/logs/loki` | Loki's filesystem store, mounted at `/loki` |
| `composition_loki_retention_period` | `720h` (30 days) | How long chunks are kept |
| `composition_loki_ingestion_rate_mb` | `64` | Per-user ingestion rate limit |
| `composition_loki_ingestion_burst_mb` | `128` | Per-user ingestion burst size |
| `composition_loki_chunk_idle_period` | `1h` | Idle chunk flush period |
| `composition_loki_max_chunk_age` | `2h` | Maximum chunk age |
| `composition_loki_traefik_enabled` | `true` | Toggle the Traefik router |

`composition_loki_port`, `composition_loki_enabled` and `composition_loki_base_path` exist in defaults but are unused: the config and the Traefik label hardcode port 3100.

## Deploy

Add `loki` to a host's `compositions:` list (or `composition: loki` with
`state: absent` to remove it).

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=loki
```

## DNS

Registers subdomain: `loki`
