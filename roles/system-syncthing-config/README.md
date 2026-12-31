# system-syncthing-config

This role configures every managed Syncthing instance declaratively from one
place. It runs on camina, the control node, and reaches each instance over its
REST API. It installs nothing: `composition-syncthing` (Linux, in a container)
and `system-syncthing-macos` (native) run the daemons.

## What it does

1. **Discover.** It reads the device ID of each host named in
   `syncthing_folders` from `/rest/system/status`. IDs are never recorded in
   inventory, so a rebuilt instance gets re-paired on the next run. Hosts
   named in `syncthing_unmanaged_peers` are exempt from discovery: they are
   not instances camina can reach, so their device ID is declared there once
   instead.
2. **Derive.** It works out each host's devices, folders and ignore patterns
   with the `syncthing_host_config` filter
   (`plugins/filters/syncthing_config.py`). Peers get an explicit
   `tcp://<host_ipv4>:22000` address, because container instances can't rely on
   local discovery.
3. **Apply.** It upserts each device and folder. It starts from the live
   object, or from Syncthing's defaults for a new one, overlays the declared
   fields, and does a `PUT` only when that changes something. It sets ignore
   patterns through `/rest/db/ignores`. A `.stignore` file isn't synced, so each
   member sets its own.
4. **Secure.** It sets the web UI login on every instance.
5. **Restart.** It restarts an instance if the API reports that a restart is
   required.

It only touches objects that are declared, plus the folders named in
`syncthing_retired_folders`, which it removes (the files stay on disk). Devices and folders added by hand,
such as storage's Misc, Memes and Screenshots shared with a laptop, are left
alone.

## Reaching instances

| Instance | Default endpoint |
|---|---|
| Container (`composition-syncthing`) | `https://syncthing-<host_name>.<domainname_infra>`, through that host's Traefik |
| Native (`system-syncthing-macos`) | set in host_vars: Syncthing's own self-signed HTTPS on `:8384` |

## Variables

| Variable | Where | Description |
|---|---|---|
| `syncthing_folders` | `group_vars/infra/core.yaml` | Folder list: `id`, `label`, `path`, `hosts`, `ignores`, optional `rescan_interval` (seconds; omitted = leave Syncthing's own value) |
| `syncthing_retired_folders` | `group_vars/infra/core.yaml` | Folders to remove from the config of the hosts listed: `id`, `hosts`. Files stay on disk. Delete an entry once every host has been through a run |
| `syncthing_unmanaged_peers` | `group_vars/infra/core.yaml` | Devices without a reachable API: `device_id` (required), optional `address`; merged into the peer map, never configured themselves |
| `syncthing_api_key` | 1Password `App - Syncthing` › `api key` | Shared key; each daemon gets it as `STGUIAPIKEY` |
| `syncthing_gui_user` / `syncthing_gui_password` | defaults / 1Password `Infra - Syncthing` › `password` | Web UI login |
| `syncthing_api_url` | instance host_vars | Overrides the Traefik endpoint |
| `syncthing_api_validate_certs` | instance host_vars | `false` for a self-signed endpoint |
| `syncthing_folder_root` | instance host_vars | The root Syncthing sees for folder paths (default `/var/syncthing`) |

## Adding a host

Deploy Syncthing on the host, add it to the `hosts` of each folder it should
hold, then run camina with `--tags system-syncthing-config`.

## Adding an unmanaged device

For a device camina cannot reach - a laptop, say - record its device ID in
`syncthing_unmanaged_peers` (paste it from the device's own Syncthing UI
under Actions › Show ID), keyed by a short name:

```yaml
syncthing_unmanaged_peers:
  laptop-x:
    device_id: "ABCD123-..."
    address: ""            # or a Tailscale IP for a pinned tcp:// address
```

Add that same name to the `hosts` of each folder it should hold, then run
camina with `--tags system-syncthing-config`. Every managed instance in
those folders gains the device and shares the folder with it; the device
shows a share prompt it accepts locally. Unmanaged devices are never
configured themselves - only the instances that share with them.
