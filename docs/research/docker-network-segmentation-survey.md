# Docker network segmentation survey

**Date:** 2026-12-03
**Status:** Survey only. Nothing in this document has been implemented.
**Goal:** Produce an actionable inventory of how Docker networking is used across the fleet, so that the shared per-host Docker network can be reduced to only services that genuinely belong together, with everything else talking through Traefik over TLS.

---

## TL;DR

- Every Docker host runs **one shared user-defined bridge, `guineanet`**, and every container is attached to it. No composition template or surveyed host defines an `internal: true` network.
- Live survey: **6 hosts, 117 containers, 111 on `guineanet`**, 4 on the host network and 2 sharing another container's network namespace.
- The flat network is not theoretical: from the `opencode` container on camina (an unrelated application container), we resolved and reached `semaphore`, `wikijs`, `op-connect-api`, `agentmemory`, `openwebrx`, and opened a TCP connection to `wikijs_db:5432` (Postgres) without any credentials or special access.
- The Docker daemon API is exposed on **`tcp://0.0.0.0:2375`**, with **no authentication**, and is reachable from the LAN on at least 6 hosts. From inside a `guineanet` container on camina, `http://172.18.0.1:2375/version` returns `200`; the same daemon configuration is deployed fleet-wide, so **any compromised container can control its host's Docker daemon** on hosts where the bridge gateway is not firewalled off.
- Several compositions already have multiple containers but keep every one of them on `guineanet`, including Postgres, Redis/Valkey, MariaDB, Meilisearch, Tika, Gotenberg and browser containers.
- The shared network also causes **DNS alias collisions**: on storage, `redis` resolves to three different containers (immich, logtide, searxng), and `backend`/`frontend` each resolve to two (logtide and memorybank). SearXNG is configured as `redis://redis:6379/0`, so it can hit the wrong Redis.
- There are several **direct container-name dependencies across compositions** (open-webui → hermes-jarvis, mcp-searxng → searxng, gateway → mail-archive-server, translation-connector → paperless, awfulwoman → webmention-server) that will need converting to Traefik/TLS before the shared network can be shrunk.
- Two implementation prerequisites are easy to miss:
  1. Traefik has **no `providers.docker.network`** set, so a dual-homed service may be routed to its internal-network IP and break. This must be set before any service joins a second network.
  2. Docker's default address pool only provides ~15 `/16` networks. A per-composition scheme needs **`default-address-pools`** in `daemon.json`; storage alone declares 44 compositions (43 active).

The recommended target is a **hub-and-spoke model with Traefik as the only shared member**: one egress-capable network per composition/trust group, one `internal: true` network per composition for data stores, and cross-composition traffic via `https://<service>.<domain>`. Section 5 describes an incremental variant if a full split is too much at once.

---

## 1. Method and coverage

The survey used two independent sources.

### 1.1 Ansible configuration

- `inventory/host_vars/*/core.yaml` — each host's `compositions:` list.
- `roles/composition-*/templates/docker-compose.yaml.j2` — services, networks, ports, labels, `depends_on`, `network_mode`, `privileged`, and volume mounts.
- `roles/composition-common/tasks/main.yaml` and `inventory/group_vars/infra/core.yaml` — network creation and the `default_docker_network` variable.
- `roles/composition-reverseproxy/templates/traefik-config.yaml.j2` — Traefik provider configuration.
- `roles/composition-reverseproxy/templates/providers/*` — file-provider routes.
- `roles/system-docker/templates/daemon.json` — Docker daemon listeners.

### 1.2 Live Docker API

The Docker API on port 2375 was queried read-only (`/info`, `/containers/json`, `/containers/{id}/json`, `/networks`, `/networks/{id}`). No writes, execs, or container changes were made.

Live coverage:

| Host | Address used | Containers | Networks |
|---|---|---:|---:|
| `minipc-8gb-camina` | `192.168.1.23:2375` | 12 | 4 |
| `minipc-8gb-agatha` | `192.168.1.176:2375` | 5 | 4 |
| `minipc-8gb-homebrain` | `192.168.1.130:2375` | 16 | 4 |
| `server-64gb-storage` | `192.168.1.116:2375` | 78 | 6 |
| `server-8gb-backups` | `192.168.1.118:2375` | 3 | 4 |
| `raspberry-pi4-2gb-deedee` | `192.168.1.2:2375` | 3 | 4 |
| **Total** | | **117** | |

The survey ran from the `opencode` container on camina (`172.18.0.13`, image `ghcr.io/awfulwoman/opencode-server:0.1.2`), which is itself a member of camina's `guineanet`.

### 1.3 Not surveyed live

| Host | Reason | Config coverage |
|---|---|---|
| `vps-hetzner-public01` | Docker API not reachable on `188.245.37.81:2375` | Yes — 8 compositions in config |
| `apple-macmini-m4-16gb-malcolm` | Runs native macOS services, no Docker inventory | Native ports 4100–4102, 8765, 11434 from config |
| `router-4gb-bertha` | No Docker compositions | — |
| `raspberry-pi4-2gb-pikvm` | No Docker compositions | — |
| `vm-8gb-noble` / `vm-8gb-resolute` | Docker API not reachable; libvirt guests | `zfs-api` only |
| `raspberry-pi4-4gb-randolph` / `raspberry-pi4-8gb-norman` | Powered off / decommissioned | Stale host_vars remain |

The VPS is the biggest gap: it is the only host with public internet exposure and it runs `awfulwoman`, `micropub-server`, `webmention-server` and `gotosocial`. Its composition list and templates were read, but live aliases/ports were not.

---

## 2. Current state

### 2.1 The one-network pattern

`composition-common` creates a single external bridge per host:

```yaml
# roles/composition-common/tasks/main.yaml
- name: Create shared Docker bridge network
  community.docker.docker_network:
    name: "{{ default_docker_network }}"
    state: present
```

`default_docker_network` is `guineanet` in `inventory/group_vars/infra/core.yaml` (and `inventory/group_vars/vagrant/core.yaml`).

Every composition template then attaches every service explicitly:

```yaml
    networks:
      - "{{ default_docker_network }}"

networks:
  "{{ default_docker_network }}":
    external: true
```

Consequences:

- All containers on a host share one L2 segment and one embedded DNS zone.
- Every service name and container name on that host is resolvable by every other container.
- Docker's default inter-container communication is enabled (no `enable_icc=false`).
- No container is on a network marked `internal: true`, so there is no "database network" or "backend network" anywhere.

### 2.2 Live network facts

All six surveyed hosts expose exactly the same shape: `bridge`, `host`, `none`, and `guineanet`.

| Host | `guineanet` subnet | `internal` | Options | Notes |
|---|---|---|---|---|
| `minipc-8gb-camina` | `172.18.0.0/16` | false | `{}` | 12 members |
| `minipc-8gb-agatha` | `172.18.0.0/16` | false | `{}` | 5 members |
| `minipc-8gb-homebrain` | `172.19.0.0/16` | false | `{}` | 12 bridge members + 4 host-network |
| `server-64gb-storage` | `172.18.0.0/16` | false | `{}` | 76 members + 2 netns |
| `server-8gb-backups` | `172.18.0.0/16` | false | `{}` | 3 members |
| `raspberry-pi4-2gb-deedee` | `172.18.0.0/16` | false | `{}` | 3 members |

