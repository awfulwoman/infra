# ESPHome

ESPHome manages the ESP-based embedded devices around the home: IR blasters, sensors, displays, and a projector controller. It was previously bundled into `composition-homeassistant`, because it is tightly coupled to HA. It now runs as its own composition, so its device configs, secrets, and static assets (fonts) can be managed on their own.

The role runs with `network_mode: host` and `privileged: true`, for mDNS discovery and direct hardware access during compilation and flashing.

## Device configs

Device YAML files live in `templates/esphome/` and deploy as-is, aside from secret substitution, to `{{ composition_config }}/esphome/`. Most devices import shared boilerplate as **local** ESPHome packages:

```yaml
packages:
  esphome: !include packages/esphome.yaml
  wifi: !include packages/wifi.yaml
  ota: !include packages/ota.yaml
  api: !include packages/api.yaml
```

These packages live in `templates/esphome/packages/` and deploy alongside the device configs, to `{{ composition_config }}/esphome/packages/`, so the `!include` paths resolve inside the container's `/config` mount. This used to be a separately published top-level `esphome/` directory, which outside devices could pull through a `remote_package:` GitHub URL fetch. That mechanism is retired now, because this role manages every known device. Everything now deploys from this role, and only from this role.

`packages/buzzer.yaml`, the RTTTL tunes, is specific to the device fleet, not shared ESPHome boilerplate, but it deploys the same way.

`device-controller-projector.yaml` is fully self-contained, with no shared packages. It was written directly in the ESPHome dashboard and carries its own inline `api`/`ota` credentials, still vaulted here (1Password `App - ESPHome` › `projector api key`, 1Password `App - ESPHome` › `projector ota password`). Its RS-232 protocol is documented in [`VIEWSONIC-PROJECTOR-COMMANDS.md`](VIEWSONIC-PROJECTOR-COMMANDS.md).

It exposes these entities to Home Assistant:

| Entity | Type | Notes |
|---|---|---|
| `Power` | switch | Follows the projector's own reply, so it also reflects the remote. |
| `Power State` | text sensor | `On` or `Off`. |
| `Source` | select | VGA, VGA 2, HDMI, Composite. |
| `Lamp Mode` | select | Normal, Eco, Dynamic Eco, SuperEco. |
| `Blank` | switch | Hides the picture, lamp stays on. |
| `Mute` | switch | |
| `Volume Up` / `Volume Down` | buttons | The projector has no absolute volume command. |
| `Volume` | sensor (diagnostic) | Level the projector reports. |
| `Lamp Hours` | sensor (diagnostic) | |
| `Error Status` | text sensor (diagnostic) | `OK`, or `Flags <byte>:<value> …` for any flag byte that isn't at its normal value. What each flag means isn't known. |

Read replies are `05 14 00 <len> 00 00 00 <value, little-endian> <checksum>` and are `<len> + 6` bytes long. They do not say which question they answer, so the config asks one question at a time (`poll_all`, every 10s, 400ms apart), notes it in the `pending_query` global, and files each reply under it. Replies are read with the `uart:` debugger (`dummy_receiver`), because they are raw bytes, not newline-terminated lines; a reply with a bad checksum is ignored. A read the projector can't answer yet (for instance during warm-up) gets `00 14 00 00 00 14` and is skipped. Settings (source, lamp mode, blank, mute, volume) are only asked while the projector is on. The ESP32's 3.3V TTL pins (TX 22, RX 23) go through an RS-232 level shifter to the projector, and the projector's RS-232 port stays live in standby.

All three template switches (`Power`, `Blank`, `Mute`) set `restore_mode: DISABLED`. ESPHome's default, `ALWAYS_OFF`, runs the switch's off action at boot, which turned the projector off whenever the ESP32 restarted.

