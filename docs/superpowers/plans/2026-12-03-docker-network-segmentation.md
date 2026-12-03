# Docker Network Segmentation Plan

> **For agentic workers:** Steps use checkbox (`- [ ]`) syntax for tracking. Do the phases in order. Phase 1 (Docker API) and Phase 2 (prerequisites) must land before any network is split. Within a phase, do one host and one composition per deploy.
>
> **Status:** Plan only. Nothing here has been implemented.

**Goal:** Replace the one shared `guineanet` bridge per host with tight boundaries. A container reaches only the services in its own composition. Anything else goes through Traefik over TLS. Data stores are unreachable from outside their composition. The Docker daemon is no longer a route to host root.

**Source:** `docs/research/docker-network-segmentation-survey.md` (survey of 2026-12-03: 6 hosts, 117 containers, 111 on `guineanet`).

**Tech stack:** Ansible, Docker Compose (Jinja2 templates), Traefik v3 (docker + file providers), UFW, Semaphore

---

## Decisions this plan assumes

The survey left these open. Each is the recommended default; change them before starting and the affected tasks change with them.

| # | Decision | Assumed answer | Affects |
|---|---|---|---|
| D1 | Network model | Model A first (shared edge + per-composition `internal`), then converge on Model B (Traefik is the only shared member) | Phases 3, 4, 7 |
| D2 | Edge network name | Keep `guineanet` until Phase 7, then decide on a rename | Phase 7 |
| D3 | Granularity | One `<composition>_internal` per composition with a data tier; no per-trust-group networks | Phase 4 |
| D4 | Docker API replacement | Bind to the Tailscale address only, firewall to the controller hosts that use it, then retire TCP where nothing needs it | Phase 1 |
| D5 | MQTT | Per-client credentials, then TLS | Phase 8 |
| D6 | Address plan | `10.201.0.0/16` carved into `/24`s (verify no collision with LAN, Tailscale, libvirt) | Phase 2 |

---

## Ground rules

1. **Nightly Semaphore runs deploy GitHub `main`.** A change left unpushed or merged to a branch is not what runs. For every task: develop on a branch, test with `<host>: core (local)`, merge, and let the nightly run confirm. For risky tasks, pause that host's schedule first (`active: false` in `composition_semaphore_schedules`).
2. **One host, then one composition, per deploy.** Order of hosts, lowest blast radius first: `server-8gb-backups` and `raspberry-pi4-2gb-deedee` (3 containers each) → `minipc-8gb-agatha` → `minipc-8gb-camina` → `minipc-8gb-homebrain` → `vps-hetzner-public01` → `server-64gb-storage`.
3. **Camina is the control plane.** Semaphore, 1Password Connect and the opencode server all run there. Do it after the small hosts, and never in the same window as a change that needs Semaphore to deploy it.
4. **No change leaves a service down for a nightly cycle.** Each task has a verification step and a rollback. If verification fails, roll back before moving on.
5. **Capture before changing.** Phase 0 records the current state so every later step can be compared and reverted.

---

## Phase 0: Baseline and tracking

**Purpose:** Make every later step measurable and reversible.

- [ ] **0.1 Open tracking issues.** File one parent issue in `awfulwoman/infra` titled "Docker network segmentation" with a checklist per phase. Link the survey. File the Docker API exposure (Phase 1) as its own issue, labelled security, because it is independent of the rest and the highest priority.
- [ ] **0.2 Write the baseline collector.** A read-only script in `scripts/` (Python, stdlib only, like the survey collector) that, per host, writes JSON of: networks (name, subnet, internal, members), containers (name, project, service, networks, published ports, privileged, docker-socket mount, `network_mode`). Output is committed under `docs/snapshots/` only if it contains no secrets; it does not read environment values. This becomes the before/after comparison tool and, later, the Phase 7 audit.
- [ ] **0.3 Capture the baseline** for all six live hosts and commit it.
- [ ] **0.4 Extend coverage to the gaps** listed in survey section 9: VPS (via Tailscale), `vm-8gb-noble`, `vm-8gb-resolute`. If the Docker API is not reachable, add the check as a one-off Semaphore job rather than opening the API further.
- [ ] **0.5 Record Malcolm's native services** (ports 4100, 4101, 4102, 8765, 11434) and what calls them, since they sit outside Docker and outside TLS.
- [ ] **0.6 Decide D1–D6** and update the table above.

