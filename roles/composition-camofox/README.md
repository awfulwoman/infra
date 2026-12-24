# Camofox

Anti-detection headless browser for AI agents: a REST API over
[Camoufox](https://camoufox.com) (a Firefox fork with C++-level fingerprint
spoofing), built by [jo-inc/camofox-browser](https://github.com/jo-inc/camofox-browser).
Intended for agents (Hermes, or anything reaching the Docker network) to browse
sites that block naive Playwright instances. Cookies for authenticated browsing
live in `config/data/cookies/`, which is backed by a `policy: low` ZFS snapshot
on this host's `compositions/camofox` dataset.

## Endpoint

`https://camofox.{{ domainname_infra }}` (internal DNS via `composition_dns_subdomains`,
TLS via Traefik). Every route except `/health` requires
`Authorization: Bearer <access key>` (`CAMOFOX_ACCESS_KEY`). The cookie-import
endpoint requires the same key (`CAMOFOX_API_KEY` names it upstream); both come
from the single field in 1Password (`App - Camofox`, `access key`).

`/health` is the health endpoint. The generated OpenAPI specification is at
`/openapi.json`, interactive docs at `/docs`.

## Variables

| Variable | Default | Description |
|---|---|---|
| `composition_name` | `camofox` | Also names the container |
| `composition_dns_subdomains` | `camofox` | The single Traefik subdomain |

The access key is read at deploy time from the 1Password item `App - Camofox`,
field `access key` (`onepassword_connect` lookup in `tasks/main.yaml`). The
access key rotates the procedure's usual way (`onepassword.py apply` with
`generate: always`), then the deploy of this composition re-renders the env
file and the `Restart Camofox` handler puts the new key live with the
container restart a compose up does not do on an env-file change (infra#627).
Consumers (the Hermes env delivery, the opencode `system_opencode_camofox`
env file) pick the new key up with their own deploys.

## Data

```
<compositions dataset>/camofox/config/data   -> /root/.camofox in the container
```

Upstream creates `cookies/`, `uploads/`, `profiles/` and `traces/` (persisted
session state) inside it on start. Cookie files are Netscape-format exports
placed there by hand, then imported through the API.

## Non-obvious decisions

- **Pinned image** `ghcr.io/jo-inc/camofox-browser:1.19.0`: upstream publishes
  one image per GitHub release (multi-arch), so Renovate can track it. `:latest`
  from third parties has broken us before.
- **The published image runs as root.** Upstream hardens its local-build
  `Dockerfile` (uid 1000, `g=u` groups), but the registry image is built from
  `Dockerfile.ci`, which has none of that; its data root is `/root/.camofox`,
  and the bind mount follows that. Check whether a newer upstream version
  changed `Dockerfile.ci` before assuming the mount point.
- **`shm_size: 2g`**: Firefox needs more shared memory than Docker's 64 MB
  default; upstream's Makefile uses the same value for `docker run`.
- **Healthcheck** targets `/health` with `curl`, which the image installs; a
  TCP probe alone would not tell the server state apart.
- **Telemetry off** (`CAMOFOX_CRASH_REPORT_ENABLED=false`): upstream's
  anonymized crash reports have little value in a private deployment.
- **Browser fingerprint OS stays `linux`** (the default). Upstream notes some
  bot managers reject Linux fingerprints; set `CAMOFOX_OS=windows` in
  `environment_vars.j2` when a target needs it.

## Deploy

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=camofox
```

First run needs the 1Password item provisioned by
`playbooks/utility/provision-secrets/camofox.yaml`.
