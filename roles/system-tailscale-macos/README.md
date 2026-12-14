# system-tailscale-macos

This role runs Tailscale headless on macOS: the Homebrew formula's
`tailscaled` in a root LaunchDaemon, instead of the standalone GUI app.
The GUI app and the daemon fight over the same tunnel, so the role removes
the app first, then installs the formula, enrols the host, and pins its
inventory Tailscale address.

It exists because the `artis3n.tailscale` galaxy role used on Linux hosts
cannot manage macOS. `bootstrap-macos-server` includes this role for every
macOS server (currently malcolm).

## What it does

1. **Remove the GUI app** (when `system_tailscale_macos_remove_gui_app` is
   true): logs the GUI node out, quits the app, deletes
   `/Applications/Tailscale.app` and its `/usr/local/bin/tailscale` wrapper,
   and removes the `tailscale` cask if present.
2. **Install the formula**, which ships both `tailscale` and `tailscaled`.
3. **Start at boot** with `brew services start tailscale` (root
   LaunchDaemon, no login needed; idempotent).
4. **Enrol** when the backend is not already running:
   [`network-tailscale-authkey`](../network-tailscale-authkey/README.md)
   mints a one-time key, then `tailscale up` uses it with
   `--hostname={{ host_name }}` and the inventory's `tailscale_node_tags`.
5. **Pin the address**:
   [`network-tailscale-address`](../network-tailscale-address/README.md)
   holds the host to its declared `host_tailscale_ipv4`. This runs after
   enrolment, because a device only has an address to correct once it exists.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `system_tailscale_macos_bin` | `/opt/homebrew/bin/tailscale` | CLI path used for status, up and the address pin |
| `system_tailscale_macos_args` | `""` | Extra `tailscale up` flags, e.g. `--accept-dns=false` |
| `system_tailscale_macos_remove_gui_app` | `true` | Delete the GUI app and CLI wrapper if present |