**Exit criteria:** Baseline committed; D1–D6 settled; tracking issues exist.

---

## Phase 1: Close the Docker API

**Why first:** Findings F2/F5. While `tcp://0.0.0.0:2375` is open and unauthenticated, a compromised container can mount the host filesystem. Network segmentation does nothing against that. This phase is independent of the network work and can ship immediately.

**Who uses the TCP API today** (verify in 1.1 before changing anything):

- `homepage` on storage reads `192.168.1.130:2375` (homebrain) and `192.168.1.112:2375` (stale, no such host) from `roles/composition-homepage/templates/docker.yaml`.
- `roles/system-opencode/defaults/main.yaml` permits `docker network ls *` for agents, which implies the opencode server on camina talks to Docker somewhere. Confirm whether it is the local socket or TCP.
- Anything on the tailnet used by hand (Portainer-style tooling, per the `system-docker` README).

Tasks:

- [ ] **1.1 Enumerate real consumers.** Grep the repo for `:2375`, `DOCKER_HOST`, `tcp://` and `docker.yaml`. Check Tailscale ACLs and each host's established connections to 2375 (read-only `ss -tn` through a Semaphore job). Write the list into the Phase 1 issue.
- [ ] **1.2 Fix the stale homepage entry.** Remove `mqtt-docker` (`192.168.1.112`) from `roles/composition-homepage/templates/docker.yaml`, and its three-line reference in `services.yaml` (the `MQTT` entry uses `server: mqtt-docker`). Point it at `homeautomation-docker` or drop the container stat.
- [ ] **1.3 Bind the TCP listener to the Tailscale address only.** In `roles/system-docker/templates/daemon.json`, replace `tcp://0.0.0.0:2375` with `tcp://{{ host_tailscale_ipv4 }}:2375` (the variable already exists per host). This removes LAN and bridge-gateway reachability (`172.18.0.1:2375`), which is the container-escape path. Note the existing `docker.conf` systemd override; confirm it still starts the daemon with the new `hosts` value.
- [ ] **1.4 Replace the UFW profile with a scoped rule.** `docker.ufw.profile` opens 2375 to everyone. Change it to allow only the specific consumer addresses from 1.1. Rename the profile: its `[NUT]` header is a copy-paste leftover.
- [ ] **1.5 Decide per host whether TCP stays at all.** Hosts with no consumer from 1.1 drop the TCP listener entirely and keep only the socket. Make that a role variable (`docker_tcp_enabled`, default `false`) rather than the current always-on behaviour. Update `roles/system-docker/README.md`, which currently describes an "intentional" open socket.
- [ ] **1.6 Replace the socket mounts that matter most.** Evaluate a Docker socket proxy (read-only, endpoint-scoped) for `traefik` (needs `containers`/`events` read only), `homepage` (read-only container list) and `watchtower`. Keep `runner01` and `authentik-worker` as documented exceptions; they need write access. Deliver this as a separate sub-task per consumer so a failure only affects one.
- [ ] **1.7 Roll out** to backups and deedee first, then the rest; verify with the Phase 0 collector that `2375` is no longer reachable from the LAN or from a container.

**Verification:** From a container on each host, `curl http://<bridge-gateway>:2375/version` fails. From a LAN machine, `curl http://<host-lan-ip>:2375/version` fails. `homepage` still shows container stats. Watchtower and Traefik still work.

**Rollback:** Revert `daemon.json`; restart Docker. Keep an out-of-band path (console or physical) for the first host in case the daemon fails to start.

**Risk:** A Docker restart restarts every container on the host. Do it in a quiet window, and on camina only when nothing is deploying.

---

## Phase 2: Prerequisites for multi-network hosts

**Why:** Without these, Phase 3 onward breaks routing or runs out of address space. Neither change alters any traffic path by itself.

