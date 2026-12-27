# Silo

[Silo](https://siloserver.org) is the self-hosted media server on storage. It
serves films and series from the shared media path, and exposes
Jellyfin-compatible endpoints so existing client apps keep their addresses. An
optional Audiobookshelf-compatible endpoint is controlled by
`composition_silo_audiobookshelf_enabled`; with the flag false — the state the
storage host runs since the December 2026 rollback — audiobooks are served by
the standalone composition-audiobookshelf again.

The role runs Silo's omnibus image: the server, PostgreSQL with pgvector and
Redis in one container. Meilisearch is off.

## Ports

| Host port | Container port | Serves |
| --------- | -------------- | ------ |
| `8090` | `8080` | Silo web app, native API and native apps |
| `8096` | `8096` | Jellyfin-compatible apps and the Jellyfin web player |
| `13378` | `13378` | Audiobookshelf-compatible listening apps (only while `composition_silo_audiobookshelf_enabled` is true) |
| `8094/udp` | `8094/udp` | Direct connections advertised by the engine |

`8096` and `13378` are the ports the retired Jellyfin and old Audiobookshelf
compositions published, so clients configured against `<host>:<port>` keep
working. Override the port variables only if something else owns those ports.

## DNS and Traefik

The role declares `silo` and `jellyfin` DNS labels, plus `audiobookshelf` while
`composition_silo_audiobookshelf_enabled` is true. `jellyfin` and
`audiobookshelf` are the names the retired/old compositions used, so the DNS
records do not change when the roles swap behind them. Traefik routes:

- `silo.<domain>` to the web app on 8080
- `jellyfin.<domain>` to the Jellyfin-compatible endpoint on 8096
- `audiobookshelf.<domain>` to the Audiobookshelf-compatible endpoint on 13378
  (only with the flag true)

`audiobookshelf.<domain>` is an API for listening apps, not a web UI. Browse
audiobooks in the Silo web app — or in the standalone Audiobookshelf web app
again when the flag is false.

## Audiobookshelf compatibility

`composition_silo_audiobookshelf_enabled` defaults to `true` to preserve
previous behaviour. Set it to `false` to retire the ABS-compatible endpoint and
return audiobooks to the standalone `composition-audiobookshelf`: the host
stops publishing port `13378`, Traefik loses the `silo-audiobookshelf` router
and `audiobookshelf.<domain>` re-enters the zone through the standalone
composition's DNS claim.

The flag drives three rendered lists (see `plugins/filters/abs_compat.py`):

- `composition_silo_dns_subdomains` — the DNS labels the composition claims
  (from `composition_dns_subdomains`, minus `audiobookshelf` with the flag
  false). The `composition_dns_subdomains` lookup reads the declared list as
  plain YAML, so a host that disables the endpoint pins this rendered list on
  its `silo` entry in `compositions:` instead; `silo_abs_subdomains` keeps the
  drop rule identical for both consumers.
- `composition_silo_libraries` — provisioning skips the `Audiobooks` library
  with the flag false (an existing Silo Audiobooks library is left in place).
- `composition_silo_predecessors_to_retire` — the teardown never stops a
  resurrected `audiobookshelf` project when the flag is false; see below.

Silo's own admin, API key and user provisioning in `tasks/provision.yaml` is
not part of the ABS-compatible surface and stays on in both flag states: those
accounts serve films and series, and the standalone Audiobookshelf keeps its
own preserved `.admin-password` and `.admin-api-key`.

The role stops the compositions named in
`composition_silo_predecessors_to_retire` (`jellyfin` and `audiobookshelf` by
default, with `audiobookshelf` dropped while the flag is false) before starting
Silo: they own ports 8096 and 13378 and the same Traefik Hosts.
`docker compose down` keeps their bind-mounted config and the media, so a
rollback only needs the old composition added back to the host's list. Set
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

`{{ composition_config }}` must keep the execute bit for “others”. The
container’s PostgreSQL account is neither the owner nor the group of the
bind-mounted `/config`, so without it the server cannot traverse into
`/config/postgres`. It keeps running on open descriptors, then fails with
`could not stat data directory: Permission denied` the next time it
reinitializes, and the s6 restart fails on `/config/.postgres.lock` for the same
reason. The image sets `/config` to `0755 root:root` on every start;
`composition_silo_config_mode` keeps the role at `0755` so it never removes that
bit. The role still clears a stale `/config/.postgres.lock` before starting as a
safety net.

## Hardware transcoding

On each run the role checks `/dev/dri/renderD128` and `renderD129`. If a render
node exists, it passes `/dev/dri` and that node's group into the container and
sets `SILO_HW_ACCEL` to `auto` with `SILO_HW_DEVICE` pointing at the node. The
job log prints the detected CPU, render device and whether hardware
transcoding is enabled.

Set `composition_silo_hw_accel` to `qsv` for Intel Quick Sync, `vaapi` for
Intel/AMD VA-API, or `none` to force software transcoding. Without a render
node the role stays software-only; the iGPU must be enabled in the host's
firmware and its driver loaded for `/dev/dri` to appear.

Set `composition_silo_hw_test: true` to have the job log print Silo's hardware
inventory: the resolved backend, the verified backends and the transformation
names it validated.

Set `composition_silo_transcode_test: true` to run a five-second `h264_qsv`
encode as the Silo user and root, plus an HEVC→H.264 Quick Sync transcode with
`ffprobe` codec checks, and print the results.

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

## Configuration

Silo has no configuration file for the owner, libraries or compatibility
settings, but it exposes the native `/api/v2` API. After the container starts,
the role:

- sets `SILO_SERVER_NAME`, `SILO_PUBLIC_URL`, `SILO_LOCAL_URL`,
  `SILO_JELLYFIN_ENABLED`, `SILO_JELLYFIN_PUBLIC_URL`,
  `SILO_JELLYFIN_SERVER_NAME`, `SILO_AUDIOBOOKSHELF_ENABLED` and
  `SILO_SIGNUP_ENABLED` in `.environment_vars`, plus `SILO_CONFIG_FILE` while
  `composition_silo_oidc` is true and the `SILO_SMTP_*` set while
  `composition_silo_smtp` is true;
- creates the first owner with `POST /api/v2/auth/setup` and marks the setup
  wizard complete;
- creates an admin API key for later runs;
- creates the libraries in `composition_silo_libraries` whose host paths
  exist;
- creates the accounts in `composition_silo_users` that do not exist yet,
  with all libraries visible;
- starts the Jellyfin Web build when the compatibility status says it is
  missing or failed.

The generated admin password is in `{{ composition_root }}/.admin-password`
and the automation API key in `{{ composition_root }}/.admin-api-key`, both
mode `0600`. Copy both to 1Password. Sign in as `admin`, then change the
password in the UI; later Ansible runs use the API key, not the password. If
the key is revoked, set `composition_silo_admin_api_key` or replace the file.

`composition_silo_users` contains `charlie` by default, with the password read
from the existing `Infra - Jellyfin (charlie)` item in 1Password. The password
is sent to Silo and never written to the host. An existing username is left
alone, including its password; add entries for other people, each with a
literal `password` or a `onepassword_connect` lookup.

`composition_silo_libraries` defaults to `movies`, `shows`, `youtube`,
`audiobooks` and `books` under `shared_media_path`, with the `audiobooks`
entry dropped while `composition_silo_audiobookshelf_enabled` is false. A
missing folder is skipped, and the job log lists the folders that are actually
present, so adjust the list if the layout differs.

Watch-history import still needs the old Jellyfin API key or credentials. The
API endpoints exist; the role does not hold those secrets.

## Watch history import

Set `composition_silo_history_import: true` to run a one-time Jellyfin import
for `composition_silo_history_import_user` (`charlie` by default). The role
finds a working credential from the retained Jellyfin database's existing API
keys, falling back to the root login in `Infra - Jellyfin (root)` in 1Password,
starts that configuration in a temporary container, creates the Silo source and
mapping, runs the import and reports the counts. It then removes the temporary
container and source; the imported history stays. Set the flag back to `false`
after the run.

The retained Jellyfin config is at
`/fastpool/compositions/jellyfin/config/config` (the old role nested it under
its composition config directory), and the cache is at
`/fastpool/compositions/jellyfin/config/cache`.

## Outgoing mail (SMTP)

Set `composition_silo_smtp: true` and Silo sends invitations, password resets
and notification emails through the personal mailbox (`mail_account_personal`,
the same login nullmailer, Gatus, Grafana and Karakeep use): `smtp.<domain>`
port 587, STARTTLS, with the mailbox login as the From address. The role
writes `SILO_SMTP_*` into `.environment_vars` (mode `0600`; the password comes
from 1Password at deploy time). Silo reads them at start, so a changed value
needs the container recreated, which the role does when the file changes. The
fields on **Admin > Integrations > Email** then show as read-only, "Set by
SILO_SMTP_* in the server's environment".

Override `composition_silo_smtp_host`, `_port`, `_security` (`starttls`, `tls`
or `none`), `_user`, `_password`, `_from_address` and `_from_name` to use a
different relay. The environment only configures the connection: send a test
email from **Admin > Integrations > Email** after the first deploy, and check
that the **Email** channel is on under **Admin > Integrations > Notifications**.
Emails link back through the Public URL, which the role already sets.

## Recommendations and embeddings

Set `composition_silo_embeddings: true` to give Silo an embedding model for
**For You** rows and semantic search. The role:

- declares an OpenAI-compatible provider (`composition_silo_embeddings_provider_id`,
  `ollama-malcolm`) under `ai_providers` in the deployment document, pointing
  at `composition_silo_embeddings_base_url` (default `llm_default_openai_uri`,
  Ollama on malcolm through Traefik; no key);
- sets `SILO_RECOMMENDATIONS_ENABLED`, `SILO_RECOMMENDATIONS_PROVIDER` and
  `SILO_RECOMMENDATIONS_MODEL` (`composition_silo_embeddings_model`,
  default `nomic-embed-text`, 768 dimensions) in `.environment_vars`.

The provider, model and enable switch then show as read-only on
**Admin > Integrations > Recommendations**; the provider is read-only on
**Admin > Integrations > AI Services**. Silo does not start if the provider is
not connected or does not serve embeddings, which is the check that the
declaration works. The deployment document is shared with single sign-on: it
is rendered and mounted when either `composition_silo_oidc` or
`composition_silo_embeddings` is on, and each owns only its own section.

**The model locks after the first successful embedding.** Changing it later
means "Reset embeddings", which deletes every embedding, personal
recommendation row and taste profile. The model must be pulled on malcolm
(`system_ollama_models`); `embeddinggemma` is pulled there but does not load on
that Ollama, so `nomic-embed-text` is the working choice.

After the first deploy, in **Admin > Integrations > Recommendations**: choose
**Check Connection** (it must report 768 dimensions), then in **Job status**
run **Embeddings**, and once it finishes **Taste Profiles**, **Co-Watch
Matrix** and **Recommendations**, in that order.

## Request servers (Radarr and Sonarr)

Silo's own requests (Admin > Requests) hand approved titles to Radarr and
Sonarr through a plugin. Set `composition_silo_requests: true` and the role,
through Silo's admin API (`tasks/requests.yaml`):

1. switches on the **Approved community** plugin catalog: the Sonarr/Radarr
   request plugin, `silo.requests.arr`, is published there rather than in
   Silo's own catalog. Community plugins are third-party code reviewed by Silo's
   maintainers, and the plugin handles the Radarr and Sonarr API keys. Turning
   the catalog on lists every approved community plugin and installs none;
2. installs `silo.requests.arr` at `composition_silo_request_plugin_version`
   (pinned) with update policy `notify`: Silo reports newer releases and the
   pin is bumped deliberately;
3. creates one request server per entry of `composition_silo_request_servers`
   (Radarr takes movies, Sonarr series), with the app's root folder and
   quality profile.

Radarr and Sonarr run in `composition-downloads` on the same host and Docker
network, so Silo reaches them as `http://radarr:7878` and `http://sonarr:8989`.
Their API keys are read from each app's `config.xml` (under
`composition_silo_arr_config_root`) and sent to Silo once, at creation; they
are not printed or kept by the role. `root_folder` is the path the app itself
sees (`/data/movies`, `/data/shows`) and `quality_profile` is the name of one
of its profiles (default `HD-1080p`). The play fails, listing what the app
has, when either does not exist.

