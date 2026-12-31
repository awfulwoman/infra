# system-obsidian-headless

This role keeps Obsidian vaults in sync with [Obsidian Sync](https://obsidian.md/sync)
from a server, with [obsidian-headless](https://github.com/obsidianmd/obsidian-headless)
(`ob`). Each vault is a directory on its own ZFS dataset; one systemd unit per
vault runs `ob sync --continuous`. The server is an ordinary Obsidian Sync
client, so every other client (laptop, phone) gets the vault from Obsidian's
servers and nothing else carries it between machines.

## What it does

1. Installs Node.js (`system_obsidian_headless_node_version`, 22) with nvm and
   `obsidian-headless` (pinned) with that Node's `npm`.
2. Stops with a clear error until someone has run `ob login` on the host.
3. Creates `<root>/<slug>` for each vault, owned by `ansible_user`.
4. Links each vault to its remote vault with `ob sync-setup`, using the
   end-to-end key from 1Password.
5. Deploys and starts `obsidian-headless-<slug>.service`.

## One-off manual step

`ob login` needs your Obsidian password and 2FA, so it can't be automated.
The first run installs `ob` and then fails the "Assert logged in" task. Log in
as the deploy user, then run the role again:

```bash
PATH=$(dirname "$(. ~/.nvm/nvm.sh && nvm which 22)"):$PATH ob login
```

The credentials are a flat file in that user's home, so the service picks
them up (obsidian-headless dropped the system keychain).

## Variables

| Variable | Default | Description |
|---|---|---|
| `system_obsidian_headless_vaults` | `[]` | `name` (the remote vault's exact name) and `slug` (lower case; names the directory, unit and key field) |
| `system_obsidian_headless_root` | `/slowpool/charlie/obsidian` | Parent of the vault directories; one ZFS dataset per vault sits under it |
| `system_obsidian_headless_node_version` | `22` | Node.js major `ob` runs under (22 or later is required) |
| `system_obsidian_headless_version` | pinned | `obsidian-headless` version |
| `system_obsidian_headless_key_item` | `External - Obsidian` | 1Password item; the key is the field `e2e key - <slug>` |
| `system_obsidian_headless_device_name` | `{{ inventory_hostname }}` | Name shown in Obsidian Sync's version history |

## Adding a vault

1. Add a dataset under `obsidian:` in the host's `zfs:` tree.
2. Add `e2e key - <slug>` to `External - Obsidian` (see
   `playbooks/utility/provision-secrets/obsidian.yaml`).
3. Add `{name, slug}` to `system_obsidian_headless_vaults` and run the role.

## Caveats

- **Linking a non-empty directory merges it with the remote vault.** Files
  only on one side are copied across. A note moved locally and still at its old
  path remotely ends up in both places. Snapshot first.
- **Nothing alerts when `ob` stops.** The unit restarts itself every 30
  seconds, but a lost login or an expired subscription keeps failing. Check
  `systemctl status obsidian-headless-<slug>`, or `ob sync-status --path <dir>`.
- **Don't also sync the directory with Syncthing.** Two engines on one folder
  produce conflict files that then reach every device.
- The end-to-end key is passed to `ob sync-setup` on its command line for that
  one call, so it is briefly visible in `ps` on the host.