- [ ] **2.1 Pin Traefik's Docker provider network.** In `roles/composition-reverseproxy/templates/traefik-config.yaml.j2`, add `network: "{{ default_docker_network }}"` under `providers.docker`. Today there is no `network:` and Traefik picks an arbitrary IP for a multi-homed container, which silently breaks the route the first time a service joins a second network. Deploy to every Traefik host and verify every router in the dashboard still resolves to a `172.x`/edge address.
- [ ] **2.2 Add `default-address-pools` to `daemon.json`.** Use the D6 range with a `/24` size. Existing networks keep their current subnets; only new networks draw from the pool. This is part of the same `daemon.json` as Phase 1, but ship it as its own commit so the two are separately revertable.
- [ ] **2.3 Make network creation data-driven in `composition-common`.** Today it creates one network. Add an optional `composition_networks:` list (name, `internal`, `driver_opts`) that each composition role can declare, and create them with `community.docker.docker_network` before the compose project starts. Compose templates keep `external: true` for each network, matching the current pattern. Add an assertion that any network name starts with the composition name or is on an allowlist, so networks cannot be created ad hoc.
- [ ] **2.4 Fix the alias collisions that are live today.** Independent of the split: change SearXNG's `redis://redis:6379/0` (`roles/composition-searxng/templates/settings.yml.j2:9`) to `searxng-redis`, and give the Redis service a `container_name`-based alias. Check `immich`, `logtide`, `memorybank` and `hermes` for the same pattern. This stops intermittent wrong-Redis failures before the migration starts changing DNS answers.
- [ ] **2.5 Delete the dangling networks** on storage (`tmpmaaszriysz_default`, `tmpa2ndn7qcbv_default`) after confirming no composition references them.
- [ ] **2.6 Fix the stale hard-coded address** in `roles/composition-reverseproxy/templates/providers/immich.yaml:56` (`172.20.0.5`) or delete the provider; it is unused on storage today.

**Verification:** `docker compose config` for each composition is unchanged. Every Traefik route returns the same status as before. `docker network ls` shows no new networks (2.1/2.2/2.4 only change configuration).

**Rollback:** Revert the template; redeploy.

---

## Phase 3: Pilot on the smallest hosts

**Purpose:** Prove the template pattern and the Traefik behaviour on hosts where a mistake is cheap.

- [ ] **3.1 backups and deedee.** Each has only `reverseproxy`, `container-management`, `zfs-api`. None has a data tier, so the pilot is only the management-network move. Create a `mgmt` network, attach `watchtower` to it only, and leave `traefik` and `zfs-api` on the edge. Verify watchtower still pulls and restarts containers, and that nothing else can resolve `watchtower`.
- [ ] **3.2 Write the pattern down.** Add a section to `roles/composition-common/README.md`: network naming, when to use `internal: true`, the `traefik.docker.network` label rule, and the `container_name`-based aliasing rule.
- [ ] **3.3 Add a lint check** (pre-commit or pytest under `tests/`) that fails when a service in a `composition-*` compose template references `default_docker_network` and is not on an allowlist, once the allowlist exists. Start it in warning-only mode so it does not block the migration.

**Exit criteria:** Two hosts run with `mgmt` + edge; one nightly cycle passes with no alerts; the pattern doc exists.

---

## Phase 4: Split data tiers, one composition at a time

**Order:** lowest risk and highest value first. For each composition the same four steps apply, from survey section 7.

For each composition:

1. **Add** `<composition>_internal` (`internal: true`) to `composition_networks` and attach the data-tier services to it **in addition to** `guineanet`. Deploy. Verify the app still reaches its DB by name and Traefik still routes the app.
2. **Add** `traefik.docker.network=guineanet` to the edge service labels if it joins two networks.
3. **Remove** `guineanet` from the data-tier services only. Deploy. Verify the app still works and an unrelated container can no longer resolve or reach the data service.
4. **Wait one nightly cycle** before moving to the next composition. Watch Gatus.

Compositions, in order:

