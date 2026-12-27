---
status: proposed
---

# Standardise on the Grafana stack, and keep VictoriaMetrics for metrics

Observability today is a set of separate tools with separate agents:
Beszel, Gatus, Scrutiny, smartd, psmqtt, zfs-api with VictoriaMetrics, and
Logtide for logs. They overlap on host health and S.M.A.R.T. data. They
share no labels, no alert path and no UI. See
[the observability design](../observability.md) for the full inventory.

We replace Logtide with Loki, and we use Grafana's collector, UI and
alerting around it.

## Decision

- **Alloy** is the one collector on each host. It gathers host and container
  metrics, container and journal logs, and receives syslog.
- **Loki** stores logs.
- **VictoriaMetrics** stores metrics. We keep it. Mimir is built for large
  clusters and gives a home lab nothing in return.
- **Grafana** is the UI. Grafana alerting is the one alert path, for metrics
  and for Loki.
- **Gatus, zfs-api and smartd** stay. Grafana has no equivalent of the first
  two, and smartd must work when everything else is down.

## Why

- Promtail and Grafana Agent are end of life. Alloy replaces both.
- One label scheme (`host`, `service`, `job`) lets us go from a metric to its
  logs without translation.
- Removing `vmalert` and Alertmanager from the plan removes two components.

## Consequences

- Grafana Labs retires components on a schedule. We expect to move to the
  next replacement every few years.
- Grafana alert rules in provisioning YAML are longer than Prometheus rule
  files. We accept that for a small rule set.
- VictoriaLogs is a lighter alternative to Loki. We do not pick it now
  because Grafana's tooling and the existing dashboards target Loki. We can
  revisit this if Loki costs too much to run.
