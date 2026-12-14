# System Security

Hardens Ubuntu server security by configuring unattended-upgrades, SSH, sudo access, and fail2ban in a single role.

The role is applied by `bootstrap-ubuntu-server` (with `bootstrap_ubuntu_fail2ban_enabled` passed through to `security_fail2ban_enabled`) and by `bootstrap-ubuntu-vagrant-wrapper` (fail2ban off). It is intentionally opinionated. By default, it disables password authentication and root login. It also schedules automatic reboots at 03:00 for security updates.

## Key Variables

| Variable | Default | Description |
|---|---|---|
| `security_autoupdate_additional_origins` | (Docker, Tailscale, HashiCorp, etc.) | Third-party apt origins to include in auto-updates |
| `security_autoupdate_blacklist` | `[]` | Packages unattended-upgrades must not touch |
| `security_autoupdate_reboot` | `true` | Allow unattended-upgrades to reboot the host |
| `security_autoupdate_reboot_time` | `03:00` | Time to reboot after applying updates |
| `security_autoupdate_mail_to` | `unattended@<domain>` | Address to email on upgrade errors |
| `security_sudoers_passwordless` | `["{{ vault_server_username }}"]` | Users granted passwordless sudo |
| `security_sudoers_passworded` | `[]` | Users granted passworded sudo |
| `security_sudo_mail_badpass` | `false` | Keep Ubuntu's stock mail-on-failed-sudo (`true`) or drop it via a sudoers drop-in (default) |
| `security_ssh_port` | `22` | SSH listen port |
| `security_ssh_password_authentication` | `false` | Allow SSH password auth |
| `security_ssh_permit_root_login` | `false` | Allow root SSH login |
| `security_ssh_allowed_users` | `[]` | Restrict SSH to specific users (empty = no restriction) |
| `security_ssh_allowed_groups` | `[]` | Restrict SSH to specific groups (empty = no restriction) |
| `security_fail2ban_enabled` | `true` | Enable fail2ban (the bootstrap roles turn it off by default) |
| `security_fail2ban_bantime` | `1h` | Ban duration, incrementing up to `security_fail2ban_bantime_maxtime` (`1w`) for repeat offenders |
| `security_fail2ban_ignoreip` | loopback + `100.64.0.0/10` | Addresses never banned: localhost and the Tailscale CGNAT range |
| `security_fail2ban_custom_configuration_template` | `jail.local.j2` | Jinja2 template for the fail2ban jail config |

## Design Notes

- The `50unattended-upgrades` template is Ubuntu Pro-aware. If the host is attached to Ubuntu Pro (detected at runtime via `pro status`), the role adds ESM origins to the allowed origins list automatically. If you want ESM updates, run `system-ubuntupro` before this role.
- Passworded sudo is guarded: when `security_sudoers_passworded` is non-empty, the role compares `ansible_become_password` against the account's shadow hash and aborts the play on a mismatch. A wrong password there would otherwise silently remove the last remote path to root.
- The role removes a legacy file, `/etc/apt/apt.conf.d/90-ansible-unattended-upgrades`, to clean up after an older role-naming convention.
- The role validates SSH configuration changes with `sshd -T` before it applies them. A handler then restarts the SSH daemon.
- The role validates sudo entries with `visudo -cf` before it writes them.
- Ubuntu's stock sudoers mails root on every failed or non-interactive sudo; through nullmailer that leaves the host. By default the role drops in `Defaults !mail_badpass` to stop it (failed attempts stay in the journal and auth.log). Set `security_sudo_mail_badpass: true` per host to keep the stock behaviour.
- fail2ban is off by default through the bootstrap roles: hosts reachable only over Tailscale see no brute-force traffic, so the jail is pure overhead there. Turn it on per host for anything with SSH exposed to the internet. The jail bans after 5 failures in 10 minutes, with escalating bans up to a week.

## Deploy

Applied through the bootstrap roles rather than directly:

```bash
ansible-playbook playbooks/groups/ubuntu/bootstrap.yaml
```