| Batch | Compositions | Notes |
|---|---|---|
| 4a | `wikijs` (camina), `vikunja`, `n8n` | One Postgres each; simplest. `wikijs_db` is the proven reachable DB from the survey, so it doubles as the verification target |
| 4b | `searxng`, `memorybank` | Resolves the alias collisions at the source |
| 4c | `paperless-ngx` | Four data/helper services; `gotenberg` and `tika` need no egress, so they go `internal` too. Keep `translation-connector`'s link in mind (Phase 5) |
| 4d | `immich`, `karakeep` | `immich-machine-learning` and `chrome` need egress (model/page downloads); do not mark them `internal`. Put them on a non-internal private network with the app |
| 4e | `authentik`, `logtide`, `finances` | `authentik-worker` mounts the Docker socket and needs egress; keep it on the edge/private network and attach it to `authentik_internal` for the DB only. `finances`: `firefly_iii_cron` calls core by the alias `app`, which does not match any service name (see 4.5 below) |
| 4f | `translation-server`, `podderton`, `owntracks`, `1password-connect` | Egress-capable pairs; no `internal` network, just a composition-scoped network |
| 4g | `downloads` | Most fragile: `qbittorrent`/`transmission` share gluetun's network namespace. Keep their `network_mode: service:gluetun`. Move only gluetun and the arr apps; test VPN egress and the arr→gluetun path explicitly |

- [ ] **4.1–4.7** One checkbox per batch above, each with: change merged; local run verified; nightly cycle clean; baseline re-captured.
- [ ] **4.8 Fix the `finances` cron.** `firefly_iii_cron` runs `wget http://app:8983/...` but the core service is `firefly_iii_core` listening on 8080, not 8983 on a host named `app`. Confirm whether this cron job has been silently failing; fix the URL before the network change makes the failure mode different.

**Rollback per composition:** Re-add `guineanet` to the data-tier services and redeploy that composition only.

---

## Phase 5: Convert cross-composition links to Traefik/TLS

**Why before Phase 6:** The edge network cannot be shrunk while these links rely on it. Each already has a Traefik route except one.

One link per deploy; keep the old path working until the new one has been healthy for a cycle.

| # | Link | Change | Evidence file |
|---|---|---|---|
| 5.1 | `mcp-searxng` → `searxng` | `SEARXNG_URL=https://searxng.<domain>`; check the app's trust of the internal CA / wildcard cert | `roles/composition-mcp-searxng/templates/environment_vars.j2` |
| 5.2 | `open-webui` → `hermes-jarvis` | URL becomes `https://hermes-jarvis-api.<domain>/v1` | `inventory/host_vars/minipc-8gb-agatha/core.yaml:294` |
| 5.3 | `translation-connector` → paperless | `composition_translation_server_paperless_container_url` becomes `https://paperless.<domain>`; check paperless `ALLOWED_HOSTS` still accepts it (the current comment says the underscore container name is rejected as a Host) | `roles/composition-translation-server/defaults/main.yaml:40` |
| 5.4 | `awfulwoman` → `webmention-server` | `proxy_pass` to `https://webmention.<personal-domain>`; public certificate, same host | `roles/composition-awfulwoman/templates/default.conf:26` |
| 5.5 | `homepage` → `gluetun` | Use `https://gluetun.<domain>`; stop publishing `8000` (Phase 6) | `roles/composition-homepage/templates/services.yaml` |
| 5.6 | `gateway` → `mail-archive-server` | Add a Traefik route (preferred) with bearer auth already in place, or a two-member `shared-mail` network if a route is unwanted | `roles/composition-gateway/defaults/main.yaml` |

For each: confirm the calling container trusts the certificate (internal wildcard, TLS 1.3, `sniStrict`); confirm the target's allowed-hosts/CORS accepts the new Host header; confirm the route's middlewares do not require auth the caller lacks.

**Verification:** The caller succeeds with the old network path removed from its compose file; `getent hosts <old-name>` fails from the caller.

**Rollback:** Restore the old URL and network membership for that one link.

---

## Phase 6: Remove unnecessary published ports

**Why:** Survey F8. Each is a plaintext listener that duplicates a Traefik route.