A server whose name already exists is never edited, so changes made in the
admin UI stick. To change one from here, delete it in Admin > Requests >
Settings > Servers and deploy again. With one Radarr and one Sonarr, the
default **Standard** routing needs no rules. The read-only
`playbooks/utility/silo-request-servers-inspect.yaml` prints the request
settings, installed plugins, existing servers and what Radarr/Sonarr offer.

## TV channels

Silo's scheduled TV channels play library movies and episodes together, in the
order a rule gives. Set `composition_silo_tv: true` and list channels in
`composition_silo_tv_channels`; the role turns TV on (`PATCH /admin/tv/settings`,
scheduled channels only: live tuner channels stay off) and creates each channel
once, by name, with its schedule rule, through the admin API
(`tasks/tv-channels.yaml`). Before creating, it counts what the rule selects
without storing anything and refuses to create a channel that selects fewer than
`min_titles` titles. An existing channel is left alone, so edits in the admin UI
stick; delete it there to have it recreated.

**Needs a newer Silo than the pinned build.** The TV API was added upstream on
2026-12-26; `composition_silo_image` (`build-3332`, early December) answers 404,
so the role skips the channels with a message until the image is bumped to a
build from that day or later (build-3872 is the first). Bumping runs database migrations: take the
pre-update backup Silo documents first (Update Silo safely).

