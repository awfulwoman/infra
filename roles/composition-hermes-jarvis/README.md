# Hermes Jarvis

[Hermes Agent](https://github.com/NousResearch/hermes-agent) is a self-hosted
agent from Nous Research. It runs as a long-lived gateway process with a web
surface (the gateway's own Webapp listener), and drives an LLM over an
OpenAI-compatible API.

This is the "Jarvis" persona - a single dedicated Hermes container, no Hermes
"profiles" involved. See [Why one container per bot](#why-one-container-per-bot)
below for how this came to replace the earlier `composition-hermes-agent`
multi-profile deployment.

Its sibling is [`composition-hermes-nabu`](../composition-hermes-nabu) -
same role shape, different identity/model/MCP config. Not to be confused with
[`composition-jarvis`](../composition-jarvis), an unrelated Telegram "chives"
bot that already owns the `jarvis` composition name and subdomain (same
collision on the `nabu` side, with [`composition-nabu`](../composition-nabu) -
that's how these two ended up as `hermes-nabu`/`hermes-jarvis` rather than
plain `nabu`/`jarvis`).

This role deploys the published multi-arch image
(`nousresearch/hermes-agent`) rather than building from source. Upstream's
`docker-compose.yml` uses `build: .`, `network_mode: host` and a `~/.hermes`
bind mount; none of that fits this repo, so the compose file here is a
rewrite against the same image:

| Upstream | Here | Why |
|----------|------|-----|
| `build: .` | `image: nousresearch/hermes-agent` | No source checkout on the host |
| `network_mode: host` | `{{ default_docker_network }}` | Traefik routes by label |
| `~/.hermes` | `{{ composition_config }}/data` | State lands on ZFS, so snapshots cover it |
| Separate `gateway` and `dashboard` services | One container | The deprecated standalone dashboard stays down; the gateway's Webapp listener (9120) serves the browser UI and the mobile apps, and 8642 serves the API |
| Secrets in `.env` next to the compose file | `.environment_vars` from the vault | Secrets come from the vault, not a file beside the compose file |

## Why one container per bot

`composition-hermes-agent` originally ran `nabu` and `jarvis` as named Hermes
*profiles* inside one container, each with its own Matrix account. That
turned out not to work: every profile in a Hermes container runs as its own
OS process, but all of them are supervised by the same s6 instance and
inherit the **same container-wide environment** - `hermes gateway list`
showed `default`, `nabu` and `jarvis` as three separate PIDs, all reading the
one `.environment_vars` file. Hermes' own env-override layer
(`gateway/config_env.py`, docstring: *"env always wins over config.yaml"*)
then stamps that single shared `MATRIX_*` value over whichever profile's
`config.yaml` says otherwise - so all three profiles ended up authenticating
to Matrix as the same account, regardless of per-profile config.

This is an acknowledged, unfixed upstream bug, not a misconfiguration here:
[nousresearch/hermes-agent#66930](https://github.com/NousResearch/hermes-agent/issues/66930)
("bare profiles inherit Matrix credentials from root `~/.hermes/.env` via
`_apply_env_overrides`") and the broader
[#77464](https://github.com/NousResearch/hermes-agent/issues/77464)
("multi-profile isolation... bleed into every profile's environment") both
describe exactly this. Per-profile gateway processes are also a
**container-only** feature to begin with - `hermes_cli/service_manager.py`'s
systemd/launchd backends raise `NotImplementedError` on
`register_profile_gateway` ("container-only feature"), so bare metal doesn't
sidestep this either: it just can't run more than one profile's gateway at
once, which isn't what a "nabu and jarvis both live simultaneously" setup
needs.

The only reliable isolation boundary Docker (or any OS) actually gives is a
process's own environment - i.e. a separate container per identity. Hence
this role and its `-jarvis` sibling: same underlying image, each with its own
`.environment_vars`, own Matrix account, own subdomain, own Webapp.
Neither uses Hermes' "profiles" feature at all - each container's built-in
`default` profile *is* the bot.

## Model

The agent talks to Ollama on Malcolm over its OpenAI-compatible endpoint
(`llm_default_openai_uri`). Hermes calls any such endpoint the "custom"
provider. `config.yaml` is the only place that carries the model, provider and
base URL - `LLM_MODEL` in `.env` was removed upstream.

**Ollama context length.** Hermes refuses to start on a context window under
64,000 tokens: the system prompt, tool schemas and working conversation state
do not fit in less. Malcolm sets `OLLAMA_CONTEXT_LENGTH: 8192`, which looks
like it collides with that, but it does not - it governs models Ollama loads
and runs itself, and Malcolm currently serves only cloud models
(`gemma4:31b-cloud`, `kimi-k3:cloud`), where Ollama proxies to Ollama Cloud and
the model's own window applies.

The cap does bite if Malcolm is ever given a genuinely local model and this
bot is pointed at it. Raise `system_ollama_env.OLLAMA_CONTEXT_LENGTH` in
Malcolm's host_vars to at least 64000 before doing that.

## Webapp

`composition_hermes_jarvis_webapp: true` turns on the gateway's **Webapp**
listener (`webapp:` in `config.yaml`, port 9120 inside the container, no host
port published). It is the one web surface this role serves: the browser UI
(what Upstream calls the full Hermes Desktop workspace, replacing the
deprecated standalone dashboard) and the Hermes mobile apps, all in the
gateway process. Traefik fronts it at
`{{ composition_dns_subdomains[0] }}.{{ domainname_infra }}`, and the
healthcheck probes the Webapp socket.

### Sign-in

Binding 0.0.0.0 engages Hermes' sign-in gate, which **fails closed**: a
non-loopback Webapp refuses to start without a configured provider.
`composition_hermes_jarvis_oidc: true` configures the bundled `self-hosted`
OIDC provider against [Authentik](../composition-authentik):

- `dashboard.oauth.self_hosted.issuer` is
  `{{ authentik_url }}/application/o/<app>/` and `client_id` is `<app>` itself,
  both derived from `composition_hermes_jarvis_oidc_app`, which names the
  entry in `authentik_oidc_apps` (group_vars/infra/authentik.yaml). Blueprint
  and config cannot drift because they share that one entry.
- The client secret is **not** in `config.yaml`. `tasks/main.yaml` reads the
  entry's `client_secret` into `.environment_vars` as
  `HERMES_DASHBOARD_OIDC_CLIENT_SECRET` (`0600`, `no_log`). The Authentik
  client is confidential, so an unset secret fails the token request.
- The provider registers itself from issuer + client id (env vars
  `HERMES_DASHBOARD_OIDC_ISSUER` / `_CLIENT_ID` are unset here). The
  `dashboard.oauth.provider: self-hosted` key is the upstream docs' marker;
  no code reads it.
- The Authentik app carries an `allowed_group` binding, so only members of
  that group may sign in: every account the IdP admits acts as Jarvis's
  owner, with full agent and terminal access (Hermes cannot inspect IdP
  assignment rules - it logs that warning at every startup).
- The bundled `basic` sign-in plugin is listed under `plugins.disabled`, so a
  `hermes webapp password` inside the container cannot switch sign-in back to
  a shared username and password behind a config rewrite.

Check the gate after a deploy:

```bash
curl -s https://{{ composition_dns_subdomains[0] }}.{{ domainname_infra }}/api/status | jq '.auth_required, .auth_providers'
# true
# ["self-hosted"]
```

### Trusted proxies

`composition_hermes_jarvis_trusted_proxies` (default `172.16.0.0/12`) limits
who may supply `X-Forwarded-Proto` (it sets the `Secure` cookie flag) and
`X-Forwarded-For` (rate limits and audit log entries). Traefik sits in
another container, so it has to be listed - `172.16.0.0/12` is the block
Docker allocates `default_docker_network` from, the same value
composition-tubehaus trusts its Caddy with. Hermes rejects `*`, `0.0.0.0/0`
and `::/0`, and the assert refuses them too.

## Terminal backend

`terminal.backend: local` runs the agent's shell commands inside this
container. The `docker` backend would need `/var/run/docker.sock` mounted,
which gives the agent the host - do not set it here.

## Tools

`composition_hermes_jarvis_mcp_servers` is written verbatim under
`mcp_servers:` in `config.yaml`. Keep bearer tokens out of `config.yaml`: put
a `${ENVVAR}` placeholder in the header and supply the value through
`composition_hermes_jarvis_mcp_env`, rendered into `.environment_vars` (`0600`,
`no_log`).

`composition_hermes_jarvis_disabled_toolsets` is written to
`agent.disabled_toolsets`, applied last. It is **toolset**-granular only:
individual tool names are silently ignored, so to drop `browser_exec` /
`browser_vault_*` you disable the whole `browser` toolset.

## Matrix

`composition_hermes_jarvis_matrix: true` connects the gateway to a Matrix
homeserver as a chat platform - Hermes calls this out as one of 20+ platforms
it supports (Telegram, Discord, Slack, etc. among them; none of those are
wired up here).

`MATRIX_HOMESERVER`, `MATRIX_ACCESS_TOKEN` and `MATRIX_USER_ID` are
mandatory env vars - Hermes's own `required_env` for the platform lists
exactly those three, so leaving any one unset means the platform silently
never starts (no error, just nothing in the logs mentioning Matrix at all).
The access token grants full account access, so it gets the same treatment
as the OIDC client secret. `MATRIX_ALLOWED_USERS` is env-only too - there is no
`config.yaml` equivalent. Only `require_mention`, `allowed_rooms` and
`free_response_rooms` are real `config.yaml` `matrix:` keys, and the latter
two are comma-separated strings, not YAML lists (Ansible vars stay lists; the
template joins them).

`MATRIX_DEVICE_ID` is worth pinning too, once you know it: without one,
Hermes gets a new device (and fresh E2EE keys) on every restart and stops
being able to decrypt history. The device ID from the account's first
`/_matrix/client/v3/login` call is the one to use.

**Getting an access token.** Register the bot's own Matrix account (against
[`composition-matrix`](../composition-matrix) if that's the homeserver in
use, with its registration token), then log in once to mint a token:

```bash
curl -s -X POST https://<homeserver>/_matrix/client/v3/login \
  -d '{"type":"m.login.password","identifier":{"type":"m.id.user","user":"jarvis"},"password":"<account password>"}'
```

The response's `access_token` is 1Password `App - Matrix` › `hermes jarvis token`.

## Conduit (iPhone/Watch app)

`composition_hermes_jarvis_conduit_push: true` installs the third-party
[hermes-conduit-notifier](https://github.com/kaishi00/hermes-conduit-notifier)
plugin into `/opt/data/plugins` (survives container recreation). It pushes
notifications, calls and voice to the Hermes Conduit iPhone/iPad/Watch app,
through the project's relay. Pairing is a one-off manual step:
`hermes conduit-push pair CODE`.

The role owns the plugin's version: it runs inside the agent with the
agent's reach, so it is not something the app may replace on its own.
`hermes plugins install --ref` installs it at the commit in
`composition_hermes_jarvis_conduit_push_version`, Hermes records the pin in
its own `.install-metadata.json` (so `hermes plugins update` will not move
it either), and `CONDUIT_PUSH_MANAGED` (from
`composition_hermes_jarvis_conduit_push_managed`) makes the Conduit app
offer no updates on this host and answer its own update and restart routes
with 409, naming the manager instead. To update the plugin: read the
upstream changelog, pick the commit, change the pinned SHA, deploy. The
repo publishes no tags or releases and Renovate tracks no commit-level
datasource, so bumps are manual by design.

The relay sees push content only as routing data when end-to-end encryption
is on (Conduit turns it on by itself when it connects); `hermes
conduit-push status` inside the container reports whether it is, and
`hermes conduit-push redact on` is the fallback while it is not.

`composition_hermes_jarvis_conduit_speech_server_url` optionally points Conduit's
voice sessions at an OpenAI Realtime WebSocket (e.g. malcolm's
`system-speech-to-speech`) - it has no auth of its own, so LAN only.
`_conduit_speech_voice` pins the output voice.

## Hermes mobile app (iOS/Android)

`composition_hermes_jarvis_mobile_app_connector: true` installs the official
[hermes-mobile-app-connector](https://github.com/NousResearch/hermes-official-plugins/tree/main/hermes-mobile-app-connector)
plugin from a pinned commit into `/opt/data/plugins` - the same shape as the
Conduit plugin above (`--ref` install, pin recorded in Hermes' own
`.install-metadata.json` so no Hermes updater moves it, re-pin when the
installed revision differs). The identifier uses the catalogue's own
`install_identifier` spelling (Git URL + `#subdir`,
`hermes_cli/plugin_catalog.py` `PluginCatalogEntry.install_identifier`), so
the record's `source` matches what the catalogue itself installs, and the
catalogue's bare-name form is avoided on purpose: an explicit source keeps
the install on the `--ref` custom-pin path even if the entry is renamed or
the live catalog check is unavailable. The clone lands in the plugin's
subdirectory and the record is keyed by the manifest name,
`hermes-mobile-app-connector`. The pin is the commit the image's plugin
catalogue v1.0.8 ships (plugin version 2.0.4); the repo publishes no
Renovate-trackable datasource at commit level, so bumps are manual: read the
plugin's changelog, pick the commit, change
`composition_hermes_jarvis_mobile_app_connector_version`. Note the image
would install this plugin by itself (its catalogue marks it `default: true`);
the role's pinned install keeps whatever boot happened to lay down aligned
with the version this role declares.

The plugin needs the Webapp (the apps sign in through it), which the assert
enforces. Pairing is a one-off manual step on the phone: in the app,
**Settings → Notifications → Set up notifications** pairs the instance and
enables push (approvals, questions, cron deliveries). Push previews are
end-to-end encrypted (AES-256-GCM); the relay and the push providers cannot
read them.

## Shared work (syncthing)

`composition_hermes_jarvis_share_dir` names the host path of a syncthing
folder; when set, it is mounted into the container at `/opt/share`. The
agent's runtime writes work meant for Charlie there - PDFs, markdown,
images, spreadsheets - and reads whatever is dropped in for it, so the
folder is **bidirectional**.

The folder itself is not created here. It is declared inventory-wide as
`jarvis-share` in `syncthing_folders` (group_vars/infra/core.yaml) and
applied from camina by `system-syncthing-config`, which also creates
the directory on the host through the instance's PUID. On agatha the
host path lives inside the syncthing composition's data volume
(`/fastpool/compositions/syncthing/data/Jarvis`), so it rides that
composition's own `low`-policy dataset; the copies on the synced
devices are the other backups.

Ownership interops because both containers run as the same host user:
this role sets `HERMES_UID`/`HERMES_GID` from the deploy user, matching
composition-syncthing's `PUID`. The role's ensure-directory task pins
that ownership on every play, whichever side created the directory
first (a compose-up that runs before the folder exists would otherwise
get a `root:root` path created by docker that neither the agent
runtime nor syncthing can write).

Note for adding devices: system-syncthing-config overlays the
folder's whole device list from the declaration on every run, so a
device hand-added to this folder in the UI is removed on the next
config run. New members join by extending the `hosts` list.

## GitHub

Jarvis works on GitHub as a dedicated helperbot account, not as awfulwoman.
The helperbot has no access to awfulwoman's repos, so it cannot commit to
them. It forks a public repo into its own account, pushes branches to the
fork, and opens a PR (or an issue) against the awfulwoman repo. No
collaborator invites or branch-protection rulesets are needed. This only
works for public repos.

**Token.** `GH_TOKEN` is 1Password `External - GitHub` › `helperbot token`,
a **classic** PAT on the
helperbot with only the `public_repo` scope. It must be a classic PAT:
GitHub does not let fine-grained PATs contribute to public repos where the
account is not a member. No API can create tokens, so rotate it by hand in
the helperbot's GitHub settings.

**API side.** No GitHub MCP server is configured (removed; nothing else used it). Jarvis reaches GitHub through git over HTTPS only. The image has no `gh` CLI, so forks, PRs and issues need a different route if wanted.

**Local work.** When `composition_hermes_jarvis_git_github_login` is set,
the role writes `/opt/data/.gitconfig`. `/opt/data` is `HOME` inside the
container and is the persistent volume. The file sets the helperbot's name
and noreply email; the role looks up the email's numeric ID from the public
GitHub API at deploy time. It also sets a credential helper that reads
`$GH_TOKEN` from the environment when git asks, so the token is not
written to disk. The terminal toolset can then `git clone` the helperbot's
fork over HTTPS, edit and test it, and push. The image has `git` and
`python3` but no `gh` CLI, and nothing installs a repo's own toolchain.

**GitHub App (opencode method).** With `composition_hermes_jarvis_github_app: true`,
git authenticates as a GitHub App installation, the same way `system-opencode`
does, instead of the helperbot PAT.

- 1Password `External - GitHub` › `app private key` is written to `<composition_root>/github-app.pem`
  (0600). That directory is not mounted into the container, so Jarvis cannot
  read the key.
- A host systemd timer (`hermes-jarvis-github-token.timer`) runs
  `mint-github-token.sh` every 45 minutes. It signs a JWT, trades it for a
  1-hour installation token, and writes `/opt/data/.gh-token` atomically.
- The git credential helper reads that file on each call, so the token rotates
  under a running container. Container env vars cannot be refreshed, which is
  why the file is used.
- Commit identity is `<app_slug>[bot]`. `composition_hermes_jarvis_github_app_slug`
  defaults to `global_github_helper_bot_name` (group_vars/all.yaml) - the
  fleet-wide GitHub App the agents act as - so renaming the App is a one-line
  inventory change. That App is not the helperbot PAT account above: the two
  are separate GitHub identities, and the PAT account stays a per-role setting.
- Limits: the App reaches only repos it is installed on, so no forks of third-party
  repos. The helperbot PAT (`GH_TOKEN`) is only used when the App is off.

**gh CLI.** With `composition_hermes_jarvis_gh: true` (needs the App), the role
installs the static `gh` release (`composition_hermes_jarvis_gh_version`,
Renovate-tracked) to `/opt/data/bin/gh-real` on the data volume. A shim
(`<composition_root>/gh-shim.sh`) is bind-mounted read-only at
`/usr/local/bin/gh`. It reads `/opt/data/.gh-token` per call, so the rotating App
token works, and keeps gh's config in `/opt/data/.config/gh`. `gh` can only do
what the App's permissions and install scope allow; it cannot fork third-party repos.

## Model routing

`composition_hermes_jarvis_auxiliary_models` maps a Hermes auxiliary task to a
model ID, and `composition_hermes_jarvis_delegation_model` sets the subagent
model. Both use the main model's endpoint and key; only the model differs.
Unlisted tasks (including `vision`) stay on the main model. No fallback model
is configured. Prices (per 1M tokens, from `ollama-pricing`) behind the agatha
choices:

| Tasks | Model | In / out |
|---|---|---|
| title, memory query, tts tags, monitor, mcp | `gpt-oss:20b-cloud` | $0.07 / $0.30 |
| compression | `mimo-v2.6-flash:cloud` | $0.14 / $0.28 |
| approval, goal judge, curator, background review, triage, kanban | `glm-5.3-flash:cloud` | $0.15 / $0.50 |
| subagents (delegation) | `mimo-v2.6-flash:cloud` | $0.14 / $0.28 |

## Key variables

| Variable | Default | Description |
|----------|---------|-------------|
| `composition_hermes_jarvis_model` | `{{ llm_default_model }}` | Model ID passed to Ollama |
| `composition_hermes_jarvis_base_url` | `{{ llm_default_openai_uri }}` | Ollama's OpenAI-compatible endpoint (`https://ollama.{{ domainname_infra }}/v1`, Traefik on camina in front of Malcolm) |
| `composition_hermes_jarvis_context_length` | `64000` | Hermes' floor for agent use |
| `composition_hermes_jarvis_terminal_backend` | `local` | Shell tool backend |
| `composition_hermes_jarvis_mcp_servers` | `{}` | MCP servers for this bot |
| `composition_hermes_jarvis_disabled_toolsets` | `[]` | Toolset names to drop (`agent.disabled_toolsets`) |
| `composition_hermes_jarvis_mcp_env` | `{}` | `ENVVAR: value` pairs → `.environment_vars` (for `${ENVVAR}` in `mcp_servers`) |
| `composition_hermes_jarvis_git_github_login` | `""` | GitHub login to commit as; writes `/opt/data/.gitconfig` - see GitHub section above |
| `composition_hermes_jarvis_github_app` | `false` | Git via GitHub App installation token (timer-refreshed file); the slug defaults to `global_github_helper_bot_name` |
| `composition_hermes_jarvis_gh` | `false` | Install `gh` plus token shim; needs `_github_app` |
| `composition_hermes_jarvis_auxiliary_models` | `{}` | Auxiliary task → model ID; see Model routing |
| `composition_hermes_jarvis_delegation_model` | `""` | Subagent model; empty = inherit |
| `composition_hermes_jarvis_webapp` | `false` | Run the gateway Webapp listener (9120): browser UI + mobile apps behind Traefik - see Webapp section |
| `composition_hermes_jarvis_webapp_port` | `9120` | Webapp listener port (Traefik service label + healthcheck) |
| `composition_hermes_jarvis_oidc` | `false` | Sign in through Authentik (self-hosted OIDC); needs `_webapp` and an `authentik_oidc_apps` entry |
| `composition_hermes_jarvis_oidc_app` | `hermes-jarvis` | Slug of the `authentik_oidc_apps` entry used for issuer, client id and secret |
| `composition_hermes_jarvis_trusted_proxies` | `172.16.0.0/12` | `dashboard.trusted_proxies` - the Docker block Traefik forwards from; never `/0` |
| `composition_hermes_jarvis_dashboard_theme` / `_font` | `""` | Passed through to `config.yaml`'s `dashboard:` block |
| `composition_hermes_jarvis_mobile_app_connector` | `false` | Install the official Hermes mobile connector plugin (pairing + E2EE push) - see Hermes mobile app section |
| `composition_hermes_jarvis_mobile_app_connector_repo` | `https://github.com/NousResearch/hermes-official-plugins#hermes-mobile-app-connector` | Plugin install source, the catalogue's own `install_identifier` (Git URL + `#subdir`) |
| `composition_hermes_jarvis_mobile_app_connector_version` | catalogue pin SHA | Commit the role installs and re-pins the plugin to - see Hermes mobile app section |
| `composition_hermes_jarvis_api_server` | `false` | Expose the OpenAI-compatible API on 8642, and publish it through Traefik at `hermes-jarvis-api.{{ domainname_infra }}` |
| `composition_hermes_jarvis_manage_config` | `true` | Let Ansible own `config.yaml` |
| `composition_hermes_jarvis_matrix` | `false` | Connect the gateway to a Matrix homeserver |
| `composition_hermes_jarvis_matrix_homeserver` | `""` | e.g. `https://matrix.{{ domainname_infra }}`; mandatory when on |
| `composition_hermes_jarvis_matrix_user_id` | `""` | e.g. `@jarvis:matrix.{{ domainname_infra }}`; mandatory when on |
| `composition_hermes_jarvis_matrix_allowed_users` | `[]` | Matrix IDs allowed to talk to the bot; env-only, no `config.yaml` equivalent |
| `composition_hermes_jarvis_matrix_device_id` | `""` | Pins E2EE device identity - see above |
| `composition_hermes_jarvis_matrix_require_mention` | `true` | Require `@mention` outside DMs |
| `composition_hermes_jarvis_matrix_allowed_rooms` / `_free_response_rooms` | `[]` | Room IDs; joined into comma-separated `config.yaml` strings |
| `composition_hermes_jarvis_conduit_push` | `false` | Install the Conduit push plugin - see Conduit section |
| `composition_hermes_jarvis_conduit_push_version` | pinned SHA | Commit the role installs and re-pins the plugin to - see Conduit section |
| `composition_hermes_jarvis_conduit_push_managed` | `awfulwoman/infra` | Sets `CONDUIT_PUSH_MANAGED`; empty lets the Conduit app update the plugin in place |
| `composition_hermes_jarvis_conduit_speech_server_url` | `""` | OpenAI Realtime WebSocket for Conduit voice (LAN only, no auth) |
| `composition_hermes_jarvis_conduit_speech_voice` | `""` | Output voice for Conduit voice sessions |
| `composition_hermes_jarvis_share_dir` | `""` | Host path of the shared-work syncthing folder, mounted at `/opt/share` - see Shared work section |

## Secrets

| Secret | Required | Description |
|--------|----------|--------------|
| 1Password `App - Authentik` › `hermes jarvis client secret` | when OIDC is on | Authentik OIDC client secret, rendered as `HERMES_DASHBOARD_OIDC_CLIENT_SECRET`; generated by the provision-secrets `authentik-hermes-jarvis` spec |
| 1Password `App - Hermes Jarvis` › `api server key` | when API server is on | Bearer key for the API endpoint |
| 1Password `App - Matrix` › `hermes jarvis token` | when Matrix is on | Full account access - see Matrix section above |

The basic-auth era secrets are gone with the dashboard: 1Password
`Infra - Hermes Jarvis` › `password` and `App - Hermes Jarvis` ›
`dashboard secret` are no longer read by this role - retire both items by
hand. OIDC does not need a generated cookie secret: Hermes signs session
tokens with the IdP-verified flow itself.

## Volumes

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/data` | Everything Hermes keeps: `config.yaml`, `.env`, `auth.json`, `SOUL.md`, `memories/`, `skills/`, `cron/`, `sessions/`, `logs/` |

## config.yaml ownership

Ansible templates `config.yaml` on every run, so `hermes setup` and
`hermes config set` inside the container do not survive. Change the role
variables instead. To hand the file back to Hermes - to run the interactive
provider wizard, say - set `composition_hermes_jarvis_manage_config: false`.

## /opt/data/.env beats the container environment

`hermes config set` routes API keys to `/opt/data/.env`, and that file
**wins over `.environment_vars`** - `hermes_cli/env_loader.py` loads it with
`override=True`. This is the opposite of the usual Docker expectation and it
fails silently: the variable is correct in `docker exec … printenv`, while
the process itself sees Hermes' value.

The image ships `.env` as a ~545-line commented example, so almost nothing
collides. `API_SERVER_KEY` does, because `hermes setup` appends a generated
one - which then shadows the key Ansible gave every client, and the API
server answers `401 Invalid gateway API key` to a key that looks right
everywhere you check. `tasks/main.yaml` deletes that line when the API
server is enabled.

Nothing regenerates the key (the server refuses to start without one rather
than minting one), and `API_SERVER_KEY` is absent from env_loader's narrow
`_PROFILE_MANAGED_ENV_KEYS` clear-list, so removing it from `.env` does not
also strip the inherited value.

If another variable ever starts behaving as though the role never set it,
check `grep -v '^\s*#' /opt/data/.env` first.

## DNS

Registers subdomains: `hermes-jarvis` (Webapp) and `hermes-jarvis-api` (API
server). The API record exists even while the API server is off - the compose
file only routes it when it is on.

## Deploy

Runs on agatha.

```bash
ansible-playbook playbooks/hosts/minipc-8gb-agatha/core.yaml --tags composition -e target_composition=hermes-jarvis
```

The host needs a Traefik (`composition-reverseproxy`) for the Webapp to be
reachable by name, needs to resolve and reach
`ollama.{{ domainname_infra }}` (`llm_default_ollama_base_url`), and with
OIDC on needs to resolve and reach `{{ authentik_url }}` (the browser
redirects there to sign in). After the first deploy, run `infra-named` on
bertha to publish the CNAMEs.

## Removing it

Set `state: absent` on the host's `compositions:` entry and run the play. That
stops the project and deletes the data directory, the compose file and
`.environment_vars`. The ZFS dataset is deliberately left behind - destroy it
by hand once you are sure:

```bash
sudo zfs destroy -r <pool>/compositions/hermes-jarvis
```

Then drop the entry from `compositions:` and re-run `infra-named` on bertha to
retire the CNAME.
