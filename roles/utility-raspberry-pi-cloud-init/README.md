# Raspberry Pi cloud-init

Prepares a fresh Raspberry Pi SD card so the Pi comes up configured on first boot. The role writes a cloud-init `user-data` file to the mounted `system-boot` volume of a flashed card: it sets the hostname and timezone, creates the standard admin user with passwordless sudo, and installs that user's SSH keys. It runs locally on malcolm (`connection: local`), against the card inserted in the Mac.

Only `user-data` is written; the Ubuntu Pi preinstalled image ships the remaining cloud-init files on the boot volume.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `rpi_cloud_init_mount_path` | `/Volumes/system-boot` | Mount point of the card's boot volume. The role asserts it exists, and fails with a hint if not |
| `rpi_cloud_init_hostname` | `raspberry-pi-000` | Hostname set on first boot |
| `rpi_cloud_init_timezone` | `Europe/Berlin` | Timezone set on first boot |
| `rpi_cloud_init_username` | `{{ vault_server_username }}` | Admin user to create (Ansible Vault, in the role's `vars/`) |
| `rpi_cloud_init_groups` | `users, adm, sudo, gpio, i2c, …` | Groups for the created user, including the Pi hardware groups |
| `rpi_cloud_init_github_username` | `awfulwoman` | GitHub account the SSH keys are fetched from |
| `rpi_cloud_init_ssh_pwauth` | `false` | Whether SSH accepts password authentication |
| `rpi_cloud_init_package_update` / `…_upgrade` | `false` | Currently inert — the template renders these two lines commented out |

## Design Notes

- SSH keys are fetched from `https://github.com/{{ rpi_cloud_init_github_username }}.keys` and filtered to ed25519 types (`ssh-ed25519`, `sk-ssh-ed25519`); other key types are dropped.
- `user-data` embeds `vault_server_password` (Ansible Vault) as `plain_text_passwd`, so the user can log in on the console before SSH works.
- `enable_ssh: true` — the Pi Server image otherwise leaves SSH off.

## Download links

* [Ubuntu 26.04](https://cdimage.ubuntu.com/releases/26.04/release/ubuntu-26.04-preinstalled-server-arm64+raspi.img.xz)
* [Ubuntu 24.04.4](https://cdimage.ubuntu.com/releases/24.04/release/ubuntu-24.04.4-preinstalled-server-arm64+raspi.img.xz)

## Flashing the card

```bash
xzcat ubuntu-26.04-preinstalled-server-arm64+raspi.img.xz | sudo dd of=/dev/rdisk4 bs=1m status=progress
```

## Running

Insert the flashed card, let macOS mount `system-boot`, and override the hostname per Pi:

```bash
ansible-playbook playbooks/utility/raspberry-pi-cloud-init.yaml \
  -e rpi_cloud_init_hostname=raspberry-pi4-2gb-deedee
```
