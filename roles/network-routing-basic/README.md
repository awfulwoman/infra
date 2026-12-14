# network-routing-basic

Turns a dual-NIC Ubuntu host into the LAN's NAT router. It enables IPv4
forwarding, masquerades LAN traffic out of the WAN interface, and allows
LAN to WAN forwarding with established return traffic. Optional firewall
hardening switches INPUT and FORWARD to default-DROP, with an allow-list
for LAN and Tailscale management only. Today this role runs on bertha,
the home router.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `wan_iface` | *(empty)* | WAN (internet-facing) NIC. No sensible default exists; each host must set it in `host_vars`. An assert enforces this |
| `lan_iface` | *(empty)* | LAN (home-facing) NIC. Same as above, and must differ from `wan_iface` |
| `network_routing_firewall` | `false` | Default-DROP hardening of INPUT and FORWARD (see below) |
| `network_routing_input_tcp_ports` | `["22", "53"]` | TCP ports the router accepts on INPUT from the LAN when hardening is on |
| `network_routing_input_udp_ports` | `["53", "67"]` | UDP ports the router accepts on INPUT from the LAN when hardening is on |
| `network_routing_firewall_v6` | `false` | Same hardening for the IPv6 chains, as a separate switch |

## Decisions

- IPv6 forwarding is explicitly held off (`net.ipv6.conf.all.forwarding = 0`):
  bertha does not route IPv6, and the role states that instead of relying
  on the kernel default.
- Hardening adds every ACCEPT rule *before* the default-DROP policies, so
  existing sessions and the LAN management path are never cut mid-apply.
- The IPv6 ruleset is a separate flag from the IPv4 one, so the v4 rules
  can be trusted in production before v6 is turned on. ICMPv6 stays open —
  IPv6 needs it for neighbor discovery.
- SSH is only allowed from the LAN and Tailscale, never the WAN. The WAN
  cannot reach the router or initiate forwards at all.
- Hardening is off by default: a wrong rule locks out the only management
  path. Enable it per host once the WAN/LAN interface choices are confirmed,
  and deploy behind a dead-man's switch.
- Rules persist across reboots: `iptables-persistent` is installed, and a
  handler runs `netfilter-persistent save` whenever a rule changes.

## Deploy

```bash
ansible-playbook playbooks/hosts/router-4gb-bertha/core.yaml --tags network-routing-basic
```