Storage additionally has two **dangling, empty bridge networks** left behind by a compose run:

- `tmpmaaszriysz_default` — `172.20.0.0/16`
- `tmpa2ndn7qcbv_default` — `172.19.0.0/16`

They have zero members and are not referenced by any composition.

### 2.3 Container classes

| Class | Count | Hosts | Notes |
|---|---:|---|---|
| On `guineanet` | 111 | all six | Fully mutually reachable by name and IP |
| On the host network | 4 | homebrain | `homeassistant`, `esphome`, `matter`, `watchyourlan` |
| Sharing another container's netns | 2 | storage | `qbittorrent`, `transmission` (`network_mode: service:gluetun`) |

The four host-network containers are not protected by Docker networking at all. They can reach any host-published port, including the Docker API, and any container can reach them through the host's LAN address.

### 2.4 Per-host composition map

Service names below are the live Compose service names. "Edge" means the service is currently a Traefik target and/or publishes a port that something outside its composition consumes. "Internal" means it is a database, cache, worker or sidecar that should not be reachable by unrelated containers.

#### `minipc-8gb-camina` — 10 compositions, 12 containers

| Composition | Services | Current exposure | Proposed split |
|---|---|---|---|
| `zfs-api` | `zfs-api` | Traefik, privileged | Edge |
| `1password-connect` | `op-connect-api`, `op-connect-sync` | API via Traefik; sync internal | API edge; sync private-egress |
| `semaphore` | `semaphore` | Traefik | Edge |
| `syncthing` | `syncthing` | Traefik + sync ports | Edge |
| `wikijs` | `wikijs`, `wikijs-db` | UI via Traefik; DB internal | UI edge; DB internal |
| `agentmemory` | `agentmemory` | Traefik | Edge |
| `ollama-pricing` | `ollama-pricing` | Traefik | Edge |
| `openwebrx` | `openwebrx` | Traefik | Edge |
| `opencode` | `opencode` | Tailnet/localhost port, no Traefik | Management |
| `reverseproxy` | `reverseproxy` (traefik) | Edge by definition | Edge |

#### `minipc-8gb-agatha` — 5 compositions, 5 containers

| Composition | Services | Current exposure | Proposed split |
|---|---|---|---|
| `hermes-jarvis` | `hermes` | Traefik (`hermes-jarvis`, `hermes-jarvis-api`) | Edge |
| `hermes-nabu` | `hermes` | Traefik (`hermes-nabu`, `hermes-nabu-api`) | Edge |
| `open-webui` | `open-webui` | Traefik | Edge |
| `syncthing` | `syncthing` | Traefik + sync ports | Edge |
| `reverseproxy` | `reverseproxy` (traefik) | Edge by definition | Edge |

All five are single-service or one-container compositions, so there is no internal tier to split on this host. The only win is removing the **direct container-name link** `open-webui → http://hermes-jarvis:8642/v1` (see 4.2).

#### `minipc-8gb-homebrain` — 14 compositions, 16 containers

| Composition | Services | Current exposure | Proposed split |
|---|---|---|---|
| `mqtt` | `mosquitto` | Published `0.0.0.0:1883`, Traefik label | Edge for now; dedicated MQTT network + auth/TLS later |
| `homeassistant` | `homeassistant` | Host network | Host-network exception |
| `homeassistant-personal` | `homeassistant-personal` | Traefik | Edge |
| `esphome` | `esphome` | Host network, privileged | Host-network exception |
| `matter` | `matter` | Host network | Host-network exception |
| `watchyourlan` | `watchyourlan` | Host network | Host-network exception |
| `zigbee2mqtt` | `zigbee2mqtt` | Traefik, privileged | Edge + MQTT network |
| `owntracks` | `recorder`, `frontend` | Both Traefik; frontend → recorder by name | Edge; recorder/frontend share internal link |
| `zfs-api` | `zfs-api` | Traefik, privileged | Edge |
| `logtide-agent` | `agent` | None (egress to Logtide over HTTPS) | Management/egress |
| `ha-mcp` | `ha-mcp` | Traefik | Edge |
| `wyoming-openai` | `wyoming-openai-en`, `wyoming-openai-de` | Published `0.0.0.0:10300–10301` | Edge (voice endpoints) |
| `container-management` | `watchtower` | None; mounts Docker socket | Management |
| `reverseproxy` | `reverseproxy` (traefik) | Edge by definition | Edge |

#### `server-64gb-storage` — 44 compositions, 78 containers

This is the host that matters most: 76 containers on `guineanet`, including every database and cache in the fleet.

| Composition | Services | Current exposure | Proposed split |
|---|---|---|---|
| `zfs-api` | `zfs-api` | Traefik, privileged | Edge |
| `scrutiny` | `scrutiny` | Traefik | Edge |
| `victoriametrics` | `victoriametrics` | Traefik + published `8428` | Edge |
| `loki` | *(declared `state: absent`)* | — | Retired |
| `logtide` | `backend`, `frontend`, `fluent-bit`, `postgres`, `redis`, `worker` | UI/API via Traefik; syslog `514` published | Backend/frontend/fluent-bit edge; postgres/redis internal; worker internal + egress |
| `logtide-agent` | `agent` | None (egress HTTPS) | Management/egress |
| `reverseproxy` | `reverseproxy` (traefik) | Edge by definition | Edge |
| `container-management` | `watchtower` | None; Docker socket | Management |
| `github2karakeep` | `github2karakeep` | None (egress) | Management/egress |
| `finances` | `firefly_iii_core`, `firefly_iii_db`, `firefly_iii_cron`, `firefly_iii_importer` | Core + importer via Traefik | Core/importer edge; DB/cron internal |
| `gitea` | `gitea` | Traefik + published `222` | Edge |
| `gitea-runners` | `runner01` | Published `8999`; privileged + Docker socket | Management |
| `jellyfin` | `jellyfin` | Traefik + published `8096` | Edge |
| `immich` | `immich-server`, `database`, `redis`, `immich-machine-learning` | Server via Traefik | Server edge; DB/Redis internal; ML private-egress |
| `llm-inference-calculator` | `llm-inference-calculator` | Traefik | Edge |
| `phanpy` | `phanpy` | Traefik | Edge |
| `audiobookshelf` | `audiobookshelf` | Traefik + published `13378` | Edge |
| `downloads` | `gluetun`, `prowlarr`, `radarr`, `sonarr`, `lidarr`, `bazarr`, `jellyseerr`, `shelfarr`, `librofm-downloader`, `qbittorrent`, `transmission` | Multiple Traefik routes + published ports; qbt/transmission share gluetun's netns | All arr apps edge + `downloads` private-egress; gluetun on `downloads`; qbt/transmission stay netns |
| `syncthing` | `syncthing` | Traefik + sync ports | Edge |
| `karakeep` | `karakeep`, `meilisearch`, `chrome` | App via Traefik | App edge; Meilisearch internal; Chrome private-egress |
| `matrix` | `matrix` | Traefik | Edge |
| `freshrss` | `freshrss` | Traefik | Edge |
| `tubesync` | `tubesync` | Traefik | Edge |
| `podderton` | `generator`, `subscriber` | Generator via Traefik | Generator edge; subscriber private-egress |
| `homepage` | `homepage` | Traefik + Docker socket + remote Docker API | Management |
| `piper` | `piper` | Traefik + published `10200` | Edge |
| `libretranslate` | `libretranslate` | Traefik | Edge |
| `translation-server` | `translation-server`, `translation-connector` | Server via Traefik | Server edge; connector private-egress (calls paperless through Traefik) |
| `n8n` | `n8n`, `n8n-db` | n8n via Traefik | n8n edge; DB internal |
| `memorybank` | `frontend`, `backend` | Frontend via Traefik | Frontend edge; backend internal |
| `mail-archive-server` | `mail-archive-server` | No Traefik route; consumed by `gateway` by name | Private + shared link, or add Traefik route |
| `gateway` | `gateway` | Traefik | Edge |
| `paperless-ngx` | `webserver`, `db`, `broker`, `gotenberg`, `tika` | Webserver via Traefik | Webserver edge; db/broker/gotenberg/tika internal |
| `vikunja` | `vikunja`, `vikunja-db` | UI via Traefik | UI edge; DB internal |
| `authentik` | `authentik`, `authentik-worker`, `authentik-db` | Server via Traefik | Server edge; DB internal; worker private-egress + internal |
| `gatus` | `gatus` | Traefik | Edge |
| `mcp-kagisearch` | `mcp-kagisearch` | Traefik | Edge |
| `mcp-openzim` | `openzim-mcp` | Traefik | Edge |
| `searxng` | `searxng`, `redis` | SearXNG via Traefik | SearXNG edge; Redis internal |
| `mcp-searxng` | `mcp-searxng` | Traefik | Edge |
| `mcp-weather` | `mcp-weather` | Traefik | Edge |
| `kiwix` | `kiwix` | Traefik | Edge |
| `guinea-pig-weights` | `guinea-pig-weights` | Traefik | Edge |
| `voicepacks` | `voicepacks` | Traefik | Edge |

