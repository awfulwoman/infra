# Jellyfin

> Retired on `server-64gb-storage` in favour of `composition-silo`; no host
> deploys this role today. The role and its data are kept so a rollback can
> start the old project; see
> [docs/silo-migration.md](../../docs/silo-migration.md) and
> `playbooks/utility/retire-media-compositions.yaml`.

[Jellyfin](https://jellyfin.org) is a free and open-source media server for streaming films, TV shows, music, and photos. The role runs a single `jellyfin/jellyfin` container that publishes port 8096 on the host and is also routed by Traefik at `jellyfin.{{ domainname_infra }}`.

It serves media from `{{ shared_media_path }}`, mounted at `/data`. Set this path per host — typically an NFS or ZFS share; on storage it is `/slowpool/shared/media`.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `shared_media_path` | *(host vars)* | Media library, mounted at `/data` |

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/config` | Jellyfin configuration and database |
| `{{ composition_config }}/cache` | Transcoding cache and image cache |
| `{{ shared_media_path }}` | Media library |

## DNS

Registers subdomain: `jellyfin`
