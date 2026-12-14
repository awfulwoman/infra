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

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `composition_homeassistant_webmention_webhook_id` | 1Password `App - Home Assistant` › `webmention webhook id` | Secret path of the Nabu Casa cloud webhook used by the webmention automation |
| `composition_homeassistant_webmention_notify` | `notify.charlies_iphone` | Notify entities that receive webmention notices; empty = persistent notification only |

## Notes

`scripts/decrypt-backups.py` is a standalone helper (not deployed): it decrypts password-protected Home Assistant backup tarballs (HA's own "secure tar" format) by hand.

## Deploy

Runs on homebrain.

```bash
ansible-playbook playbooks/hosts/minipc-8gb-homebrain/core.yaml --tags composition -e target_composition=homeassistant
```

## DNS

Registers subdomain: `homeassistant`
