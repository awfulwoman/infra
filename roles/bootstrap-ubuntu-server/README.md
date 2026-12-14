# Bootstrap Ubuntu Server

This role does the full initial bootstrap of an Ubuntu server. It is the primary bootstrap role for all baremetal Ubuntu hosts. It installs core packages, configures the locale and timezone, sets the hostname, joins Tailscale, and wires up supporting roles for security, monitoring, and tooling.

## What it does

1. **Apt sources** — Removes Hetzner mirror stanzas from `/etc/apt/sources.list.d/ubuntu.sources` and configures deb822 repositories for the main, updates, backports and security suites (ports mirror on arm64).
2. **Packages** — Installs a standard set of apt packages (curl, git, tmux, vim, mosh, python3, direnv, zsh, and others) plus `bootstrap_ubuntu_apt_packages_extra`.
3. **Shell** — Sets bash as the default shell and hooks direnv into `.bashrc` for both `root` and the Ansible user.
4. **Locale and timezone** — Configures the locale (`config_system_locale`), language (`config_system_language`), and timezone (default: `Europe/Berlin`). It uses `localectl` and applies changes only when the current state differs.
5. **Hostname** — Sets the system hostname to `host_name_short` and makes sure that `127.0.1.1` resolves to `host_name` in `/etc/hosts`.
6. **PPAs** — Removes the old PPAs (`ansible/ansible`, `yt-dlp`, `m-grant-prg/utils`) from before the May 2026 Launchpad outage; no PPAs are added.
7. **Tailscale** — Checks the current connection state before it runs, so it does not re-authenticate an already-connected node. It generates an auth key through `network-tailscale-authkey` when needed. If `tailscale_exit_node: true` is set in host_vars, the role brings up the node with `--advertise-exit-node`. Afterwards `network-tailscale-address` pins the node's Tailscale IPv4 to the inventory value.
8. **Included roles** — `automation-key-updater`, `system-environment`, `system-ubuntupro`, `system-security` (fail2ban off by default), `system-motd`, `system-git`.

## Variables

| Variable | Default | Description |
|---|---|---|
| `bootstrap_ubuntu_timezone` | `Europe/Berlin` | System timezone |
| `bootstrap_ubuntu_apt_packages` | *(see defaults)* | List of apt packages to install |
| `bootstrap_ubuntu_apt_packages_extra` | `[]` | Extra apt packages, appended per host |
| `bootstrap_ubuntu_fail2ban_enabled` | `false` | Passed to `system-security`; enable on hosts with SSH exposed to the internet |

Additional variables consumed from inventory:

| Variable | Description |
|---|---|
| `host_name` / `host_name_short` | System hostname and the `/etc/hosts` entry on `127.0.1.1` |
| `config_system_locale` | Locale string (e.g. `en_GB.UTF-8`) |
| `config_system_language` | Language string (e.g. `en_GB:en`) |
| `tailscale_exit_node` | If `true`, advertises this node as a Tailscale exit node |

## Deploy

```bash
ansible-playbook playbooks/groups/infra/bootstrap.yaml --tags bootstrap-ubuntu-server
```
