# ZFS Backups Server

This role sets this host as a backup server. It pulls ZFS datasets from hosts configured with `backups-zfs-client`, and can push the resulting encrypted replicas off-site to a `backups-zfs-archive-offsite` host.

## Push vs Pull

The backup host pulls datasets from other hosts, and pushes datasets to off-site hosts. The other hosts never connect directly to the backup host. Instead, the backup host makes an SSH connection to each machine. It then either starts a `zfs send` from that machine to itself with a locked-down user, or starts `zfs receive` and pushes directly to an off-site host.

## Policy-driven backups

In a host's `zfs` config, each dataset can have the `importance` attribute set. Both the `backups-zfs-*` roles and the `system-zfs-policy` role use this attribute.

## How it runs

- The role installs `zfs-pull-backups` and `zfs-push-backups` into a venv at `/opt/zfsbackup`, plus one wrapper script per client in `zfs_backup_clients`.
- Each client is pulled on its own cron schedule: hours `10,12,16,20,0`, with each client's minute staggered 7 minutes after the previous one. Every job takes one host-wide `flock` (90-minute wait, then it gives up) and runs at idle CPU and IO priority.
- The pull keeps a ZFS hold on the client's snapshot that the replica currently sits on, so the client's retention cannot prune the common base out from under an incremental send. Release the holds (`zfs release`) before decommissioning this server.
- With `backups_zfs_server_healthchecksio_enabled`, one healthchecks.io check per client tracks its pulls. With `backups_zfs_server_mqtt_enabled`, each pull publishes staleness status to MQTT for Home Assistant.
- The off-site push (`backups_zfs_server_offsite_enabled`, default off) pushes every `critical` replica to each host in the offsite group. No off-site ZFS host currently exists; the Offsite copy is the restic repository of `backups-restic-offsite` (ADR-0002).

## Commands

### zfs-pull-backups

Pulls ZFS datasets from a remote host to the local backup server. It handles the first full sync and later incremental transfers on its own.

```bash
zfs-pull-backups --host <hostname> --name <client> --datasets <dataset1> [dataset2 ...] [options]
```

**Required arguments:**

- `--host` - Remote host to pull from
- `--datasets` - Space-separated list of source datasets on the remote host

**Optional arguments:**

- `--name` - Client name used for the local replica path (defaults to `--host`)
- `--user` - SSH user for the remote connection (default: the configured backup user)
- `--destination` - Local dataset that receives backups (default: `backups_zfs_server_local_dataset`)
- `--mqtt-host`, `--mqtt-topic-prefix`, `--mqtt-name` - Publish pull status to MQTT
- `--debug` - Show commands and detailed progress
- `--quiet`, `-q` - Hide informational output (errors still show)

### zfs-push-backups

Pushes ZFS datasets from the local backup server to a remote host, typically off-site storage. It uses raw send (`-w`) to keep encryption intact, and handles the first full sync and later incremental transfers on its own.

```bash
zfs-push-backups --host <hostname> --datasets <dataset1> [dataset2 ...] --destination <remote-dataset> [options]
```

**Required arguments:**

- `--host` - Remote host to push to
- `--datasets` - Space-separated list of local source datasets to push
- `--destination` - Remote dataset that receives backups

**Optional arguments:**

- `--user` - SSH user for the remote connection (default: the configured backup user)
- `--strip-prefix` - Prefix to remove from dataset paths (default: `backups_zfs_server_local_dataset`)
- `--bwlimit` - Bandwidth limit for transfers, e.g. `10m` (requires `pv`)
- `--debug` - Show commands and detailed progress
- `--quiet`, `-q` - Hide informational output (errors still show)

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `backups_zfs_server_local_dataset` | `slowpool/encryptedbackups` | Local dataset holding the encrypted replicas |
| `backups_zfs_server_pull_group` | `zfs_backup_clients` | Inventory group pulled from |
| `backups_zfs_server_cron_hour` | `"10,12,16,20,0"` | Pull hours |
| `backups_zfs_server_cron_stagger_minutes` | `7` | Minutes between consecutive clients' pulls |
| `backups_zfs_server_global_lock` | `/run/zfs-backups.lock` | Host-wide lock shared by every pull and push |
| `backups_zfs_server_hold_enabled` | `true` | Keep a ZFS hold on the client's replicated snapshot |
| `backups_zfs_server_healthchecksio_enabled` | `false` | One healthchecks.io check per client |
| `backups_zfs_server_mqtt_enabled` | `false` | Publish pull staleness status to MQTT |
| `backups_zfs_server_offsite_enabled` | `false` | Push replicas off-site (needs an off-site host) |

The SSH user, public key and private key come from 1Password `Host - Backups` (`zfs backups user`, `zfs backups public key`, `zfs backups private key`); the private key is installed for `ansible_user` and root.

## Deploy

```bash
ansible-playbook playbooks/groups/zfs_backup_servers/core.yaml
```
