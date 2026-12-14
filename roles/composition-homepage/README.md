# Homepage

[Homepage](https://gethomepage.dev) is a self-hosted dashboard. It gives a customizable start page with service widgets, bookmarks, and Docker container status. It is the primary entry point to the home infrastructure, at `https://home.{{ domainname_infra }}` — and also serves the apex and `www` hostnames, which the Traefik rule and `HOMEPAGE_ALLOWED_HOSTS` both cover.

The role templates all Homepage configuration files (`services.yaml`, `bookmarks.yaml`, `settings.yaml`, `widgets.yaml`, `docker.yaml`, `kubernetes.yaml`, `custom.css`, `custom.js`) directly into the container's config directory. The role downloads background images from Unsplash at deploy time. `kubernetes.yaml` is an empty placeholder; there is no cluster to show.

Homepage shows live container status from three Docker backends (`docker.yaml`): the local socket (storage), the home-automation host's remote Docker API (homebrain, TCP 2375 — the reason its `docker_port_open` is true), and a second remote API labelled `mqtt-docker` for the MQTT broker tile.

## Ports

Internal port `3000`, bound to `127.0.0.1:3648` on the host. Exposed via Traefik at `home.{{ domainname_infra }}`.

## Volumes

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/homepage` | All YAML/CSS/JS config files |
| `{{ composition_config }}/images` | Background images (`mountains.jpg`, `meteor.jpg`) |
| `/var/run/docker.sock` | Local Docker socket for container status widgets |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=homepage
```

## DNS

Registers subdomain: `home`
