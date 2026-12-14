# ZFS Backup - Client

Use this role on hosts that need ZFS backups. It starts regular snapshots of the ZFS filesystem. It then installs a ZFS user, so that the backup server can connect over SSH and tell the client to send its ZFS dataset snapshots.

This is a pull strategy, not a push strategy. The client itself never has access to the backup server. This lowers the risk of island-hopping attacks.

## Security

- The backup account is a dedicated system user (uid 1099), and its key is
  installed with `restrict`, which disables port/agent/X11 forwarding, pty
  allocation and `~/.ssh/rc`.
- Only ed25519 keys are accepted. If the 1Password entry is still RSA the role
  warns and leaves the key alone (so backups keep working); once the managed
  key is ed25519, any legacy `ssh-rsa` line for the account is removed.
- `restrict_commands.sh` is installed but deliberately not used as a forced
  command: its whitelist still matches the retired syncoid command set and
  would reject the `ls`/`zfs list`/`zfs holds` calls made by
  `zfs-pull-backups.py`.

## Variables

| Variable | Source | Purpose |
|---|---|---|
| `backups_zfs_client_user` | 1Password `Host - Backups` › `zfs backups user` | Dedicated system user the backup server connects as |
| `backups_zfs_client_public_key` | 1Password `Host - Backups` › `zfs backups public key` | Its authorized key, installed with `restrict` |

The delegated ZFS permissions are given per dataset for every dataset the host's `zfs:` config marks for backup (the `zfs_backup_datasets` filter).

## Deploy

```bash
ansible-playbook playbooks/groups/zfs_backup_clients/core.yaml
```
