# Virtual Hetzner

Binds a Hetzner Cloud floating IP to a VM's primary network interface, with netplan. Hetzner floating IPs are not automatically configured on the OS level — the VM only knows about its primary IP from DHCP — so this role writes a second netplan config that adds the floating IP as an extra address. After a `netplan apply`, the VM answers on the floating IP too.

Today this role runs on `vps-hetzner-public01`, the internet-facing host
that serves the public site from its floating IP.

## Required Variables

| Variable | Description |
|---|---|
| `hetzner_floating_ip` | The floating IP address to bind (for example, `1.2.3.4`). Set in `inventory/group_vars/infra/core.yaml` |

## Design Notes

- The role writes `/etc/netplan/60-floating-ip.yaml`, with a high sort priority so it merges after whatever defines the primary interface (the image's cloud-init config, or `network-netplan`).
- The config uses the `networkd` renderer and applies a `/32` prefix to the floating IP, which is correct for Hetzner's single-host floating IPs.
- The interface name is hardcoded to `eth0` in the template — there is no variable for it. On a host whose NIC has another name, the config does nothing.
- A handler runs `netplan apply` on change.
- This role pairs with `infra-public-resources`, the Terraform role that provisions the floating IP (`hcloud_floating_ip`) and assigns it to the server.