#### `server-8gb-backups` — 3 compositions, 3 containers

| Composition | Services | Current exposure | Proposed split |
|---|---|---|---|
| `reverseproxy` | `reverseproxy` (traefik) | Edge by definition | Edge |
| `container-management` | `watchtower` | Docker socket | Management |
| `zfs-api` | `zfs-api` | Traefik, privileged | Edge |

#### `raspberry-pi4-2gb-deedee` — 3 compositions, 3 containers

Same as backups: `reverseproxy` (edge), `container-management` (management), `zfs-api` (edge).

#### `vps-hetzner-public01` — 8 compositions, config-only

| Composition | Services | Current exposure | Proposed split |
|---|---|---|---|
| `reverseproxy` | `reverseproxy` (traefik) | Edge by definition | Edge |
| `container-management` | `watchtower` | Docker socket | Management |
| `awfulwoman` | `awfulwoman` | Traefik (public names) | Edge |
| `micropub-server` | `micropub-server` | Traefik (public) | Edge |
| `webmention-server` | `webmention-server` | Traefik (public) | Edge |
| `gotosocial` | `gotosocial` | Traefik + published `8085` | Edge |
| `zfs-api` | `zfs-api` | Traefik, privileged | Edge |
| `logtide-agent` | `agent` | None (egress HTTPS) | Management/egress |

The public names are the exception to the "internal wildcard" model: this host carries `reverseproxy_extra_cert_dirs` and the public site certificates.

#### VMs

`vm-8gb-noble` and `vm-8gb-resolute` each declare `zfs-api` only. They are libvirt guests; their Docker networks were not surveyed. If they follow the pattern, each has a `guineanet` with one member.

---

## 3. Findings

Severity is about impact if a container, not the host, is compromised. Host root is a separate, larger problem.

### F1 — One flat network per host, no internal networks (Critical)

**Evidence:** 111 of 117 live containers are on `guineanet`; 70 of the 71 composition templates attach every service to `default_docker_network` (the exception is `composition-matter`, which runs on the host network); no network has `Internal: true`.

**Impact:** A compromise of any single container — a wiki, a photo app, an MCP server, a download client, an RSS reader — gives network reachability to every other container on the host, including all databases. The segmentation between "public web app" and "database" does not exist today.

**Proof from this survey:** from the `opencode` container on camina:

```
wikijs_db    172.18.0.5
semaphore    172.18.0.10
traefik      172.18.0.11
op-connect-api 172.18.0.3
agentmemory  172.18.0.9
openwebrx    172.18.0.12

semaphore:200  wikijs:200  op-connect:200
postgres reachable from unrelated container   # TCP connect to wikijs_db:5432
```

No credentials were used. This is ordinary same-network reachability.

### F2 — Unauthenticated Docker API on `0.0.0.0:2375` (Critical)

**Evidence:**

- `roles/system-docker/templates/daemon.json`: `"hosts": ["tcp://0.0.0.0:2375", "unix:///var/run/docker.sock"]`.
- `roles/system-docker/README.md` calls the TCP socket intentional for remote access over Tailscale; `docker_port_open` only controls a UFW application profile, and only `minipc-8gb-homebrain` sets it. The README's "Tailscale only" model does not match the daemon binding (`0.0.0.0`) or the observed LAN reachability.
- Observed from this container: `http://192.168.1.23:2375/version`, `.176`, `.130`, `.116`, `.118`, `.2` all return `200` with no auth.
- Observed from inside a `guineanet` container: `http://172.18.0.1:2375/version` returns `200`.

**Impact:** Any process that can reach the host's bridge gateway — i.e. any container on `guineanet`, plus anything on the LAN — can create a privileged container, mount the host filesystem, and become root on the host. This completely defeats container isolation and is the single largest finding in this survey.

**Why it matters for this project:** Network segmentation without fixing this is cosmetic. A compromised container does not need to reach another container; it can ask the Docker daemon to give it the host.

### F3 — Data stores and caches are on the shared network (High)

**Evidence (live):**

| Host | Data-store containers on `guineanet` |
|---|---|
| storage | `paperless_db`, `paperless_redis`, `immich_postgres`, `immich_redis`, `authentik_db`, `logtide-postgres`, `logtide-redis`, `vikunja_db`, `n8n_db`, `firefly_iii_db`, `karakeep-meilisearch-1`, `searxng-redis` |
| camina | `wikijs_db` |
| homebrain | `mosquitto` (broker, published) |

**Impact:** Every one of these is reachable from every container on the host. Some have passwords; some do not (SearXNG Redis, and Mosquitto is explicitly anonymous). A compromised low-value container can attempt credential stuffing, exploit an unpatched database, or simply read/corrupt data.

**Note:** This survey did not authenticate to any data store. The finding is about reachability, not about whether a particular password is weak.

### F4 — DNS alias collisions on the shared network (High, active bug risk)