Confirmed on the hardware (device log): power, source (HDMI = 3), lamp mode (Normal = 0), blank, mute, volume (`Volume Up` and `Volume Down` change the value reported, which stopped at 0 and 3 in testing), and lamp hours (`05 14 00 06 00 00 00 B3 02 00 00 CF` = 691 hours, little-endian). `Error Status` reads the 32-byte flag block (ViewSonic's protocol describes it as 1-byte items from byte 7, with 2-byte items at the end, but the item list wasn't reachable). Byte 23 reads `02` in every state seen (standby, warm-up, on, every source and lamp mode), so the config treats `02` there as normal and reports anything else; a change is also logged as `Error flags changed`. Setting `Source` (VGA `00`, VGA 2 `08`, Composite `05`, HDMI `03`) and `Lamp Mode` (Normal `00`, Eco `01`, Dynamic Eco `02`, SuperEco `03`) from Home Assistant is confirmed too: each write was followed by a read returning the same value. A button press during a poll queues its questions behind it (`ask` is a queued script), so replies are never filed under the wrong question.

### Authoring a new device

For a new device config, set these substitutions and import whichever packages the device needs:

```yaml
substitutions:
  secret_api_key: !secret api_key
  secret_ota_password: !secret ota_password
  secret_wifi_ssid: !secret wifi_ssid
  secret_wifi_password: !secret wifi_password
  secret_wifi_domain: !secret wifi_domain
  name: "device-some-name"
  friendly_name: "Human Readable Name"
  comment: "What this device does"
  area: "Living Room"
  board: "nodemcu-32s"

packages:
  esphome: !include packages/esphome.yaml
  logger: !include packages/logger.yaml
  api: !include packages/api.yaml
  ota: !include packages/ota.yaml
  wifi: !include packages/wifi.yaml
```

Packages cannot see Ansible substitutions directly. They can see only `!secret`, which is why `secrets.yaml` exists as the bridge between vaulted Ansible variables and ESPHome's own config format.

## Secrets

`templates/esphome/secrets.yaml` is templated from Ansible Vault variables and mounted alongside the device configs. ESPHome packages can reference only `!secret`, not Ansible substitutions directly:

| Secret | Vault variable |
|---|---|
| `wifi_ssid` | 1Password `Hardware - Home WiFi` › `ssid 2.4ghz` (`group_vars/infra/vault_home_wifi.yaml`) — the 2.4GHz-only SSID, since these are all ESP32/ESP8266 boards |
| `wifi_password` | 1Password `Hardware - Home WiFi` › `password` (same file, shared with the main home network) |
| `api_key` | 1Password `App - ESPHome` › `api key` |
| `ota_password` | 1Password `App - ESPHome` › `ota password` |
| `ap_password` | 1Password `App - ESPHome` › `ap password` |
| `wifi_domain` | `composition_esphome_wifi_domain` default. Not a secret, a legacy internal search domain, also referenced in `host_vars/router-4gb-bertha/core.yaml`. |

## Static assets

Every deployed file is an Ansible template (`ansible.builtin.template`), except the two `.ttf` fonts, which use plain `ansible.builtin.copy`. Ansible's `template` module decodes files as UTF-8 and runs them through Jinja2. This is fine for the YAML files here, because none contain `{{`/`{%`, but it is unsafe for binary content, and upstream Ansible deprecated this use and will remove it in ansible-core 2.23.

- `fonts/pixelmix.ttf` and `fonts/pixelmix_bold.ttf` — used by the LED matrix display on `device-display-charlie-work`

## Ports

Host networking — dashboard listens on `6052`.

## Volumes

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/esphome` | ESPHome device configs, secrets, packages, fonts, includes |
| `/etc/localtime` | Timezone (read-only) |

## Deploy

Runs on homebrain.

```bash
ansible-playbook playbooks/hosts/minipc-8gb-homebrain/core.yaml --tags composition -e target_composition=esphome
```

## Updating the bootloader (optional)

The projector controller logs `Bootloader too old for OTA rollback and SRAM1 as IRAM (+40KB). Flash via USB once to update the bootloader`. Wireless updates work without it. A USB flash of the full (factory) image installs the newer bootloader, which adds OTA rollback: a firmware that fails to boot is replaced by the previous one, instead of leaving the board stuck behind the projector. In the ESPHome dashboard choose **Install** → **Plug into this computer** (or **Manual download** and flash `firmware.factory.bin`). The ESP32 must go through USB once; it can't be done over the air.
