# Server NUT

This role configures a host as a Network UPS Tools (NUT) server, in `netserver` mode. The host communicates directly with a physically attached UPS over USB, and exposes UPS state to NUT clients on the network.

## What it does

The role installs `nut`, `nut-client`, and `nut-server`. It then deploys a complete set of NUT configuration files to `/etc/nut/`:

- **`nut.conf`** — Sets `MODE=netserver`.
- **`ups.conf`** — Configures the locally attached UPS. Currently hardcoded for an Eaton Ellipse ECO connected via USB (`usbhid-ups` driver, vendor `0463`, product `ffff`).
- **`upsd.conf`** — Binds the NUT daemon to `0.0.0.0:3493` to accept connections from clients on the local network.
- **`upsd.users`** — Creates the `admin` user with full `instcmds` and `SET` permissions, used by `upsmon` on both the server and remote clients.
- **`upsmon.conf`** — Configures the server-local `upsmon` process (primary mode) to monitor the local UPS and initiate shutdown on power loss.
- **`upssched.conf`** — Scheduling configuration for NUT event notifications.

The role also deploys a UFW application profile (`nut.ufw.profile`) to `/etc/ufw/applications.d/`, and restarts UFW. This lets firewall rules reference NUT by name, rather than by port number.

## Variables

| Variable | Default | Description |
|---|---|---|
| `state` | `present` | `absent` stops and disables the NUT services and removes the packages, `/etc/nut` and the UFW profile. |
| `nut_user_password` | 1Password `App - NUT` › `user password` | Password for the NUT `admin` user, read with the `onepassword_connect` lookup. |

## Design Notes

UPS hardware details (USB vendor and product IDs, bus) are fixed in `ups.conf`, for the specific Eaton unit in use. If the UPS is replaced, or moves to a different USB bus, the template needs an update. The example templates in `templates/etc-examples/` document the full range of NUT configuration options, and serve as a reference for future adjustments.

Currently the only playbook reference to this role (`minipc-8gb-homebrain`) runs it with `state: absent`: no host currently acts as the NUT server.