**Evidence:** On storage, the Compose service aliases are not unique:

| Alias | Containers |
|---|---|
| `redis` | `immich_redis`, `logtide-redis`, `searxng-redis` |
| `backend` | `logtide-backend`, `memorybank-backend` |
| `frontend` | `logtide-frontend`, `memorybank-frontend` |
| `hermes` (agatha) | `hermes-jarvis`, `hermes-nabu` |

`roles/composition-searxng/templates/settings.yml.j2:9` sets `url: redis://redis:6379/0`. Logtide's Redis requires a password; Immich's Valkey does not. SearXNG can therefore connect to the wrong Redis depending on DNS answer order, and will fail against Logtide's instance.

**Impact:** Intermittent, hard-to-diagnose application failures today; and a migration hazard, because fixing the network layout will change which container an alias resolves to. This is a strong argument for per-composition networks, where each alias is scoped.

### F5 — Management containers mount the Docker socket (High)

**Evidence (live + templates):**

| Host | Container | Exposure |
|---|---|---|
| all | `traefik` | `/var/run/docker.sock` (required for the provider) |
| storage | `authentik-worker` | Docker socket (outpost management) |
| storage, homebrain, backups, deedee, vps | `watchtower` | Docker socket |
| storage | `homepage` | Docker socket + remote `2375` |
| storage | `runner01` | Docker socket + `privileged: true` |

**Impact:** A socket mount is equivalent to host root. `runner01` is also privileged and runs untrusted CI jobs. These are accepted design decisions for their function, but they must be treated as a separate trust zone, not placed on the same network as application containers.

### F6 — Host-network containers bypass Docker isolation (High)

**Evidence:** `homeassistant`, `esphome`, `matter` and `watchyourlan` use `network_mode: host` on homebrain. `esphome` and `homeassistant` are also `privileged: true`.

**Impact:** These containers can reach every host-published port, including `2375`, and every LAN device. They are outside any Docker network policy. `homeassistant` also handles secrets for the whole home. They cannot be segmented with Docker networks; they need host firewall rules and, where possible, a move to macvlan or a dedicated published-port model.

### F7 — Plaintext protocols and anonymous brokers on the LAN (High)

**Evidence:**

- `roles/composition-mqtt/files/mosquitto.conf`:
  ```
  listener 1883
  allow_anonymous true
  ```
  Published as `0.0.0.0:1883`. Home Assistant, Zigbee2MQTT, OwnTracks and `system-mqtt2cmd` all use it. Any LAN device can publish/subscribe to every topic.
- `roles/system-logtide-syslog/defaults/main.yaml`: syslog to `logtide.<domain>:514/udp`, plaintext.
- `roles/composition-gateway/defaults/main.yaml`: Malcolm's Apple services are `http://<malcolm>:4100–4102` with bearer tokens in plaintext over the LAN.
- `inventory/host_vars/minipc-8gb-agatha/core.yaml:269`: Conduit speech server is `ws://<malcolm>:8765/v1/realtime`.
- `gatus` health checks to Malcolm are plaintext HTTP.

**Impact:** Bearer tokens, location data, home-automation commands and logs cross the LAN unencrypted. MQTT is the most serious because it is anonymous and writable.

### F8 — Ports published on `0.0.0.0`, bypassing Traefik and TLS (Medium–High)

**Evidence (live, excluding Traefik and Syncthing):**

| Host | Service | Port |
|---|---|---|
| homebrain | `mosquitto` | `1883` |
| homebrain | `wyoming-openai-en` / `-de` | `10300`, `10301` |
| storage | `jellyfin` | `8096` |
| storage | `prowlarr` | `9696` |
| storage | `radarr` | `7878` |
| storage | `sonarr` | `8989` |
| storage | `jellyseerr` | `5055` |
| storage | `gluetun` | `8000` |
| storage | `victoriametrics` | `8428` |
| storage | `piper` | `10200` |
| storage | `audiobookshelf` | `13378` |
| storage | `gitea` | `222` (SSH, intentional) |
| storage | `runner01` | `8999` |
| vps (config) | `gotosocial` | `8085` |

Some are intentional (Gitea SSH, Syncthing sync, MQTT for devices, Wyoming for HA). Others duplicate an existing Traefik route and should not be published (`jellyfin`, `prowlarr`, `radarr`, `sonarr`, `jellyseerr`, `victoriametrics`, `piper`, `audiobookshelf`, `gluetun`, `gotosocial`).

**Impact:** These endpoints are plaintext and reachable from the LAN even if Traefik/TLS is configured correctly. They also enlarge the reachable surface for a compromised container via the host gateway.

### F9 — Stale hardcoded addresses and dangling networks (Low–Medium)

- `roles/composition-reverseproxy/templates/providers/immich.yaml:56` hardcodes `http://172.20.0.5:2283`; the live `immich_server` is `172.18.0.55`. The provider is not active on storage (`traefik_providers` is only `wildcard-cert`), so this is latent, not currently breaking.
- `roles/composition-homepage/templates/docker.yaml` points at `192.168.1.112:2375` for `mqtt-docker`; no current inventory host has that address.
- Storage has two dangling `tmp*_default` networks.

**Impact:** Latent breakage when someone enables the provider or reuses the address; wasted address space; noise in network audits.

### F10 — No egress control or network policy (Medium)

There is no restriction on which containers can reach the internet, nor on which can reach host services. A compromised container can exfiltrate data over any protocol. Docker networks alone cannot fix this; it needs host firewall rules or a policy engine. This is outside a pure Docker-network change but should be part of the security-boundary design.

---

## 4. Dependency map

This is the "what must keep talking" list. It is the part that determines whether a proposed split is safe.

### 4.1 Intra-composition dependencies

These are legitimate and should be preserved on a per-composition network.

| Composition | Dependency |
|---|---|
| `paperless-ngx` | `webserver` → `db` (Postgres), `broker` (Redis), `gotenberg`, `tika` |
| `immich` | `immich-server` → `database` (Postgres), `redis` (Valkey), `immich-machine-learning` |
| `karakeep` | `karakeep` → `meilisearch`, `chrome` |
| `logtide` | `backend` → `postgres`, `redis`; `worker` → `postgres`, `redis`; `frontend` → Traefik/API; `fluent-bit` → `backend` |
| `authentik` | `authentik` and `authentik-worker` → `authentik-db` |
| `finances` | `firefly_iii_core` → `firefly_iii_db`; `firefly_iii_cron` → `firefly_iii_core` (`http://app:8983`); `importer` → core via public URL |
| `n8n` | `n8n` → `n8n-db` |
| `vikunja` | `vikunja` → `vikunja-db` |
| `wikijs` | `wikijs` → `wikijs-db` |
| `memorybank` | `frontend` → `backend` |
| `searxng` | `searxng` → `redis` |
| `translation-server` | `translation-server` ↔ `translation-connector` |
| `owntracks` | `frontend` → `recorder` (`SERVER_HOST=recorder`) |
| `1password-connect` | `op-connect-api` ↔ `op-connect-sync` (shared volume, not necessarily network) |
| `downloads` | `prowlarr`/`radarr`/`sonarr`/`lidarr`/`bazarr`/`jellyseerr` → `gluetun`; `qbittorrent` and `transmission` share `gluetun`'s netns |
| `podderton` | `subscriber` → `generator` (verify in the app config) |

