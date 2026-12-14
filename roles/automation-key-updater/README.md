# automation-key-updater

This role fetches SSH public keys from a GitHub user account and keeps them updated through cron.

## Purpose

This role gives disaster recovery for SSH access. It syncs SSH keys from GitHub on a schedule. If you lose local SSH keys, you can still access machines, as long as you can push new keys to your GitHub account.

## Features

- Fetches public keys from `https://github.com/<username>.keys`.
- Installs ed25519 keys only (`ssh-ed25519` and `sk-ssh-ed25519`); RSA and
  ECDSA entries on the GitHub account are ignored. If no ed25519 key is found,
  the run fails and leaves `authorized_keys` untouched.
- Installs the **deployer's** public key from 1Password. It is not on the GitHub
  account: it is a fleet-wide deploy credential, and a key there would be a
  second way into everything the GitHub keys already reach.
- Runs immediately on deployment.
- Schedules updates through cron, twice daily at 08:17 and 18:17 by default
  (`automation_key_updater_cron_hour: "8,18"`, `automation_key_updater_cron_minute: "17"`).
- Uses markers to manage both blocks safely, without changes to other authorized_keys entries.

## Configuration

```yaml
# GitHub username to fetch keys from (currently fetched from GitHub)
automation_key_updater_username: "awfulwoman"

# Target user account
automation_key_updater_target_user: "{{ ansible_user }}"

# Cron schedule
automation_key_updater_cron_hour: "8,18"
automation_key_updater_cron_minute: "17"

# The deployer's public key, read on the controller and installed for the cron
# script. The item may not exist yet (a host bootstrapped before it): that is a
# warning, not a failure.
automation_key_updater_deployer_item: "Global - Ansible"
automation_key_updater_deployer_key_path: "/etc/automation-keys/deployer.pub"
```

## Implementation

- Installs the script to `/usr/local/bin/update-automation-keys`.
- Creates a cron job that runs as root.
- Writes the deployer's public key to `automation_key_updater_deployer_key_path`
  from 1Password, during the role run on the controller. No Connect token is
  placed on the host, and the cron job keeps its current shape.
- Marks keys with `# BEGIN/END GITHUB KEYS` and `# BEGIN/END DEPLOYER KEY`
  comments.
- Replaces both blocks on each run. The deployer block is removed first and
  re-added only if the file holds a key, so revoking it in 1Password (and
  removing the file on the next role run) closes the access.

## Related

- GitHub Issue: #157, #444
- Used by: `bootstrap-ubuntu-server`
- Consumer of the deploy key: `composition-playrunner`
