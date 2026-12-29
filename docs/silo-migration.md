# Migrating storage's media servers to Silo

Silo (`composition-silo`) replaces `composition-jellyfin` and
`composition-audiobookshelf` on `server-64gb-storage`. The old roles and their
data stay in place so the change can be reversed.

The two hostnames do not change: `jellyfin.<domain>` and
`audiobookshelf.<domain>` keep their DNS records and move to Silo's compatible
endpoints. `silo.<domain>` is added for the web app.

> **Push this before the next nightly run.** Playrunner deploys GitHub `main`,
> not the local checkout. A cutover applied by hand and left unpushed is
> reverted that night. Either push/merge the change first, or pause storage's
> schedule (`enabled: false`) and deploy the playrunner composition until it is.

## What moves, and what does not

| Data | Moves? | Notes |
| ---- | ------ | ----- |
| Watched state, resume points, last-watched | Yes | Jellyfin history import, matched by IMDb/TMDB/TVDB |
| Watchlist, favourites | Yes | Part of the same import |
| Play counts | No | [Silo #3091](https://github.com/Silo-Server/silo-server/issues/3091); several plays collapse to one |
| Accounts and passwords | No | Jellyfin's PBKDF2 hashes cannot become Silo's bcrypt hashes. Create Silo accounts and issue resets |
| Library permissions | No | By design; re-grant access in Silo |
| Ratings and collections | No | Not part of the history import |
| Audiobookshelf listening progress | No | Silo has no Audiobookshelf history import. The old data is retained for rollback |
| Media files | — | Not copied; Silo reads the same `shared_media_path` |

Silo builds its own catalog with TMDB/TVDB metadata. It does not inherit
Jellyfin's metadata database, so check the unmatched list after the first scan
and fix matches before re-running an import.

## Before starting

No secret has to be provisioned by hand: the role generates `SECRET_KEY` on
first run and keeps it at `/fastpool/compositions/silo/.secret_key`, inside the
same `high`-policy dataset as the database. If you would rather hold it in
1Password, create `App - Silo` with
`ansible-playbook playbooks/utility/provision-secrets.yaml -e subject=silo` and
set `composition_silo_secret_key` to the `onepassword_connect` lookup in the
host vars.

Optionally take a ZFS snapshot of the two old composition datasets. The cutover
only removes containers, so their bind-mounted data survives either way.

## Cut over

The old containers own ports 8096 and 13378 and the same Traefik Hosts, so they
must be removed before Silo starts. Do the whole sequence in one window; the
nightly Playrunner run deploys whatever is in `compositions:` and can otherwise
land between two steps.

1. Deploy Silo. The role stops the old Jellyfin and Audiobookshelf containers
   first; their config, databases and the media are kept for rollback:

   ```bash
   ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml \
     --tags composition -e target_composition=silo
   ```

2. The role creates the first administrator, the default profile, the
   libraries whose folders exist, and the accounts in
   `composition_silo_users`. It creates `charlie` with the password already in
   `Infra - Jellyfin (charlie)` in 1Password; add more entries for other people.
   Each account gets its own default profile and sees all libraries.

   Sign in as `admin` with the password in
   `/fastpool/compositions/silo/.admin-password`:

   ```bash
   ssh server-64gb-storage 'cat /fastpool/compositions/silo/.admin-password'
   ```

   The automation API key is in
   `/fastpool/compositions/silo/.admin-api-key`. Charlie's password is not
   written to the host.

   The job log lists the host media folders, the libraries it created and the
   accounts that now exist. The library defaults are `movies`, `shows`,
   `youtube`, `audiobooks` and `books` under `shared_media_path`; adjust
   `composition_silo_libraries` in the host vars if your layout differs.

3. Check the addresses:

   - `https://silo.<domain>` — Silo web app.
   - `https://jellyfin.<domain>` — Jellyfin-compatible endpoint. The role
     starts the **Jellyfin web player** build automatically; if it failed,
     install or retry it under Admin > Integrations > Compatibility. The build
     needs about 4.5 GB of free memory and several minutes.
   - `https://audiobookshelf.<domain>` — Audiobookshelf-compatible API for
     listening apps, not a web UI.

   The public URL, local address and both compatibility endpoints are set from
   the role's environment file; no admin-page changes are needed.

## Import history from the retained Jellyfin data

The role can automate the one-time import. Set
`composition_silo_history_import: true` in the host vars and deploy the Silo
composition. For the default user `charlie`, it finds a working credential from
the retained Jellyfin database's existing API keys (falling back to the root
login in `Infra - Jellyfin (root)`), starts that configuration in a temporary
container, creates the Silo source and mapping, runs the import, reports the
counts, then removes the temporary container and source. The imported history
stays. Set the flag back to `false` afterwards.

Charlie's import ran on 2026-12-06: 2,378 source records, 2,276 matched, 2,273
history rows created and 3 favourites, with 102 unmatched. Of those, 95 were
shows Silo could not identify by TMDB/IMDb/TVDB ID (the `rspsupply` YouTube
entries), 4 were episodes absent from the Silo library, 2 had no episode
number in Jellyfin, and 1 had no matching library item. Re-scan the libraries
and re-run if those matter. The flag is off, so the nightly run does not repeat
the import.

The manual equivalent follows. Jellyfin does not have to be serving users for
this; its database is still in
`/fastpool/compositions/jellyfin/config/config`. Start a temporary copy on a
spare port, import from it, then remove it.

1. Start Jellyfin attached to the shared Docker network and published on
   `18096`:

   ```bash
   docker run -d --rm --name jellyfin-import \
     --network guineanet \
     -p 18096:8096 \
     -e TZ=Europe/Berlin \
     -e PUID=1000 -e PGID=1000 \
     -v /fastpool/compositions/jellyfin/config/config:/config \
     -v /fastpool/compositions/jellyfin/config/cache:/cache \
     -v /slowpool/shared/media:/data \
     jellyfin/jellyfin:12.4
   ```

2. Open `http://192.168.1.116:18096`, sign in as the Jellyfin administrator,
   and create an API key under **Dashboard > API Keys**.

3. In Silo, open **Admin > Users > History Import**, add a Jellyfin server at
   `http://192.168.1.116:18096` with that API key, discover the users, map each
   to a Silo account **and profile**, and run the imports.

   Each person can instead use **Settings > History Import** in Silo with their
   own Jellyfin credentials against the same address.

4. Check a few titles' watched state and resume point, and review the unmatched
   count. Fix metadata matches and re-run if needed.

5. Remove the temporary server; the data stays on disk:

   ```bash
   docker rm -f jellyfin-import
   ```

## Seerr

Seerr (the renamed Jellyseerr, redeployed from scratch) connects to the old Jellyfin server. Re-point it at
`https://jellyfin.<domain>` with a Silo API key. Silo's
[Seerr notes](https://siloserver.org/docs/third-party-access#seerr) explain its
limits: it can connect, but Silo does not report a Jellyfin administrator.

## Rollback

The old roles, compose files, config, databases and media are untouched.

1. Stop Silo so it releases ports 8096/13378 and its Traefik routers:

   ```bash
   ssh server-64gb-storage 'cd /fastpool/compositions/silo && docker compose down'
   ```

2. In the host's `compositions:` list, replace `silo` with `jellyfin` and
   `audiobookshelf`, then deploy:

   ```bash
   ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition
   ```

3. `jellyfin.<domain>` and `audiobookshelf.<domain>` resolve exactly as before,
   because the DNS labels never changed.

Silo's data stays at `/fastpool/compositions/silo`. Adding `silo` back to the
list later starts it with the history it already imported.
