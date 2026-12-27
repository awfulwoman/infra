# Observability

This document describes what we monitor today, where tools overlap, what is
missing, and the plan to move to one stack. The decision is in
[ADR-0003](adr/0003-grafana-stack-with-victoriametrics.md).

The inventory below comes from the roles and inventory in this repository.
It does not prove what runs on a host right now. Check Beszel before you
act on it.

## Current state

| Layer | Tool | Where | Notes |
|-------|------|-------|-------|
| Host and container metrics | Beszel hub and agents | Hub on camina. Agents on agatha, camina, deedee, homebrain, backups, public01, storage | CPU, memory, disk, network, containers, S.M.A.R.T., ZFS, systemd, endpoint monitors, per-metric alerts |
| ZFS metrics | zfs-api and VictoriaMetrics | zfs-api on every ZFS host. VictoriaMetrics on storage | VictoriaMetrics scrapes only zfs-api and itself. Retention is one year |
| Uptime | Gatus | storage | SSH liveness per host, HTTPS per service, DNS checks, pool capacity. Alerts by email |
| S.M.A.R.T. | Scrutiny, smartd | Scrutiny on storage. smartd on storage, bertha, pikvm | smartd mails on a drive fault |
| Heartbeats | Healthchecks.io | ZFS snapshot runs, the Playrunner clock | Free plan allows 20 checks |
| Host metrics to Home Assistant | psmqtt | Every host | Separate from the stack above |
| UPS | NUT | homebrain (server). Clients are set to `absent` | |
| LAN discovery | WatchYourLAN | homebrain | |
| Logs | Logtide | Server on storage. Agents on homebrain, public01, storage. rsyslog on 7 hosts. fluent-bit on malcolm | To be removed |
| Logs, next | Loki | storage | Role exists. Deployed with `state: absent` |
| Dashboards | Grafana | No host | Role exists. It has VictoriaMetrics and Loki datasources, 6 dashboards and one alert rule |

Promtail and Peekaping are already retired. `system-promtail` remains only to
remove old installs.

## Overlaps

1. **Host and container health.** Beszel and psmqtt collect the same CPU and
   disk numbers for different consumers.
2. **S.M.A.R.T.** Beszel, Scrutiny and smartd all read it.
3. **ZFS pool health.** Beszel, the Gatus pool check, the Grafana rule
   (not deployed) and the zfs-api metrics all report it.
4. **Endpoint checks.** Gatus and the Beszel endpoint monitors.
5. **Alert channels.** Gatus, smartd, Beszel, Healthchecks.io and Grafana each
   send alerts their own way. No single place shows what is firing.
6. **Dashboards.** Beszel, Scrutiny, Gatus and Homepage each have a UI.

## Gaps

1. **No log history that works across hosts.** Loki is parked. This also
   fills the gap that Beszel has no log search or history.
2. **No shared alert rule set.** VictoriaMetrics has no rule engine. Grafana
   has one rule and is not deployed.
3. **No alert for stale backups, expiring certificates, restart loops or
   disks that will fill.**
4. **No alert on a failed Playrunner schedule.** The clock pings
   Healthchecks.io, and `/api/v1/schedules` reports outcomes. We found
   nothing that alerts on a failed outcome.
5. **Several hosts have no Beszel agent**: malcolm, norman, pikvm, bertha,
   noble, resolute and randolph. Decide which of them need one.
6. **No metrics history for hosts or containers.** VictoriaMetrics holds only
   ZFS data.
7. **Nothing outside storage watches the monitoring.** Gatus, VictoriaMetrics
   and the log store all run on storage.
8. **No router metrics from bertha.**

## Target design

One collector on each host. One store for metrics and one for logs. One UI.
One alert path. Everything is configuration in this repository.

| Concern | Tool |
|---------|------|
| Collector | Alloy, on every host |
| Metrics | VictoriaMetrics |
| Logs | Loki |
| UI | Grafana, fully provisioned |
| Alerts | Grafana alerting, to ntfy, with email as the fallback |
| ZFS data | zfs-api |
| Drive faults | smartd (kept: it works when the rest is down) |
| Black-box checks | Gatus on storage, plus a second Gatus on public01 that checks the first |
| Heartbeats | Healthchecks.io |

