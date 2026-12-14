# GoToSocial

[GoToSocial](https://gotosocial.org/) is a lightweight, ActivityPub-compatible Fediverse server. It federates with Mastodon and other ActivityPub implementations. This instance is single-user: registration is closed, federation is blocklist mode.

The instance lives on its own public hostname (`gotosocial_domain`, a subdomain of the personal domain — deliberately outside the internal `{{ domainname_infra }}` zone), so `composition_dns_subdomains` is empty here; its DNS record is declared in `infra-public-resources` instead.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `gotosocial_domain` | public hostname (personal domain) | Hostname the instance federates as. **Do not change after first run** — it breaks all federated URIs. |
| `gotosocial_local_account_id` | charlie's account ID | Local account whose media folder is mounted from block storage |
| `gotosocial_instance_account_id` | instance actor ID | Instance-actor media folder, same treatment |

## Ports

| Port | Service |
|------|---------|
| `8085` → `8080` | GoToSocial web UI / API / federation endpoint |

## Data

This composition runs on public01. Only data that must survive goes on the block storage. The rest is on the VM disk and can be rebuilt.

| Path | Where | Purpose |
|------|-------|---------|
| `{{ composition_config }}/config.yaml` | Block storage | Full GoToSocial configuration file |
| `{{ composition_config }}/db` | Block storage (critical) | SQLite database. It holds the account signing keys. |
| `{{ composition_root }}/media/<account id>` | Block storage (critical) | Media of the two local accounts: charlie and the instance actor |
| `gotosocial-media` Docker volume | VM disk | Remote media cache. GoToSocial keeps it for 7 days and fetches it again on demand. |
| `gotosocial-cache` Docker volume | VM disk | Wazero compile cache |

## Design Notes

- `config.yaml` is bind-mounted into the container, so Compose cannot see it change — and GTS only reads it at startup. The role therefore forces a container recreate whenever `config.yaml` changes (`recreate: always`).
- SQLite (WAL mode, 8 MiB cache, 30 min busy timeout) — no external DB required.
- Registration closed (`accounts-registration-open: false`); federation mode blocklist; TLS handled outside GTS (`letsencrypt-enabled: false`).
- Trusted proxies: Docker subnets and Tailscale (`100.64.0.0/10`) — required for correct client IP resolution behind Traefik.
- Pinned to `superseriousbusiness/gotosocial:0.22.3`.

## Integrations

- **Traefik**: the compose file sets only `traefik.enable=true`. Routing and TLS live in `composition-reverseproxy`'s `gotosocial` file provider on public01, which matches the instance hostname by SNI (personal-domain wildcard certificate) and proxies to `http://gotosocial:8080` on the shared Docker network.

## Clean-up after the move from storage to public01

The instance moved from storage to public01 on 2026-10-17. Do these steps when you are sure that the new instance is stable (a few days):

- [ ] On storage, remove the stopped `gotosocial` container and its `/fastpool/compositions/gotosocial` dataset. It holds the old copy of the database.
- [ ] On storage, destroy the snapshot `fastpool/compositions/gotosocial@pre-move-public01`.
- [ ] On public01, destroy the snapshot `fastpool/compositions/gotosocial@pre-split`.
- [ ] On public01, optional: delete the old remote-account folders in `/fastpool/compositions/gotosocial/media/`. Keep only the two local account folders. These are not backed up.
- [ ] On public01, remove the empty `fastpool/sites/gotosocial` dataset.
- [ ] Remove the gotosocial healthcheck for storage.

Do not start the old container on storage. Two live copies with the same signing keys confuse remote servers.

## Deploy

Runs on public01.

```bash
ansible-playbook playbooks/hosts/vps-hetzner-public01/core.yaml --tags composition -e target_composition=gotosocial
```
