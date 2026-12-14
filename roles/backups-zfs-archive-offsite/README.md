# ZFS archive - off-site

A ZFS archive is the final step in this backup solution.

1. Each ZFS-enabled machine stores its own snapshots.
2. The central backup server pulls the snapshots into an encrypted dataset.
3. The backup server pushes snapshots to a local archive and to a remote off-site archive. The remote archive is untrusted. It receives only raw encrypted backups, with no key loading.

A ZFS archive can only receive backups. It cannot pull backups from other hosts.

## Prerequisites

You must create the destination dataset before you run this role. Define it in the host's `zfs:` variable configuration with encryption enabled:

```yaml
zfs:
  poolname:
    datasets:
      encryptedbackups:
        properties:
          encryption: aes-256-gcm
          keylocation: "{{ vault_zfs_default_encryption_passphrase_path }}"
          keyformat: passphrase
```

These settings let the dataset receive raw encrypted sends from the backup server. The role fails with an assertion error if the dataset does not exist.

The role installs the backup server's public key (1Password `Host - Backups` › `zfs backups public key`) for the receive user, forced through `/usr/local/bin/restrict_commands.sh`, which whitelists only `zfs list`, `zfs create -o canmount=off` and `zfs receive -F -u`. The receive user gets ZFS permissions on the dataset through `zfs allow`; the encryption key is never loaded on this host.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `backups_zfs_archive_offsite_dataset` | `fastpool/backups/raw` | Dataset that receives the raw encrypted backups |
| `backups_zfs_archive_offsite_user` | 1Password `Host - Backups` › `zfs backups user` | Local system user that receives the backups |

## Deploy

```bash
ansible-playbook playbooks/groups/zfs_backup_offsite/core.yaml
```

No host is currently in the `zfs_backup_offsite` group: the only off-site host died, and today's Offsite copy is the restic repository managed by `backups-restic-offsite` (ADR-0002). This role is kept unchanged for the day a ZFS off-site host exists.
