# composition-tubehaus

Runs [TubeHaus](https://github.com/biolend83/tubehaus) at
`https://tubehaus.{{ domainname_infra }}`: a private YouTube client — the YouTube
layout, with no Google account, no ads and no tracking. Its own library
(subscriptions, history, playlists) lives on the server and every device in the
house shares it, or each account gets its own.

## The three services

| Service | Image | What it is |
| --- | --- | --- |
| `web` | `ghcr.io/biolend83/tubehaus-web` | The pages, plus the Caddy front door. The only service Traefik talks to (port 8080). Caddy sends page navigations to `/srv/web` and everything else to `tubehaus:3010` |
| `tubehaus` | `ghcr.io/biolend83/tubehaus` | The server: YouTube engine, library, live captions (whisper.cpp, baked into the image), saves, watch-together rooms. Port 3010, not published |
| `bgutil` | `brainicism/bgutil-ytdlp-pot-provider` | PO tokens for yt-dlp, which fetches live streams. Shares `tubehaus`'s network namespace, so it has no network of its own |

Upstream's default compose serves the web app from a `web/` directory of a git
checkout behind a bare `caddy:2` container. These are the two published images
instead, so the role needs no clone and Renovate can read both pinned tags.

## Variables

See `defaults/main.yaml`:

- `composition_tubehaus_trusted_proxies`: addresses Caddy accepts
  `X-Forwarded-For` from, `172.16.0.0/12` by default.

## First start

A new server asks how it will be used (just me / family / anyone / no sign-in)
and then makes an account. It wants a 6-digit setup code first, from:

```bash
ssh server-64gb-storage 'docker logs tubehaus 2>&1 | grep -i code'
```

Everything after that is in Settings → Server settings. A value written in
`.environment_vars` wins over the page, and the page shows it as fixed — so the
file stays minimal on purpose.

## Data

`{{ composition_config }}/data` is `/data` in the server: the library,
`config.json`, the subtitle cache and downloaded saves (`HT_DOWNLOAD_DIR=/data/dl`
in the image). Videos are otherwise streamed, never stored, so the directory
stays small.

On storage the dataset uses `policy: high` — the library is the accounts,
subscriptions, history and playlists, which no re-sync can bring back, but it is
not irreplaceable paperwork either.

## Notes

- **WARP is off.** YouTube sees the house's own address, which is what upstream
  recommends for a home connection, and the container then needs no `NET_ADMIN`
  capability and no `warp-data` volume. Turning it on is `HT_WARP=1` plus those
  two things, the way upstream's default compose has them.
- **No healthcheck on `web`.** Upstream declares none, and it only proxies to
  the server, which is healthchecked. A guessed probe that never passes makes the
  container permanently unhealthy, which stops Traefik routing the host at all.
- **`TUBEHAUS_TRUSTED_PROXIES` matters.** Without it every visitor looks like
  Traefik's address to Caddy, so they share one sign-in and one rate limit.
- **Traefik needs no special timeouts here.** Video and live streams are long
  responses; Traefik does not buffer response bodies and its `writeTimeout`
  defaults to unlimited, so the defaults are correct.
- The upstream project has no OIDC entry in `authentik_oidc_apps`. It supports
  single sign-on (`TUBEHAUS_OIDC_ISSUER` and friends), but this role leaves
  sign-in to its own accounts system.

## Deploy

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml \
  --tags composition -e target_composition=tubehaus
```

`--tags composition-tubehaus` matches nothing.
