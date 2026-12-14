# WatchYourLAN

[WatchYourLAN](https://github.com/aceberg/WatchYourLAN) passively discovers devices on the LAN by sniffing ARP traffic and keeps a web dashboard of them: names, IP and MAC addresses, vendors and last-seen times. The container runs in host network mode, listening on the host's primary interface (`watchyourlan_interface`).

## Access

`https://lan.{{ domainname_infra }}`. The compose file publishes no port and defines no Traefik router: the container is on the host network, so it is routed by the reverseproxy `watchyourlan` file provider, which points at the host's LAN IPv4, port 8840.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `watchyourlan_interface` | `{{ host_primary_interface }}` | Interfaces to sniff (`IFACES`) |

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/wyl` | SQLite database (mounted at `/data/WatchYourLAN`) |

## Deploy

Runs on homebrain.

```bash
ansible-playbook playbooks/hosts/minipc-8gb-homebrain/core.yaml --tags composition -e target_composition=watchyourlan
```

## DNS

Registers subdomain: `lan`