A channel is **linear**: it loops a schedule and viewers tune in at the current
point. It is not an on-demand list, so nobody picks an episode or resumes where
they stopped. Silo's collections cannot do that job because a collection holds
one kind of title, and a manual one holds movies and whole series, never
episodes.

The Stargate channel in `server-64gb-storage`'s host vars uses a filter, not a
list: `title contains stargate` over movies and series, ordered `oldest_first`
(release date for a movie, air date for an episode), so the films fall between
the right episodes. New Stargate titles join at the next hourly schedule build,
and specials (season 0) are left out. Access stays at Silo's default
(everyone); child profiles need a grant.

## Image pin

`composition_silo_image` is pinned to an ordered `build-N` tag because Silo is
pre-1.0 and `latest` moves with every build. Bump it deliberately and read the
release notes; database migrations run automatically on start.

Renovate watches the pin (a regex manager in `renovate.json` reads
`composition_silo_image`) and keeps **one** pull request open, on the branch
`renovate/silo-server-build`, moved to the newest build as new ones appear. The
build number counts as a major version, so the PR is never merged
automatically: Silo cuts about 25 builds a day and migrations only go forward.
Before merging, read what changed since the pinned build, and remember the
update restarts Silo for about a minute (longer when a migration runs). Silo
backs the database up before it migrates, unless nightly backups are off
(Admin > Server > Backups; see Silo's "Update Silo safely").

## Migration and rollback

See [docs/silo-migration.md](../../docs/silo-migration.md) for the cutover from
Jellyfin and Audiobookshelf, what data does and does not move, and how to roll
back using the retained composition data. The Jellyfin side stays retired; the
Audiobookshelf side was rolled back in December 2026 through the
`composition_silo_audiobookshelf_enabled: false` state documented above, with
the standalone composition re-claiming its DNS name and starting again from its
preserved compose data.

## Single sign-on (Authentik)

Silo signs people in with the official **OpenID Connect Sign-in** plugin,
installed and bound by a [deployment document](https://siloserver.org/docs/provision-plugins)
(`SILO_CONFIG_FILE`) instead of the admin UI. Set `composition_silo_oidc: true`
to enable. The document matters because a plugin configured in the UI reports
a numbered installation callback that an Authentik application cannot be
registered against in advance; the document pins the **stable** callback.

The document (rendered to `{{ composition_root }}/deployment.yaml`) declares:

- the plugin `silo.auth.oidc`, unpinned: the current catalog release, on the
  installation's update policy (the image itself stays deliberately pinned);
- issuer `{{ authentik_url }}/application/o/silo/` and client id `silo`,
  both derived from the app's `authentik_oidc_apps` entry
  (`composition_silo_oidc_app`);
- the client secret at `/run/secrets/oidc-client-secret`, referenced with
  `fromFile` — Ansible writes it to `{{ composition_root }}/.oidc-client-secret`
  (mode `0600`) at deploy time, and it is never kept in the repository;
- `auto_provision: true`: an account is created on first sign-in, in the user
  role, one per Authentik account.

The document names no access groups: every account in this Authentik is
created by the owner, and Silo's roles are managed inside Silo. The `admin`
break-glass account keeps password sign-in for when Authentik is down
(Silo only turns password sign-in off where the setup chooses to).

To bring it up:

1. Add the matching `silo` entry to `authentik_oidc_apps` with the stable
   redirect URI `https://silo.{{ domainname_infra }}/api/v2/auth/oauth/callback`
   (both sides read the same entry, so they cannot drift).
2. Provision the client secret (the user holds the write token):

   ```bash
   ansible-playbook playbooks/utility/provision-secrets.yaml -e subject=authentik-silo
   ```

3. Deploy: one run of the storage host's compositions covers both `authentik`
   (renders the application, provider and signing key) and `silo` (install
   and bind the plugin).

The first person to open `silo.{{ domainname_infra }}` sees a **Sign in with
authentik** button; household members end up with one Silo account each, plus
profiles underneath for shared devices.

An existing Silo account that predates the provider is not taken over by a
first sign-in: Silo refuses it (when the email matches) and asks for an admin
to connect the identity. `playbooks/utility/silo-link-identity.yaml` is that
admin step; its header explains the inputs and the subject formula.

To retire the sign-in, removal of the document alone releases nothing: render
a document holding `plugins: {}` once to release the document's ownership,
then let an administrator disable and remove the plugin in the UI, and set
`composition_silo_oidc: false` for good.
