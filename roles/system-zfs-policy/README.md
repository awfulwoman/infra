# system-zfs-policy

Policy-driven ZFS snapshot management using systemd timers.

## Overview

This role configures automated ZFS snapshots, based on dataset policy levels. It integrates with the existing `zfs` host variable structure.

## Requirements

- You must define the `zfs` variable in host_vars
- Apply the `system-zfs` role first, to create pools and datasets

## How It Works

### Policy System

Each dataset gets a `policy` level, which determines its snapshot schedule:

| Policy     | Hourly | Daily | Monthly | Yearly | Description            |
| ---------- | ------ | ----- | ------- | ------ | ---------------------- |
| `none`     | 0      | 0     | 0       | 0      | No snapshots (default) |
| `low`      | 3      | 7     | 1       | 0      | Light protection       |
| `high`     | 24     | 14    | 1       | 1      | Standard protection    |
| `critical` | 36     | 30    | 3       | 5      | Maximum protection     |

### Configuration

Set policy on datasets in your `host_vars`:

```yaml
zfs:
  fastpool:
    datasets:
      compositions:
        policy: critical    # Gets 36 hourly, 3 monthly, 5 yearly
      scratch:                  # No policy = 'none', no snapshots
      media:
        policy: low         # Gets 3 hourly, 1 monthly
```

#### Overriding retention counts

A dataset can override individual counts of its policy with a `retention:` mapping. The policy name is unchanged, so replication (which keys off the name alone, see [ADR-0001](../../docs/adr/0001-policy-is-the-single-backup-flag.md)) is unchanged too:

```yaml
zfs:
  fastpool:
    datasets:
      compositions:
        datasets:
          gotosocial:
            policy: critical     # still backed up and sent off-site
            retention:
              hourly: 6          # instead of 36
              daily: 7           # instead of 30
```

Counts you do not name keep the policy's value. Use this for a dataset whose write pattern makes the policy's frequency expensive — for example a database that rewrites most of itself each day, where ZFS cannot share blocks between snapshots.

### Advanced Features

#### Policy Inheritance (`children_inherit_policy`)

Parent datasets can pass their policy to declared children. This reduces duplication in configuration:

```yaml
zfs:
  fastpool:
    datasets:
      compositions:
        policy: critical
        children_inherit_policy: true
        datasets:
          gitea:              # Inherits 'critical'
          jellyfin:           # Inherits 'critical'
          logs:
            policy: none  # Override with explicit value
```

**Use case:** Use this for Docker Compose parent datasets, where most containers share the same backup policy but a few need exceptions.

#### Runtime Child Discovery (`snapshots_discover_children`)

This automatically discovers and snapshots child datasets created outside Ansible (for example, Docker volumes):

```yaml
zfs:
  fastpool:
    datasets:
      compositions:
        policy: critical
        snapshots_discover_children: true  # Snapshots all Docker-created children
```

When `snapshots_discover_children: true`, the snapshot scripts query ZFS at runtime to find all child datasets and apply the parent's policy to them. This is essential for Docker environments where volume datasets are created dynamically.

**Observing discoveries:**
```bash
sudo /opt/zfs-policy/zfs-snapshot --type hourly --dry-run --debug
```

#### Combining Both Features

You can use both together to handle declared children (with inheritance) and undeclared children (with discovery):

```yaml
zfs:
  fastpool:
    datasets:
      compositions:
        policy: critical
        children_inherit_policy: true        # For declared children
        snapshots_discover_children: true     # For Docker volumes
        datasets:
          logs:
            policy: none        # Explicitly skip this one
```