- [ ] **6.1 Classify** each `0.0.0.0` publish from survey Appendix B as *required* (Gitea SSH 222, Syncthing 22000/21027, MQTT 1883, Wyoming 10300/10301, syslog 514) or *redundant*.
- [ ] **6.2 Remove the redundant ones**, one composition per deploy: `jellyfin:8096`, `prowlarr:9696`, `radarr:7878`, `sonarr:8989`, `jellyseerr:5055`, `gluetun:8000`, `victoriametrics:8428`, `piper:10200`, `audiobookshelf:13378`, `runner01:8999`, `gotosocial:8085` (VPS). Check first whether anything uses the published port directly: VictoriaMetrics and Piper are likely consumed by IP or by Home Assistant (Piper over the Wyoming protocol on `10200`), so grep the inventory and HA config before dropping.
- [ ] **6.3 Bind the survivors tighter.** Where a port must stay published but is only used by one host or the tailnet, bind it to that address instead of `0.0.0.0` (the same approach `opencode` already uses for `100.80.1.23:4096`).
- [ ] **6.4 Re-check the `runner01` cache server on `8999`.** `roles/composition-gitea-runners/templates/config.yaml` points job containers at the Tailscale address for the cache; confirm the bind is required and restrict it.

**Verification:** Port scan of each host from the LAN shows only the intended listeners (`ss -ltn` through a Semaphore job; no scanning tools needed).

---

## Phase 7: Shrink and enforce the edge

- [ ] **7.1 Management network.** Move `watchtower`, `homepage`, `runner01`, `github2karakeep`, `logtide-agent` and `opencode` onto `mgmt` and off `guineanet`. Traefik stays on `guineanet`. (Pilot in Phase 3.1 covers watchtower on two hosts.)
- [ ] **7.2 Allowlist.** Write the intended `guineanet` membership per host to a file under `inventory/` (or the lint config). Anything else on the edge is a finding.
- [ ] **7.3 Promote the Phase 3.3 lint check from warning to failing**, so a new composition cannot attach itself to the edge by copy-pasting the old template.
- [ ] **7.4 Move to Model B composition by composition** if D1 calls for it: give each edge service a `<composition>_net`, attach Traefik to each, and remove it from `guineanet`. Start with the compositions that have the most distinct trust levels (storage). Until Traefik is the *only* member common to two compositions, the "everything else goes through Traefik" goal is not met.
- [ ] **7.5 Decide the rename** of `guineanet` (D2). Do it only if Model B is complete; a rename is a flag-day change across all templates and `group_vars`.
- [ ] **7.6 Recurring audit.** Re-run the Phase 0 collector monthly (or from Semaphore) and diff against the allowlist; alert on drift.

---

## Phase 8: LAN protocols and the host-network exception

These do not depend on Docker networks and can run in parallel with Phases 4–7 once Phase 1 is done.

- [ ] **8.1 MQTT.** Replace `allow_anonymous true` (`roles/composition-mqtt/files/mosquitto.conf`). Create per-client credentials for Home Assistant, Zigbee2MQTT, OwnTracks recorder, `system-mqtt2cmd`, and ESPHome devices. Provision them through 1Password Connect like other secrets. Roll clients over one at a time, then add a TLS listener and migrate. Only then stop publishing `1883` on `0.0.0.0`.
- [ ] **8.2 Syslog.** `system-logtide-syslog` sends UDP plaintext to `logtide.<domain>:514`. Move to TLS syslog (rsyslog `gtls` to a TLS-capable listener) or ship via the existing HTTPS agent path. Then stop publishing `514` on storage.
- [ ] **8.3 Malcolm services.** `apple-reminders/contacts/calendar-server` (4100–4102), Ollama (11434) and Conduit (`ws://…:8765`) carry bearer tokens over plaintext HTTP/WS. Put a local TLS terminator on Malcolm (Caddy or Traefik via the Homebrew install already used) with the wildcard certificate, and change the `gateway`, `gatus` and `hermes-jarvis` URLs to `https://`/`wss://`. Note: the Traefik `ollama` provider on camina already fronts Ollama with TLS; the others have no equivalent.
- [ ] **8.4 Host-network containers** (`homeassistant`, `esphome`, `matter`, `watchyourlan` on homebrain). Docker networks cannot segment them. Add host firewall rules (UFW, in `system-security` or a new role) limiting what can reach their listening ports, and document them as an explicit trust zone. Evaluate whether `privileged: true` on `esphome` and `homeassistant` can be narrowed to specific `devices:` and capabilities.
- [ ] **8.5 Egress policy.** Decide whether host-level egress filtering is in scope (survey F10). If yes, it is a separate plan; Docker networks only stop lateral movement, not exfiltration.