### Conventions

- **Labels.** Use `host`, `service` and `job` everywhere. `service` is the
  container or unit name. The existing Loki dashboards query on `job` and
  `host`. Alloy must set them.
- **No high-cardinality labels.** Do not use container IDs or request IDs.
- **Log retention.** 30 days by default.
- **Noisy sources.** Drop them at the collector. Do not ingest the logging
  stack's own output. The Logtide agent already excludes its own containers
  for this reason.
- **Dashboards and rules** live in the repository and are provisioned.
  Nobody creates them in the UI.

### First alert set

| Tier | Alerts |
|------|--------|
| Immediate | Host down. ZFS pool not ONLINE. Disk above 90%. S.M.A.R.T. failing. UPS on battery |
| Next morning | Snapshot or backup stale. Certificate expires in under 14 days. Container restart loop. Disk full within 7 days. Playrunner schedule failed |
| From logs | Burst of authentication failures. Repeated out-of-memory kills. Traefik 5xx spike |
| Meta | A host sends no data for 10 minutes. The alert pipeline misses its heartbeat |

## Migration

Each step is a separate pull request. Each step runs next to the old tool
until we check it.

1. **Loki and Grafana.** Set Loki to `present` on storage. Confirm the dataset
   `slowpool/shared/logs/loki` exists and is owned by uid 10001. Deploy
   Grafana with its Loki and VictoriaMetrics datasources.
2. **Alloy for logs.** Add an Alloy composition. Ship container logs to Loki
   with `host`, `service` and `job` labels. Add a syslog receiver, and point
   the rsyslog forwarders at it. Port the Logtide agent's exclude pattern.
   Add the macOS configuration for malcolm.
3. **Remove Logtide.** Run the roles with `state: absent` through Playrunner.
   Then delete the code, the 1Password item and `scripts/logtide.py`. See
   [the removal list](#logtide-removal-list).
4. **Query script.** Add a Loki script or `logcli` wrapper so agents can read
   logs, to replace `scripts/logtide.py`.
5. **Alloy for metrics.** Add host and container metrics to Alloy and send
   them to VictoriaMetrics. Compare with Beszel for a week.
6. **Alerts.** Provision the first alert set, an ntfy contact point and the
   Healthchecks.io heartbeat for the pipeline. Add Playrunner failure alerts.
7. **Second Gatus.** Run one on public01 that watches the one on storage.
8. **Remove duplicates.** After a stable week, decide on Scrutiny, the Beszel
   agents and the psmqtt metrics.

### Logtide removal list

| Item | Action |
|------|--------|
| `composition-logtide` on storage | Add an `absent` branch. Set `state: absent` |
| `composition-logtide-agent` on homebrain, public01, storage | Set `state: absent` |
| `system-logtide-syslog` on 7 hosts | Add an `absent` branch. Remove `/etc/rsyslog.d/90-logtide.conf`. Restart rsyslog |
| `system-logtide-fluent-bit-macos` on malcolm | Add an `absent` branch. Unload and remove the launchd job |
| Data on storage | The `logtide` dataset stays until the owner destroys it |
| Leftovers | `logtide` and `logtide-agent` ZFS policy entries, the 1Password item "App - Logtide", `scripts/logtide.py`, the test fixture in `tests/test_zfs_datasets.py`, the `composition-loki` README note, a comment in `composition-mail-archive-server` defaults, and mentions in `docs/research` and `docs/superpowers` |

## Open decisions

1. Alloy or Fluent Bit as the collector. This document assumes Alloy. Fluent
   Bit is a smaller change for logs only, because it has a Loki output.
2. Which of the duplicated tools to retire, and when.
3. Where alerts go. This document assumes ntfy with email as the fallback.
4. Whether to destroy the Logtide dataset, and when.
5. Whether VictoriaLogs replaces Loki later.
6. Which hosts need a collector. Some hosts have none today.