### 4.2 Cross-composition direct links

These are the links that break if the shared network is shrunk naively.

| From | To | Transport today | Evidence | Recommended target |
|---|---|---|---|---|
| `open-webui` (agatha) | `hermes-jarvis:8642/v1` | container DNS, HTTP | `inventory/host_vars/minipc-8gb-agatha/core.yaml:294` | `https://hermes-jarvis-api.<domain>/v1` (route already exists) |
| `mcp-searxng` (storage) | `searxng:8080` | container DNS, HTTP | `roles/composition-mcp-searxng/templates/environment_vars.j2` | `https://searxng.<domain>` (route already exists) |
| `gateway` (storage) | `mail-archive-server:4103` | container DNS, HTTP | `roles/composition-gateway/defaults/main.yaml` | dedicated 2-member network now; add a Traefik route later |
| `translation-connector` (storage) | `webserver:8000` (paperless) | container DNS, HTTP | `roles/composition-translation-server/defaults/main.yaml:40` | `https://paperless.<domain>` (route already exists) |
| `awfulwoman` (vps) | `webmention-server:8000` | container DNS, HTTP | `roles/composition-awfulwoman/templates/default.conf:26` | `https://webmention.<personal-domain>` (route already exists) |
| `homepage` (storage) | `gluetun` at `192.168.1.116:8000` | LAN, HTTP | `roles/composition-homepage/templates/services.yaml` | `https://gluetun.<domain>` (route exists) and stop publishing `8000` |
| `homepage` (storage) | Docker API on `192.168.1.130:2375` and local socket | Docker API | `roles/composition-homepage/templates/docker.yaml` | management network + socket proxy / restricted API |
| `gateway` (storage) | Malcolm Apple services `4100–4102` | LAN, HTTP + bearer token | `roles/composition-gateway/defaults/main.yaml` | TLS (Traefik on Malcolm or a local sidecar) |
| `hermes-jarvis` (agatha) | Malcolm Conduit `ws://...:8765` | LAN, WebSocket | `inventory/host_vars/minipc-8gb-agatha/core.yaml:269` | `wss://` with TLS |
| `gatus` (storage) | Malcolm `11434`, `4100` | LAN, HTTP | `roles/composition-gatus/defaults/main.yaml` | HTTPS where supported |
| MQTT clients (HA, Z2M, OwnTracks, `mqtt2cmd`) | `mqtt.<domain>:1883` | LAN, plaintext, anonymous | `roles/composition-mqtt/files/mosquitto.conf` | auth + TLS, or a dedicated MQTT network |
| syslog clients (all hosts) | `logtide.<domain>:514/udp` | LAN, plaintext | `roles/system-logtide-syslog/defaults/main.yaml` | TLS syslog or a local relay |

### 4.3 Cross-host links that already use Traefik/TLS (keep)

These are the model to copy:

| Consumer | Target | Transport |
|---|---|---|
| `opencode` (camina) | `gateway`, `searchmcp`, `ha-mcp`, `agentmemory`, `ollama-pricing` | HTTPS via Traefik |
| `logtide-agent` (camina, homebrain, storage, vps) | `https://logtide.<domain>` | HTTPS via Traefik |
| `victoriametrics` (storage) | `https://zfs-api-<host>.<domain>` | HTTPS via Traefik |
| `gitea-runners` (storage) | `https://gitea.<domain>` | HTTPS via Traefik |
| `immich` (storage) | `https://authentik.<domain>` | HTTPS via Traefik |
| `gateway` (storage) | Karakeep, Micropub, Webmention, OwnTracks, Semaphore | HTTPS via Traefik |

### 4.4 Alias collisions to resolve during migration

On storage, before splitting, ensure consumers use unique names:

- `searxng` → `redis` (collides with `logtide-redis` and `immich_redis`)
- any consumer of `backend`/`frontend` (collides between logtide and memorybank)
- `hermes` on agatha (the two Hermes projects share the service alias)

The safest approach is to give each composition its own network, which scopes the aliases automatically. As a stopgap, change `searxng` to `searxng-redis:6379` and use container names for memorybank/logtide backends.

---

## 5. Target model

### 5.1 Principles

1. A container joins the smallest network that satisfies its actual traffic.
2. Databases, caches and internal workers are on an `internal: true` network with no egress.
3. Services that need egress but no peers get a private (non-internal) network or a management network.
4. The reverse proxy is the only component shared by unrelated applications.
5. Cross-application calls use `https://<service>.<domain>` through Traefik, so TLS, auth and routing are enforced in one place.
6. Host-network containers are treated as a separate trust zone; they are not "inside" Docker segmentation.
7. Management containers (Docker socket, host control) are never on an application network.

### 5.2 Two possible shapes

#### Model A — shared edge + per-composition internal (incremental)

- Keep `guineanet` as a single edge network.
- Add `<composition>_internal` (`internal: true`) for each composition's data tier.
- Edge services are dual-homed: `guineanet` + `<composition>_internal`.
- DBs are only on `<composition>_internal`.
- Cross-composition calls still work over `guineanet` or move to TLS.

**Pros:** smallest change; fixes F1/F3 and the worst of the blast radius.
**Cons:** unrelated edge services still share `guineanet` and can talk directly, bypassing Traefik. It does not fully meet "otherwise everything else communicates via Traefik".

#### Model B — Traefik as the only shared member (matches the stated goal)