---

## Phase 9: Clean-up and documentation

- [ ] **9.1** Update `roles/composition-common/README.md`, `roles/composition-reverseproxy/README.md`, `roles/system-docker/README.md` and each multi-service composition's README to describe the new networks.
- [ ] **9.2** Add an ADR in `docs/adr/` recording the network model chosen (D1) and why.
- [ ] **9.3** Update `CONTEXT.md` with the terms *edge network*, *internal network* and *management network*.
- [ ] **9.4** Remove stale `host_vars` for decommissioned hosts (`randolph`, `norman`) or mark them clearly, so a future survey does not report phantom compositions.
- [ ] **9.5** Remove the temporary dual-membership and any shims added during Phase 4.
- [ ] **9.6** Re-run the survey and publish a "before/after" table against the Phase 0 baseline.

---

## Sequencing and dependencies

```
Phase 0 ─┬─> Phase 1 (Docker API)  ──────────────────────────────┐
         └─> Phase 2 (prereqs) ─> Phase 3 (pilot) ─> Phase 4 ─┐   │
                                                              ├─> Phase 7 ─> Phase 9
                                   Phase 5 (links) ─> Phase 6 ┘   │
                         Phase 8 (LAN protocols; after Phase 1) ──┘
```

- Phase 1 has no dependency on the network work and should ship first.
- Phase 5 must precede Phase 7 (the edge cannot shrink while links depend on it) but can overlap Phase 4.
- Phase 6 depends on Phase 5.5 (homepage → gluetun) for `gluetun:8000`.
- Phase 8 items are independent of each other.

## Risks

| Risk | Mitigation |
|---|---|
| Traefik routes to the wrong IP once a service has two networks | Task 2.1 before any dual-homing; `traefik.docker.network` label on every dual-homed edge service |
| Docker restart in Phase 1/2 takes down every container on a host | Quiet window; smallest hosts first; camina last; Gatus watching |
| Nightly Semaphore run reverts a manual change, or deploys a half-finished one | Develop on a branch; use `core (local)` to test; merge only verified changes; pause the schedule for risky tasks |
| Camina breaks and Semaphore cannot deploy the fix | Keep an Ansible-from-laptop path documented; do camina outside nightly windows |
| An `internal: true` network blocks a service that needs egress (model downloads, webhooks, feeds) | Survey section 6 marks which services need egress; verify with a real action (not just startup) after each step |
| Apps reject the new `Host` header or certificate when links move to HTTPS | Check `ALLOWED_HOSTS`/trusted proxies/CA trust per link in Phase 5; keep the old path until verified |
| MQTT credential rollout strands ESPHome devices | Add the authenticated listener alongside the anonymous one first; migrate clients; remove anonymous last |
| The VPS (public) is the one host not live-surveyed | Complete task 0.4 before touching it; migrate it after storage |
| Address pool overlaps the LAN, Tailscale or libvirt | Choose and verify D6 before Phase 2.2 |

## Definition of done

- Docker TCP API is not reachable from the LAN or from any container on any host.
- `docker network inspect guineanet` on every host matches the allowlist; no database, cache or internal worker is a member.
- No composition reaches another composition by container name; all such calls use `https://<service>.<domain>` through Traefik.
- No plaintext-published port remains unless it is on the documented "required" list.
- MQTT requires authentication.
- The lint check fails a PR that attaches a new data-tier service to the edge.
- The Phase 0 collector, re-run, matches the allowlist.

## Out of scope

- Kubernetes/Flux cluster (marked experimental in `AGENTS.md`).
- Host-level egress filtering (decision in task 8.5).
- Tailscale ACL tightening (currently allow-all; related, but a separate project).
- Rotating secrets that were reachable over the flat network; do that if the review finds evidence of misuse.
