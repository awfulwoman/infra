# system-pikvm

Configures the PiKVM device: joins it to Tailscale, wires its KVMD override
to the TESMART 8-port HDMI switch, authorizes the fleet's SSH keys, and runs
`pikvm-update`.

PiKVM OS runs read-only by default, so the role flips the filesystem to `rw`
at the start and back to `ro` at the end; a `pikvm-update` reboot handles its
own read-only state. The setup is rough and not polished, but it works. It
keeps this configuration in the repo instead of relying on memory or SD
cards, which can both fail.

## What it does

- Deploys `/etc/kvmd/override.yaml`: a GPIO driver for the TESMART 8-port
  HDMI switch (`unmanaged-kvm-tesmart-8port` in
  `inventory/hosts-unmanaged.yaml`), with an LED and a power switch per port
  and a view mapping ports to hosts.
- Adds the fleet's ed25519 keys from `github.com/awfulwoman.keys` to
  `~/.ssh/authorized_keys`, and sets sshd to public key auth only with
  `PermitRootLogin prohibit-password`.
- Installs the `tailscale-pikvm` package, joins the tailnet with an auth key
  from `network-tailscale-authkey`, then pins the Tailscale IPv4 to the
  inventory value via `network-tailscale-address`.
- Runs `pikvm-update --no-reboot`, rebooting when it reports one is needed
  (exit code 100).

## Deploy

```bash
ansible-playbook playbooks/hosts/raspberry-pi4-2gb-pikvm/core.yaml --tags system-pikvm
```