**For detailed documentation**, including use cases, troubleshooting, and feature comparisons, see [docs/zfs.md](../../docs/zfs.md#advanced-dataset-policy-management).

### Snapshot Naming

Snapshots follow a consistent naming convention:

```
autosnap_YYYY-MM-DD_HH:MM:SS_hourly
autosnap_YYYY-MM-DD_HH:MM:SS_daily
autosnap_YYYY-MM-DD_HH:MM:SS_monthly
autosnap_YYYY-MM-DD_HH:MM:SS_yearly
```

### Schedule

| Timer                        | Schedule              | Description                     |
| ---------------------------- | --------------------- | ------------------------------- |
| `zfs-snapshot-hourly.timer`  | Every hour at :00     | Creates hourly snapshots        |
| `zfs-snapshot-daily.timer`   | Daily at 00:15        | Creates daily snapshots         |
| `zfs-snapshot-monthly.timer` | 1st of month at 00:20 | Creates monthly snapshots       |
| `zfs-snapshot-yearly.timer`  | Jan 1st at 00:25      | Creates yearly snapshots        |
| `zfs-prune.timer`            | Every hour at :30     | Removes expired snapshots       |
| `zfs-snapshot-report-cache.timer` | Every 5 minutes | Refreshes the report cache JSON |

## Installed Components

### Scripts

Find the scripts in `/opt/zfs-policy/` (also added to the system-wide `PATH` via `/etc/profile.d/zfs-policy-path.sh`):

- `zfs-snapshot` - Creates snapshots for datasets based on policy
- `zfs-prune` - Removes old snapshots that exceed the retention limit
- `zfs-snapshot-report` - Reports each dataset's policy and snapshot counts; writes a JSON cache for API consumption

### Systemd Units

The role installs services and timers to `/etc/systemd/system/`, including a cache-refresh service (`zfs-snapshot-report-cache`) that writes `report.json` to `{{ system_zfs_policy_cache_file }}`.

## Manual Usage

Both scripts support manual execution with debug and dry-run modes.

**Note:** Actual snapshot operations need root privileges. You can use `sudo`, or use `--dry-run` to avoid needing them:

```bash
# Preview what snapshots would be created (no sudo needed)
/opt/zfs-policy/zfs-snapshot --type hourly --dry-run --debug

# Preview what would be pruned (no sudo needed)
/opt/zfs-policy/zfs-prune --dry-run --debug

# Actually create snapshots (requires sudo)
sudo /opt/zfs-policy/zfs-snapshot --type hourly

# Check timer status
systemctl list-timers 'zfs-*'

# View recent activity
journalctl -u zfs-snapshot-hourly --since "1 hour ago"
```

## Role Variables

Find all variables in `defaults/main.yaml`:

| Variable | Default | Description |
|----------|---------|-------------|
| `system_zfs_policy_snapshots_enable` | `true` | Enable/disable automatic snapshots (when `false`, timers are stopped and disabled but scripts remain installed) |
| `system_zfs_policy_snapshot_prefix` | `autosnap` | Prefix for snapshot names |
| `system_zfs_policy_script_path` | `/opt/zfs-policy` | Script installation path |
| `system_zfs_policy_log_dir` | `/var/log/zfs-policy` | Log directory |
| `system_zfs_policy_cache_file` | `/var/cache/zfs-snapshot-report/report.json` | Cache file the report timer refreshes for API consumption |
| `system_zfs_policy_definitions` | (see defaults) | Policy retention counts |
| `system_zfs_policy_timer_hourly` | `*:00` | Hourly timer schedule |
| `system_zfs_policy_timer_daily` | `*-*-* 00:15` | Daily timer schedule |
| `system_zfs_policy_timer_monthly` | `*-*-01 00:20` | Monthly timer schedule |
| `system_zfs_policy_timer_yearly` | `*-01-01 00:25` | Yearly timer schedule |
| `system_zfs_policy_timer_prune` | `*:30` | Prune timer schedule |
| `system_zfs_policy_timer_cache` | `*:0/5` | Report-cache refresh schedule |
| `system_zfs_policy_healthchecksio_enabled` | `false` | Create a dead-man's-switch check per host and ping it after each successful snapshot run |
| `system_zfs_policy_healthchecksio_api_key` | `{{ healthchecks_api_key }}` | Healthchecks API key |
| `system_zfs_policy_healthchecksio_api_url`, `_ping_url` | `{{ healthchecks_api_url }}`, `{{ healthchecks_ping_url }}` | Where checks are made and pinged. The ping URL is used by the snapshot services on this host |
| `system_zfs_policy_mqtt_enabled` | `false` | Publish snapshot staleness and pool capacity to MQTT after each cache update |
| `system_zfs_policy_mqtt_snapshots_enabled` | `true` | Include snapshot staleness and refresh the snapshot cache when MQTT publishing is enabled; `false` publishes pool capacity only |
| `system_zfs_policy_mqtt_host` | `mqtt.{{ domainname_infra }}` | MQTT broker |
| `system_zfs_policy_mqtt_topic_prefix` | `homeinfra/monitoring/zfs` | Topic prefix for staleness messages |
| `system_zfs_policy_stale_threshold_multiplier` | `2` | A dataset is stale when its newest snapshot is this many times older than its policy interval |

## Monitoring

- **Healthchecks** (`system_zfs_policy_healthchecksio_enabled`): creates one dead-man's-switch check named `<host> - ZFS snapshots` and pings it after each successful snapshot run. Enabled on every host that runs this role.
- **MQTT** (`system_zfs_policy_mqtt_enabled`): the report script publishes per-dataset staleness (and Home Assistant discovery payloads) to the broker at `mqtt.{{ domainname_infra }}`. A dataset counts as stale when its newest snapshot is more than `system_zfs_policy_stale_threshold_multiplier` times its policy interval.
- **Pool capacity over MQTT**: the same run publishes one `sensor.<host>_<pool>_capacity` per pool, from `zpool list`. The state is the used percentage; `size_bytes`, `allocated_bytes`, `free_bytes`, `used_percent`, `free_percent` and `health` are attributes of the retained state message on `<prefix>/<host>/pools/<pool>`. The sensor is attached to the host's device, so HA shows it as "<host> <pool> Capacity".

  A percentage cannot come from psutil: `statvfs` reports a dataset's own used space plus the pool's available space as its "size", so `disk_usage percent` measures the dataset, not the pool — camina's fastpool read 0.0 % while 16 % of the pool was allocated. Only `zpool` knows the pool-wide figures. `used_percent` and `free_percent` are both calculated against the pool size, so they do not sum to 100: ZFS reserves space that neither counts.

## Integration with Backups

This role handles local snapshots only. The `backups-zfs-client` and `backups-zfs-server` roles handle replication of snapshots to the backup infrastructure.

The snapshot naming convention works with the backup scripts. These scripts need the snapshots to exist for incremental sends.
