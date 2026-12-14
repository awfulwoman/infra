# composition-micropub-server

[micropub-server](https://github.com/awfulwoman/micropub-server): our Python Micropub and
IndieAuth server. Publishes posts to the personal site by committing Hugo Markdown to the
site repo on `main`. Replaced the Indiekit composition.

Endpoint: `https://indie.<personal domain>` (public; CNAME in infra-public-resources).
Cut-over steps: `docs/deploy/README.md` in the micropub-server repo.

| Variable | Purpose |
| --- | --- |
| `composition_micropub_server_image` | GHCR image. Default `:latest`, pulled on every run; pin a `sha-` tag to roll back. |
| `composition_micropub_server_publication_url` | The site published to: the IndieAuth identity ("me"). |
| 1Password `App - Micropub Server` › `session secret` | Signs sessions and tokens. |
| 1Password `App - Micropub Server` › `login password hash` | bcrypt login hash. |
| 1Password `External - GitHub` › `micropub-server token` | PAT, Contents read/write on the site repo. |
| 1Password `App - Micropub Server` › `github webhook secret` | Optional; enables `/webhooks/github` for build tracking. Same secret as the GitHub webhook. |
| 1Password `App - GoToSocial` › `micropub-server token` | Optional; enables Mastodon sharing. |

`files/site-micropub.yaml` is a fallback copy of the site's post types; the site's own
`data/micropub.yaml` takes over once committed there.

Data: `{{ composition_config }}/data` (SQLite: tokens, share queue), ZFS policy `low`. Posts live in git.
Check: `docker exec micropub-server micropub-server check`; health at `/health`.
