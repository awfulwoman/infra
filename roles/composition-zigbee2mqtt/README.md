# Zigbee2MQTT

Deploys [Zigbee2MQTT](https://www.zigbee2mqtt.io/), a bridge that connects a Zigbee USB coordinator to an MQTT broker. This gives direct device interaction without the need for Home Assistant's built-in Zigbee stack. The container runs privileged with access to the USB dongle and udev, and exposes a web frontend for device management and monitoring.

## Key variables

| Variable | Default | Description |
|---|---|---|
| `zigbee_usb_device` | `/dev/serial/by-id/usb-Silicon_Labs_Sonoff_Zigbee_3.0_USB_Dongle_Plus_0001-if00-port0` | Host path to the Zigbee USB coordinator |

## Ports

| Port | Purpose |
|---|---|
| 9091 | Web frontend (proxied via Traefik) |

## Volumes

| Path | Purpose |
|---|---|
| `composition_config` | Zigbee2MQTT app data (config, device database) |
| `/run/udev` (read-only) | udev access for USB device enumeration |
| `/etc/localtime` (read-only) | Host timezone |

## Integrations

- **Traefik**: Web UI exposed via HTTPS at `zigbee2mqtt.{{ domainname_infra }}` with the host's default certificate (internal wildcard)
- **MQTT**: Bridges Zigbee devices to the MQTT broker (broker address configured in Zigbee2MQTT's own `configuration.yaml`, inside the data volume — the role does not template it)
- **Home Assistant**: Zigbee devices become available in HA via MQTT discovery
- **DNS**: Registers the `zigbee2mqtt` label; the internal CNAME is derived by the `dns_records` filter in `infra-named`
- **Permissions**: Ansible adds `ansible_user` to the `dialout` group for USB serial access

The data volume holds the Zigbee network key and the device pairings, so its ZFS policy is `critical`.

## Deploy

Runs on homebrain.

```bash
ansible-playbook playbooks/hosts/minipc-8gb-homebrain/core.yaml --tags composition -e target_composition=zigbee2mqtt
```
