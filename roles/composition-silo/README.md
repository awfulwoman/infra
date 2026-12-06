# Silo

[Silo](https://siloserver.org) is the self-hosted media server that replaced
Jellyfin and Audiobookshelf on storage. It serves films, series and audiobooks
from the shared media path, and exposes Jellyfin- and
Audiobookshelf-compatible endpoints so existing client apps keep their
addresses.

The role runs Silo's omnibus image: the server, PostgreSQL with pgvector and
Redis in one container. Meilisearch is off.

## Ports

| Host port | Container port | Serves |
| --------- | -------------- | ------ |
| `8090` | `8080` | Silo web app, native API and native apps |
| `8096` | `8096` | Jellyfin-compatible apps and the Jellyfin web player |
| `13378` | `13378` | Audiobookshelf-compatible listening apps |
| `8094/udp` | `8094/udp` | Direct connections advertised by the engine |

`8096` and `13378` are the ports the retired Jellyfin and Audiobookshelf
compositions published, so clients configured against `<host>:<port>` keep
working. Override the port variables only if something else owns those ports.

## DNS and Traefik

The role declares three DNS subdomains: `silo`, `jellyfin` and
`audiobookshelf`. The last two are the names the retired compositions used, so
the DNS records do not change during the migration. Traefik routes:

- `silo.<domain>` to the web app on 8080
- `jellyfin.<domain>` to the Jellyfin-compatible endpoint on 8096
- `audiobookshelf.<domain>` to the Audiobookshelf-compatible endpoint on 13378

`audiobookshelf.<domain>` is an API for listening apps, not a web UI. Browse
audiobooks in the Silo web app.

The role stops the compositions named in `composition_silo_predecessors`
(`jellyfin` and `audiobookshelf` by default) before starting Silo: they own
ports 8096 and 13378 and the same Traefik Hosts. `docker compose down` keeps
their bind-mounted config and the media, so a rollback only needs the old
composition added back to the host's list. Set
`composition_silo_retire_predecessors: false` only if they are deliberately run
beside Silo on other ports.

The history import runs from a temporary copy of the retained Jellyfin data, so
Jellyfin does not have to stay running.

## Volumes

| Path | Purpose |
| ---- | ------- |
| `{{ composition_config }}` | Silo, PostgreSQL, Redis, plugins and artwork |
| `{{ shared_media_path }}` | Media library, mounted read-only at `/mnt/media` |
| `{{ composition_root }}/transcode` | Temporary transcode output |
| `{{ composition_root }}/download-artifacts` | Prepared offline downloads |

Audiobooks sit at `/mnt/media/audiobooks`; Silo uses the same read-only mount
for every media type.

## Secrets

`SECRET_KEY` encrypts the credentials Silo stores in its database and signs
sessions. By default the role generates one on first run and keeps it at
`{{ composition_root }}/.secret_key` (mode `0600`), inside the `high`-policy
dataset, so it travels with the database snapshots. Keep that file; without it
the database cannot be opened and the server has to start over.

To source the key from 1Password instead, create the item once and set
`composition_silo_secret_key` in the host vars:

```bash
ansible-playbook playbooks/utility/provision-secrets.yaml -e subject=silo
```

```yaml
composition_silo_secret_key: "{{ lookup('onepassword_connect', 'App - Silo', 'secret key') }}"
```

## Image pin

`composition_silo_image` is pinned to an ordered `build-N` tag because Silo is
pre-1.0 and `latest` moves with every build. Bump it deliberately and read the
release notes; database migrations run automatically on start.

## Configuration is in the UI

Silo has no configuration file for libraries, users or metadata providers.
Onboarding, library creation, accounts and compatibility settings are done in
the web app. Ansible owns the container, ports, secrets and DNS; it does not
own Silo's application data.

## Migration and rollback

See [docs/silo-migration.md](../../docs/silo-migration.md) for the cutover from
Jellyfin and Audiobookshelf, what data does and does not move, and how to roll
back using the retained composition data.
