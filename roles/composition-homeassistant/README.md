# Home Assistant

Home Assistant is the central home-automation platform. It provides device integrations, automations, dashboards, and energy monitoring.

The container runs with `network_mode: host` and `privileged: true`, to support Bluetooth, mDNS discovery, and direct hardware access. The role mounts the D-Bus socket read-only, to enable Bluetooth device communication. It also installs the `bluez` apt package on the host, for the same reason.

The role also manages several HA configuration files (`configuration.yaml`, `secrets.yaml`, `template.yaml`, `input_select.yaml`), templated from `templates/ha/`, plus the automations in `templates/ha/automations/` (see below) and two custom Lovelace cards (`zfs-snapshot-card.js`, `zfs-backup-card.js`) deployed into the `www/` directory. A change to any of the config files or automations triggers a handler that restarts HA.

The separate [`composition-esphome`](../composition-esphome/README.md) role deploys ESPHome, which manages the ESP-based embedded devices that HA talks to. [`composition-homeassistant-personal`](../composition-homeassistant-personal/README.md) layers personal config on top of this role.

## Key integrations

- **MQTT**: HA configuration includes MQTT-based server power control (WoL + suspend via MQTT topic `servers/<hostname>`) for storage and backups.
- **Powercalc**: the `powercalc` integration is enabled in `configuration.yaml`.
- **Traefik**: the compose file sets only `traefik.enable=true`. Routing lives in `composition-reverseproxy`'s `homeassistant` file provider, which serves `https://homeassistant.{{ domainname_infra }}` and proxies to the host's LAN address on 8123 — HA runs on host networking, so it is not reachable through the Docker network.

## Ports

Host networking — HA listens on `8123`.

## Volumes

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/homeassistant` | HA configuration |
| `{{ composition_config }}/media` | HA media files |
| `/var/run/dbus` | Bluetooth D-Bus (read-only) |

## Automations managed here

`automations.yaml` is written by the HA UI, so infra leaves it alone. Automations that need to
come from this repo (secrets, shared with a service) live in `templates/ha/automations/` and are
loaded with `automation manual: !include_dir_merge_list automations/`, next to
`automation ui: !include automations.yaml`. Edit those in infra, not in the UI.

- `webmention.yaml`: notices from [webmention-server](../composition-webmention-server/README.md)
  (new Webmentions to review, alerts). It is a webhook trigger with `local_only: false`, reached
  through a Nabu Casa cloud webhook. The id is 1Password `App - Home Assistant` › `webmention webhook id`.
  Turn the cloud webhook on in Settings > Home Assistant Cloud > Webhooks, put the
  `https://hooks.nabu.casa/...` URL in 1Password `App - Home Assistant` › `webmention webhook url`, and set
  `composition_homeassistant_webmention_notify` to the phone's notify entity. A change to any
  of these files restarts HA.
- `projector-power-on.yaml`: when the projector's mains plug (a Zigbee2MQTT metered switch) goes from
  off to on, waits for the ESPHome controller to be reachable, waits 3 seconds, then turns on the
  controller's `Power` switch so it sends the projector its RS-232 power-on command (see
  [composition-esphome](../composition-esphome/README.md)). Skipped if the projector already reports
  `On`. It ignores `unavailable` to `on`, so a Home Assistant or Zigbee restart doesn't power the
  projector up, and runs in `single` mode so a flapping plug can't stack runs. The entity ids are the
  `composition_homeassistant_projector_*` variables, checked against the HA registry. HA puts the device's
  area in front of ESPHome entity ids (`switch.living_room_projector_controller_power`), so don't derive
  them from the ESPHome name. A wrong id doesn't fail loudly: the run aborts at the first condition
  that names it, with only an "unknown entity" warning in the log and an automation trace.
- `projector-power-off.yaml`: the counterpart. When the controller reports the projector going from `On`
  to `Off` (whoever turned it off, the remote included), waits until the plug's power reading has stayed
  below `composition_homeassistant_projector_off_below_watts` (10 W) for `composition_homeassistant_projector_off_delay`
  (2 minutes), then switches the plug off. The projector spends a while cooling down with the fan
  running, which is why it waits for the draw to settle rather than cutting power at once. If the
  reading is already under the limit when the projector turns off, it makes sure it stays under for
  the whole delay, and gives up (leaving the plug on) if the draw rises again, until the next turn-off.
  If the projector comes back on while it waits, the plug is left on. A new turn-off restarts the wait,
  and `unavailable` to `Off` is ignored, so a controller or HA restart doesn't cut a projector left in standby.
  Measured: about 235 W when on, 14 to 24 W for roughly 3 minutes while it shuts down, then a steady
  8 W standby. That is only 2 W under the 10 W limit; raise
  `composition_homeassistant_projector_off_below_watts` if a bad reading ever stops the plug being cut.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `composition_homeassistant_webmention_webhook_id` | 1Password `App - Home Assistant` › `webmention webhook id` | Secret path of the Nabu Casa cloud webhook used by the webmention automation |
| `composition_homeassistant_webmention_notify` | `notify.charlies_iphone` | Notify entities that receive webmention notices; empty = persistent notification only |
| `composition_homeassistant_projector_plug` | `switch.livingrm_projector_meteredswitch` | Mains plug that feeds the projector (trigger of the projector power-on automation) |
| `composition_homeassistant_projector_plug_power` | `sensor.livingrm_projector_meteredswitch_power` | The plug's power reading in W (read by the power-off automation) |
| `composition_homeassistant_projector_off_below_watts` | `10` | Watts the reading must stay under before the plug is switched off |
| `composition_homeassistant_projector_off_delay` | `00:02:00` | How long it must stay under the limit |
| `composition_homeassistant_projector_esphome_switch` | `switch.living_room_projector_controller_power` | The ESPHome controller's `Power` switch (the action) |
| `composition_homeassistant_projector_power_state` | `sensor.living_room_projector_controller_power_state` | The controller's `Power State` text sensor, `On` / `Off` |

## Notes

`scripts/decrypt-backups.py` is a standalone helper (not deployed): it decrypts password-protected Home Assistant backup tarballs (HA's own "secure tar" format) by hand.

## Deploy

Runs on homebrain.

```bash
ansible-playbook playbooks/hosts/minipc-8gb-homebrain/core.yaml --tags composition -e target_composition=homeassistant
```

## DNS

Registers subdomain: `homeassistant`