- Each composition gets `<composition>_net` (egress-capable, contains Traefik + that composition's edge services).
- Each composition with a data tier gets `<composition>_internal` (`internal: true`) for DBs/caches/workers.
- Traefik joins every `<composition>_net`; it is the only container common to unrelated compositions.
- Every edge service carries `traefik.docker.network=<composition>_net`, or Traefik uses a per-service label.
- Cross-composition traffic goes through `https://<service>.<domain>`.

**Pros:** exactly the requested boundary; unrelated services cannot reach each other directly.
**Cons:** many networks per host (44 compositions on storage); Traefik must join all of them; needs `default-address-pools`; more moving parts for Traefik's Docker provider.

**Recommendation:** implement Model A first (it is a strict subset and fixes the data-tier exposure), then converge on Model B composition by composition. The migration plan in section 7 is written so each step is valid under either model.

### 5.3 Required prerequisites (regardless of model)

1. **Set Traefik's Docker network explicitly.**
   `roles/composition-reverseproxy/templates/traefik-config.yaml.j2` has:
   ```yaml
   providers:
     docker:
       exposedbydefault: false
       endpoint: "unix:///var/run/docker.sock"
   ```
   There is no `network:`. With a dual-homed container, Traefik can select the wrong IP. Add `network: guineanet` (Model A) or use a per-service `traefik.docker.network` label (Model B), and verify every route after the change.

2. **Expand Docker's address pool.**
   `roles/system-docker/templates/daemon.json` has no `default-address-pools`. Docker defaults to ~15 `/16` networks. Storage alone needs at least 44, and Model B needs ~44–88. Add something like:
   ```json
   "default-address-pools": [
     { "base": "10.201.0.0/16", "size": 24 }
   ]
   ```
   (Choose a range that does not collide with the LAN, Tailscale, libvirt, or the current `172.17–172.31` allocations. The existing `guineanet` networks keep their current subnets.)

3. **Make compose service names unique per composition, or rely on per-composition networks.**
   Per-composition networks are the real fix for F4. Until then, change `searxng`'s Redis URL to `searxng-redis:6379`.

4. **Decide the `internal: true` boundary per service.**
   Only data stores and pure internal workers can be `internal: true`. Anything that downloads models, renders web pages, fetches feeds, pulls images or sends webhooks needs egress and must be on a private (non-internal) network.

### 5.4 Naming convention proposal

| Network | Scope | `internal` | Members |
|---|---|---|---|
| `guineanet` (Model A only) | host edge | false | Traefik + edge services |
| `<composition>_net` | one composition | false | Traefik + edge services of that composition |
| `<composition>_internal` | one composition | true | DBs, caches, internal workers |
| `mgmt` | host management | false | watchtower, homepage, runner, opencode, github2karakeep, logtide-agent |
| `shared-<name>` | explicit pair | false | only where a direct link is intentionally retained (e.g. `shared-mail`) |

`<composition>` is the Compose project name, so Compose creates networks as `<composition>_<network>` unless `name:` is set. Prefer explicit `name:` values so the host-level network names are stable and auditable.

---

## 6. Per-composition segmentation plan

This table is the actionable conversion list. "Keep edge" means the service must remain reachable by Traefik or by a protocol client outside its composition. "Move internal" means remove it from the edge network and attach it only to the composition network.

### 6.1 Multi-service compositions

| Composition | Keep on edge | Move to internal / private | New networks |
|---|---|---|---|
| `paperless-ngx` | `webserver` | `db`, `broker`, `gotenberg`, `tika` | `paperless_internal` (internal) |
| `immich` | `immich-server` | `database`, `redis` → internal; `immich-machine-learning` → private-egress | `immich_internal`, `immich_net` |
| `karakeep` | `karakeep` | `meilisearch` → internal; `chrome` → private-egress | `karakeep_internal`, `karakeep_net` |
| `logtide` | `backend`, `frontend`, `fluent-bit` | `postgres`, `redis` → internal; `worker` → internal + private-egress | `logtide_internal`, `logtide_net` |
| `authentik` | `authentik` | `authentik-db` → internal; `authentik-worker` → private-egress + internal | `authentik_internal`, `authentik_net` |
| `finances` | `firefly_iii_core`, `firefly_iii_importer` | `firefly_iii_db`, `firefly_iii_cron` | `finances_internal` |
| `n8n` | `n8n` | `n8n-db` | `n8n_internal` |
| `vikunja` | `vikunja` | `vikunja-db` | `vikunja_internal` |
| `wikijs` (camina) | `wikijs` | `wikijs-db` | `wikijs_internal` |
| `memorybank` | `frontend` | `backend` | `memorybank_internal` |
| `searxng` | `searxng` | `redis` | `searxng_internal` |
| `translation-server` | `translation-server` | `translation-connector` | `translation_net` (egress-capable: the connector calls paperless through Traefik) |
| `owntracks` | `recorder`, `frontend` | none (frontend → recorder internal) | `owntracks_net` (egress-capable: recorder reaches MQTT) |
| `1password-connect` | `op-connect-api` | `op-connect-sync` (egress) | `onepassword_net` |
| `downloads` | `prowlarr`, `radarr`, `sonarr`, `lidarr`, `bazarr`, `jellyseerr`, `shelfarr`, `librofm-downloader`, `gluetun` | `qbittorrent`/`transmission` stay netns; `gluetun` also on `downloads` | `downloads_net` (egress; not internal) |
| `podderton` | `generator` | `subscriber` (egress) | `podderton_net` |
| `wyoming-openai` | both services | none | keep edge (or `voice` network + host publish) |

### 6.2 Single-service compositions that stay on edge

These have no internal tier. Moving them off the edge would break either Traefik or a known client:

`agentmemory`, `ollama-pricing`, `openwebrx`, `semaphore`, `syncthing` (camina/agatha/storage), `zfs-api` (all hosts), `hermes-jarvis`, `hermes-nabu`, `open-webui`, `homeassistant-personal`, `zigbee2mqtt`, `ha-mcp`, `gatus`, `gitea`, `jellyfin`, `audiobookshelf`, `freshrss`, `tubesync`, `matrix`, `kiwix`, `libretranslate`, `llm-inference-calculator`, `phanpy`, `piper`, `voicepacks`, `guinea-pig-weights`, `mcp-kagisearch`, `mcp-openzim`, `mcp-searxng`, `mcp-weather`, `scrutiny`, `victoriametrics`, `reverseproxy`, `awfulwoman`, `micropub-server`, `webmention-server`, `gotosocial`.

### 6.3 Single-service compositions that should move to a management network

These do not need to be reachable by Traefik or any application container. They need egress and/or Docker control:

| Service | Why management |
|---|---|
| `watchtower` | Docker socket + registry egress |
| `homepage` | Docker socket + remote Docker API + HTTPS widgets |
| `runner01` | Docker socket + privileged CI jobs + egress |
| `opencode` | Tailnet/localhost only; all calls are HTTPS |
| `github2karakeep` | Egress only |
| `logtide-agent` | Egress only |

A management network still needs egress; it is not `internal: true`. Keeping these off the application edge removes several high-value targets from the shared segment.

### 6.4 Special cases

- **`mail-archive-server`**: no Traefik route, consumed only by `gateway`. Either add a Traefik route and use HTTPS, or create a two-member `shared-mail` network containing only `gateway` and `mail-archive-server`. Do not leave it on the general edge.
- **`gluetun`**: needs VPN egress and must be reachable by the arr apps and Traefik. It cannot be `internal: true`. Put it on `downloads_net` (egress) and the edge if Traefik routes to it.
- **`qbittorrent` / `transmission`**: no network of their own; they inherit `gluetun`'s namespace. Do not add network entries; verify that removing `gluetun` from the edge (if you do) does not remove the arr apps' path to it.
- **`homeassistant`, `esphome`, `matter`, `watchyourlan`**: host network. Do not attempt Docker-network segmentation. Treat them as host services and firewall them at the host.
- **`zfs-api`**: privileged, scraped over Traefik. Edge.
- **`traefik`**: edge by definition; Docker socket. It must join every `<composition>_net` in Model B.

---

## 7. Migration plan

Each step is reversible by reverting one compose file and running `docker compose up -d`. Do one host at a time, starting with `server-8gb-backups` or `raspberry-pi4-2gb-deedee` (3 containers each), then camina/agatha, then homebrain, then storage, then the VPS.

### Phase 0 — Prerequisites and snapshots

1. Take a per-host snapshot of the current state:
   - `docker network inspect guineanet`
   - `docker ps --format '{{.Names}}\t{{.Networks}}'`
   - the rendered `docker-compose.yaml` for each composition
   - the Traefik config and provider files
2. Confirm the nightly Semaphore run can deploy the branch you will use, or pause the host's schedule while testing. A manual change left unpushed is reverted by the next nightly run.
3. Implement the Traefik `providers.docker.network` prerequisite (section 5.3.1) and verify every existing route before adding a second network to anything.
4. Implement `default-address-pools` (section 5.3.2) before creating many networks.
5. Decide Model A or Model B for the first host.

### Phase 1 — Add networks without removing anything

For one composition at a time:

1. Define `<composition>_internal` (`internal: true`) and/or `<composition>_net` in the compose template.
2. Attach the intended internal services to the new network **in addition to** `guineanet`.
3. Deploy. Verify:
   - the app still starts and reaches its DB by the same name;
   - Traefik still routes the app (check the dashboard/API and `curl -fsS https://<service>.<domain>`);
   - no new DNS ambiguity was introduced.
4. Snapshot the resulting `docker network inspect` output.

This phase changes no traffic path, so failures are limited to network-selection mistakes (usually Traefik picking the wrong IP).

### Phase 2 — Remove internal services from the edge

For the same composition:

1. Remove `guineanet` from the internal services only.
2. Deploy. Verify:
   - the app's DB/cache connections still work;
   - an unrelated container can no longer resolve/reach the internal service;
   - Traefik still routes the edge service.
3. Keep the change small: one composition per deploy.

Suggested order (lowest risk first):

1. `wikijs` (camina), `vikunja`, `n8n` — one DB each.
2. `searxng` — fixes the Redis collision.
3. `paperless-ngx`, `immich`, `karakeep` — larger internal tiers.
4. `authentik`, `logtide`, `finances`, `memorybank`, `translation-server`, `podderton`.
5. `1password-connect`, `downloads` — special egress cases.

### Phase 3 — Convert cross-composition links to Traefik/TLS

One link at a time, in this order (all targets already have a route except mail-archive):

1. `mcp-searxng` → `https://searxng.<domain>`
2. `open-webui` → `https://hermes-jarvis-api.<domain>/v1`
3. `translation-connector` → `https://paperless.<domain>`
4. `awfulwoman` → `https://webmention.<personal-domain>`
5. `homepage` → `https://gluetun.<domain>` (and remove the `8000` publish)
6. `gateway` → `mail-archive-server`: either add a Traefik route and use HTTPS, or create `shared-mail`.

For each: update the environment, deploy, verify the call succeeds, then remove the old network membership. Keep the old name/route until the new path has been healthy for a full nightly cycle.

### Phase 4 — Management plane

1. Create a `mgmt` network.
2. Move `watchtower`, `homepage`, `runner01`, `opencode`, `github2karakeep`, `logtide-agent` to it.
3. Verify their egress and Docker-socket functions.
4. Then address the Docker API itself (separate project): stop publishing `2375`, use a socket proxy or SSH, or bind it to Tailscale and firewall it. This is the highest-value security change in the whole report and should not wait for the network work.

### Phase 5 — Shrink the edge and enforce it

1. Audit `docker network inspect guineanet` and compare its member list to an explicit allowlist.
2. Add a CI/Ansible assertion: no service in a `composition-*` template may attach to the edge network unless it is on the allowlist.
3. Add a lint rule for `internal: true` on DB-like services.
4. Record the final allowlist in this document.

### Phase 6 — Host-network and LAN protocols

1. MQTT: add authentication and TLS; stop publishing `1883` on `0.0.0.0` if all clients can use a dedicated network or a TLS endpoint.
2. Syslog: move to TLS or a local relay.
3. Malcolm Apple services and Conduit: put them behind TLS.
4. Host-network containers: add host firewall rules; document that they are outside Docker segmentation.

### Verification checklist

- `docker network inspect guineanet --format '{{range .Containers}}{{.Name}} {{end}}'` matches the allowlist.
- From an unrelated container: `getent hosts <internal-service>` fails; from the app: it resolves and connects.
- `curl -fsS https://<service>.<domain>/...` succeeds from a host and from a container with egress.
- Traefik's routers show the expected service IP (the edge network IP, not the internal one).
- Gatus stays green for the service.
- No new `tmp*_default` networks are left behind.
- `docker compose config` for each composition shows exactly the intended networks.

### Rollback

Every phase is a compose-file change. Keep the previous rendered `docker-compose.yaml` and run `docker compose up -d` with the old file. For Traefik, keep the previous `traefik.yaml` and provider directory; a bad `providers.docker.network` or label change can be reverted without touching application data.

---

## 8. Decisions needed

These are choices only the owner can make; the survey cannot settle them.

1. **Model A or Model B?** Model A is a smaller, safer first step; Model B is the actual "Traefik-only shared member" goal. Recommend A first, B as the destination.
2. **What is the edge network called?** Keep `guineanet` to avoid a flag day, or rename to `edge` while the templates are being touched anyway.
3. **Per-composition networks or per-trust-group networks?** Per-composition is simpler to reason about; grouping related apps (e.g. all download tools) reduces network count. The table assumes per-composition.
4. **How should MQTT be secured?** The current anonymous broker is used by ESPHome devices, Zigbee2MQTT, Home Assistant and `mqtt2cmd`. TLS + per-client credentials is the right end state, but device provisioning needs a plan.
5. **What replaces the Docker API on 2375?** Socket proxy, SSH-only access, or Tailscale-bound + firewall. This is a prerequisite for meaningful container isolation, not an optional cleanup.
6. **Do the Malcolm Apple services get TLS?** They are native macOS services; a local Traefik/Caddy or stunnel is needed. Until then, bearer tokens cross the LAN in plaintext.
7. **Which published ports are genuinely required?** The list in F8 is the starting point. Some are intentional (Gitea SSH, Syncthing, Wyoming, MQTT); most web UIs are not.
8. **Is `homeassistant` staying on the host network?** If yes, accept the host-firewall model. If no, a macvlan or a dedicated published-port design is needed.
9. **What is the acceptable address plan?** Choose `default-address-pools` ranges that do not collide with the LAN (`192.168.1.0/24`), Tailscale (`100.64.0.0/10`), libvirt, or the existing `172.17–172.31` allocations.

---

## 9. Coverage gaps and follow-ups

1. **VPS live survey.** Query `vps-hetzner-public01:2375` over Tailscale (or run the survey from a host) to confirm its networks, aliases and published ports. The config suggests the same flat pattern, plus `gotosocial` publishing `8085`.
2. **VMs.** Confirm `vm-8gb-noble` and `vm-8gb-resolute` only run `zfs-api`, and whether their `guineanet` is isolated from the hypervisor's.
3. **Malcolm.** Inventory the native services on ports 4100–4102, 8765 and 11434; they are currently outside Docker segmentation and outside TLS.
4. **Dead host_vars.** `raspberry-pi4-4gb-randolph` and `raspberry-pi4-8gb-norman` still have composition lists but are powered off/decommissioned. Decide whether to delete them before they confuse a future survey.
5. **Dangling networks.** Remove `tmpmaaszriysz_default` and `tmpa2ndn7qcbv_default` on storage after confirming nothing uses them.
6. **Alias audit.** Enumerate every environment/config reference to a generic service name (`redis`, `db`, `backend`, `frontend`, `chrome`, `database`, `agent`) and replace it with a unique container name before splitting networks.
7. **Network policy.** Decide whether host firewall rules or a policy engine will enforce egress restrictions; Docker networks alone do not.

---

## Appendix A — Live network membership

### `minipc-8gb-camina` — `guineanet` (12)

`agentmemory`, `ollama-pricing`, `onepassword-connect-op-connect-api-1`, `onepassword-connect-op-connect-sync-1`, `opencode`, `openwebrx`, `semaphore`, `syncthing`, `traefik`, `wikijs`, `wikijs_db`, `zfs-api`

### `minipc-8gb-agatha` — `guineanet` (5)

`hermes-jarvis`, `hermes-nabu`, `open-webui`, `syncthing`, `traefik`

### `minipc-8gb-homebrain`

`guineanet` (12): `ha-mcp`, `homeassistant-personal`, `logtide-agent`, `mosquitto`, `owntracks-frontend`, `owntracks-recorder`, `traefik`, `watchtower`, `wyoming-openai-de`, `wyoming-openai-en`, `zfs-api`, `zigbee2mqtt`

Host network (4): `homeassistant`, `esphome`, `matter`, `watchyourlan`

### `server-64gb-storage` — `guineanet` (76)

`audiobookshelf`, `authentik`, `authentik-worker`, `authentik_db`, `bazarr`, `firefly_iii_core`, `firefly_iii_cron`, `firefly_iii_db`, `firefly_iii_importer`, `freshrss`, `gateway`, `gatus`, `gitea`, `github2karakeep`, `gluetun`, `guinea-pig-weights`, `homepage`, `immich_machine_learning`, `immich_postgres`, `immich_redis`, `immich_server`, `jellyfin`, `jellyseerr`, `karakeep`, `karakeep-chrome-1`, `karakeep-meilisearch-1`, `kiwix`, `libretranslate`, `librofm-downloader`, `lidarr`, `llm-inference-calculator`, `logtide-agent`, `logtide-backend`, `logtide-fluent-bit`, `logtide-frontend`, `logtide-postgres`, `logtide-redis`, `logtide-worker`, `mail-archive-server`, `matrix`, `mcp-kagisearch`, `mcp-searxng`, `mcp-weather`, `memorybank-backend`, `memorybank-frontend`, `n8n`, `n8n_db`, `openzim-mcp`, `paperless_db`, `paperless_gotenberg`, `paperless_redis`, `paperless_tika`, `paperless_webserver`, `phanpy`, `piper`, `podderton-generator`, `podderton-subscriber`, `prowlarr`, `radarr`, `runner01`, `scrutiny`, `searxng`, `searxng-redis`, `shelfarr`, `sonarr`, `syncthing`, `traefik`, `translation-connector`, `translation-server`, `tubesync`, `victoriametrics`, `vikunja`, `vikunja_db`, `voicepacks`, `watchtower`, `zfs-api`

Netns (2): `qbittorrent`, `transmission` (share `gluetun`)

### `server-8gb-backups` — `guineanet` (3)

`traefik`, `watchtower`, `zfs-api`

### `raspberry-pi4-2gb-deedee` — `guineanet` (3)

`traefik`, `watchtower`, `zfs-api`

---

## Appendix B — Published ports

### Publicly bound (`0.0.0.0` / `::`), excluding Traefik and Syncthing

| Host | Service | Port |
|---|---|---|
| homebrain | `mosquitto` | `1883/tcp` |
| homebrain | `wyoming-openai-en` | `10300/tcp` |
| homebrain | `wyoming-openai-de` | `10301/tcp` |
| storage | `jellyfin` | `8096/tcp` |
| storage | `prowlarr` | `9696/tcp` |
| storage | `radarr` | `7878/tcp` |
| storage | `sonarr` | `8989/tcp` |
| storage | `jellyseerr` | `5055/tcp` |
| storage | `gluetun` | `8000/tcp` |
| storage | `victoriametrics` | `8428/tcp` |
| storage | `logtide-fluent-bit` | `514/tcp`, `514/udp` |
| storage | `piper` | `10200/tcp` |
| storage | `audiobookshelf` | `13378/tcp` |
| storage | `gitea` | `222/tcp` |
| storage | `runner01` | `8999/tcp` |
| vps (config) | `gotosocial` | `8085/tcp` |

### Localhost-only

`opencode:4096` (also bound to the tailnet address), `syncthing:8384`, `owntracks-frontend:9754`, `owntracks-recorder:8083`, `lidarr:8686`, `gluetun:8080/6881/9091/51413`, `homepage:3648`, `firefly_iii_importer:8111`, `firefly_iii_core:8983`, `tubesync:4848`, `freshrss:8274`, `librofm-downloader:13377`, `bazarr:6767`, `karakeep:8714`, `gitea:3000`.

---

## Appendix C — Evidence collection

Read-only commands used for the live survey (repeated per host):

```bash
curl -sS http://<host>:2375/info
curl -sS 'http://<host>:2375/containers/json?all=1'
curl -sS http://<host>:2375/containers/<id>/json
curl -sS http://<host>:2375/networks
curl -sS http://<host>:2375/networks/<id>
```

Reachability checks from the `opencode` container:

```bash
getent hosts wikijs_db
getent hosts semaphore
getent hosts op-connect-api
curl -sS -o /dev/null -w '%{http_code}\n' http://semaphore:3000/api/ping
curl -sS -o /dev/null -w '%{http_code}\n' http://wikijs:3000/
curl -sS -o /dev/null -w '%{http_code}\n' http://op-connect-api:8080/health
# TCP connect to Postgres on an unrelated composition (no auth attempted)
python3 -c "import socket; s=socket.create_connection(('wikijs_db',5432),2); print('reachable'); s.close()"
```

Docker API from inside a `guineanet` container:

```bash
curl -sS -o /dev/null -w '%{http_code}\n' http://172.18.0.1:2375/version
```

Key source references:

- `roles/composition-common/tasks/main.yaml`
- `inventory/group_vars/infra/core.yaml` (`default_docker_network: guineanet`)
- `roles/composition-*/templates/docker-compose.yaml.j2`
- `roles/composition-reverseproxy/templates/traefik-config.yaml.j2`
- `roles/composition-reverseproxy/templates/providers/*.yaml`
- `roles/system-docker/templates/daemon.json`
- `roles/system-docker/README.md`
- `roles/composition-mqtt/files/mosquitto.conf`
- `roles/composition-homepage/templates/docker.yaml`
- `roles/composition-gateway/defaults/main.yaml`
- `roles/composition-mcp-searxng/templates/environment_vars.j2`
- `roles/composition-searxng/templates/settings.yml.j2`
- `roles/composition-translation-server/defaults/main.yaml`
- `roles/composition-awfulwoman/templates/default.conf`
- `inventory/host_vars/minipc-8gb-agatha/core.yaml`
