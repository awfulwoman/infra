# network-netplan

Configures a host's network interfaces with netplan, rendered by systemd-networkd. The role builds the primary interface configuration automatically from the flat host-identity variables (`host_ipv4`, `host_primary_interface`, `host_ipv4_subnet`), deep-merges any `network_netplan_config` override over it, and writes a single file: `/etc/netplan/50-primary-interface.yaml`. A handler applies it on change.

The role also clears competing netplan sources: it disables cloud-init's network configuration, removes `/etc/netplan/50-cloud-init.yaml` and the Ubuntu installer's `/etc/netplan/00-installer-config.yaml`, and stops and disables NetworkManager when present. Netplan merges every file in `/etc/netplan`, so a stale installer file silently combines with — and can override — this role's config.

## Modes

The primary interface is configured when `host_ipv4` is set — the normal case in this inventory. `network_netplan_mode` picks how:

- **Static** (the default when `host_ipv4` is set): the interface gets `host_ipv4/host_ipv4_subnet`, a default route via `network_netplan_gateway`, and `network_netplan_nameservers`.
- **DHCP** (explicit `network_netplan_mode: dhcp`): the interface gets `dhcp4: true` plus `network_netplan_nameservers`. The default route comes from the upstream DHCP server, not from `network_netplan_gateway`. Used where a static default route would be wrong — for example bertha's WAN, where the gateway would point at bertha itself.

Without `host_ipv4`, the role fails unless `network_netplan_config` provides the whole interface configuration.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `network_netplan_config` | `{}` | Sparse override in netplan-native format, deep-merged over the auto-generated config |
| `network_netplan_renderer` | `networkd` | Netplan renderer |
| `network_netplan_gateway` | `192.168.1.1` | Default-route gateway for static mode |
| `network_netplan_nameservers` | `[192.168.1.1]` | DNS resolvers, written in both modes |
| `network_netplan_mode` | auto | `static` when `host_ipv4` is set, else `dhcp`; override to pin it |
| `host_ipv4_extra` | `[]` | Extra static CIDRs on the primary interface, in both modes |

## Design Notes

### Why `host_ipv4` is not inside `network_netplan_config`

`host_ipv4` is a host-identity variable, not a networking configuration
variable. Other roles use it too, for example `infra-named` for DNS A and
PTR records, and these roles iterate `hostvars` across all hosts. If this
variable were buried inside a role-specific dict, it would break those
consumers and make the inventory harder to read.

### How the config is built

A `set_fact` task builds a netplan-native dict from the flat host variables.
It then deep-merges `network_netplan_config` (from host_vars) over the top,
through `combine(recursive=true)`. The template only writes out the result;
it contains no logic.

This approach is necessary because Ansible YAML files cannot use variable
expressions as dict keys. As a result, the role must assemble the
interface-name-keyed structure that netplan requires at task execution time.

### Merge semantics of `network_netplan_config`

`combine(recursive=true)` merges nested dicts key by key and replaces
scalars and lists. Under `ethernets`, that means: an interface key that
exists in `network_netplan_config` replaces the auto-generated entry of the
same name, and additional interface keys add interfaces. An interface
defined under a *different* name than `host_primary_interface` therefore
does not remove the auto-generated entry — both end up in the file. Hosts
that fully own their interfaces (such as bertha, the multi-NIC router)
either keep `host_primary_interface` on an interface the config also defines,
or override every relevant key.

```yaml
# bertha: WAN stays DHCP (default route from upstream), LAN is static
network_netplan_config:
  ethernets:
    enp2s0:
      dhcp4: true
    enp1s0f0:
      addresses: [192.168.1.1/24]
      nameservers:
        addresses: [192.168.1.1]
```
