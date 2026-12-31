# obsidian-headless

This role keeps Obsidian vaults in sync with [Obsidian Sync](https://obsidian.md/sync)
from a server, one container per vault, using the
[`obsidian-headless`](https://github.com/awfulwoman/obsidian-headless) image
(built from that repo, which wraps the official `ob` client). Each vault is a
directory on its own ZFS dataset. The server is an ordinary Obsidian Sync
client, so every other client (laptop, phone) gets the vault from Obsidian's
servers and nothing else carries it between machines.

No web UI, no DNS name, no Traefik.

## What it does

1. Checks each vault directory is a mounted dataset, and hands it to
   `ansible_user` (the container runs as uid 1000).
2. Writes one `.environment_vars-<slug>` file per vault with the login token,
   the vault name and the end-to-end key (all from 1Password).
3. Deploys the compose file and starts a container per vault. On its first
   start a container links its directory to the remote vault; after that it
   runs `ob sync --continuous`.

## Secrets (`External - Obsidian`)

| Field | Content |
|---|---|
| `auth token` | The login token. Created by hand, once (below) |
| `e2e key - <slug>` | The vault's end-to-end encryption password. `e2e key - charlie` is created by `playbooks/utility/provision-secrets/obsidian.yaml` |

Getting the token: on any machine with Node 22, run `npm install -g
obsidian-headless && ob login` (email, password, 2FA), then paste the content
of `~/.config/obsidian-headless/auth_token` into a concealed field `auth token`
on the 1Password item. The token lasts until you log out or revoke it in your
Obsidian account. Nobody logs in on the server.

## Variables

| Variable | Default | Description |
|---|---|---|
| `composition_obsidian_headless_vaults` | `[]` | `name` (the remote vault's exact name) and `slug` (lower case) per vault |
| `composition_obsidian_headless_vault_root` | `/slowpool/charlie/obsidian` | Parent of the vault directories; one ZFS dataset per vault sits under it |
| `composition_obsidian_headless_image` | `ghcr.io/awfulwoman/obsidian-headless:latest` | Pulled on every deploy |
| `composition_obsidian_headless_key_item` | `External - Obsidian` | 1Password item for the token and keys |
| `composition_obsidian_headless_device_name` | `{{ inventory_hostname }}` | Name shown in Obsidian Sync's version history |

## Adding a vault

1. Add a dataset under `obsidian:` in the host's `zfs:` tree and run `system-zfs`.
2. Add the field `e2e key - <slug>` to `External - Obsidian` in 1Password by
   hand: the key is the one chosen when the vault was created in Obsidian.
3. Add `{name, slug}` to `composition_obsidian_headless_vaults` and deploy.

## Volumes

| Path | Purpose |
|---|---|
| `<vault_root>/<slug>` → `/vault` | The vault, read/write |
| `{{ composition_config }}/<slug>` → `/config` | The vault link and sync state. Lose it and the next start links the vault again and merges it with the remote |

## Caveats

- **Linking a non-empty directory merges it with the remote vault.** Files only
  on one side are copied across. A note moved locally and still at its old path
  remotely ends up in both places. Snapshot first, and see
  `playbooks/utility/migrate-obsidian-vault.yaml` for seeding the directory.
- **A failed sync restarts the container.** A lost login or an expired
  subscription shows as a restarting or unhealthy container in Beszel; read
  `docker logs obsidian-headless-<slug>`. The healthcheck only confirms the sync
  process is running, not that files are moving.
- **Don't also sync the directory with Syncthing.** Two engines on one folder
  produce conflict files that then reach every device.
- `:latest` is our own image: a push to its repo changes the next deploy. The
  `ob` client version is pinned inside the image.

## Deploy

Runs on server-64gb-storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=obsidian-headless
```

## DNS

None.
