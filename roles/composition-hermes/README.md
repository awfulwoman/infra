# Hermes

[Hermes Agent](https://github.com/NousResearch/hermes-agent) is a self-hosted
agent from Nous Research. It runs as a long-lived gateway process with a web
surface (the gateway's own Webapp listener), and drives an LLM over an
OpenAI-compatible API.

This role was `composition-hermes-jarvis` and is now `composition-hermes`.
The rename went with moving a completely fresh installation onto
server-64gb-storage; the retired agatha instance (`hermes-jarvis`, retired by
teardown in #672) had pinned its deployed identity in its host_vars the same
way. Data is not transferred
automatically: memories, skills, sessions, MCP state and any extra resource
mounts are moved to the fresh install as deliberate follow-up steps. A fresh
install starts with only what makes it usable on day one (Webapp + OIDC,
mobile connector, GitHub App + gh + the playrunner shim).

It is a single dedicated Hermes container, no Hermes "profiles" involved. See
[Why one container per bot](#why-one-container-per-bot) below for how this
came to replace the earlier `composition-hermes-agent` multi-profile
deployment. The `jarvis`/`nabu` composition names remain owned by the
unrelated Telegram bots ([`composition-jarvis`](../composition-jarvis),
[`composition-nabu`](../composition-nabu)); the `hermes` name was free to
take. One container per Hermes bot is still the shape for the same reason as
below: only a container boundary isolates each agent's environment.

This role deploys the published multi-arch image
(`nousresearch/hermes-agent`) rather than building from source. Upstream's
`docker-compose.yml` uses `build: .`, `network_mode: host` and a `~/.hermes`
bind mount; none of that fits this repo, so the compose file here is a
rewrite against the same image:

| Upstream | Here | Why |
|----------|------|-----|
| `build: .` | `image: nousresearch/hermes-agent` | No source checkout on the host |
| `network_mode: host` | `{{ composition_hermes_network }}` | Traefik routes by label; the joined network is the fleet-wide shared default unless a host opts into a dedicated bridge (below) |
| `~/.hermes` | `{{ composition_config }}/data` | State lands on ZFS, so snapshots cover it |
| Separate `gateway` and `dashboard` services | One container | The deprecated standalone dashboard stays down; the gateway's Webapp listener (9120) serves the browser UI and the mobile apps, and 8642 serves the API |
| Secrets in `.env` next to the compose file | `.environment_vars` from the vault | Secrets come from the vault, not a file beside the compose file |

## Why one container per bot

`composition-hermes-agent` originally ran the Hermes bots (`nabu`, `jarvis`)
as named Hermes *profiles* inside one container, each with its own Matrix
account. That turned out not to work: every profile in a Hermes container
runs as its own OS process, but all of them are supervised by the same s6
instance and inherit the **same container-wide environment** - `hermes
gateway list` showed `default`, `nabu` and `jarvis` as three separate PIDs,
all reading the one `.environment_vars` file. Hermes' own env-override layer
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
once.

The only reliable isolation boundary Docker (or any OS) actually gives is a
process's own environment - i.e. a separate container per identity. Hence
one container per bot: each has its own `.environment_vars`, own subdomain,
own Webapp - and none of them use Hermes' "profiles" feature at all; each
container's built-in `default` profile *is* the bot.
(Nabu and the Matrix platform were both retired in 2026-12; only jarvis is
left.)

## Model

The agent talks to Ollama on Malcolm over its OpenAI-compatible endpoint
(`llm_default_openai_uri`). Hermes calls any such endpoint the "custom"
provider. `config.yaml` is the only place that carries the model, provider and
base URL - `LLM_MODEL` in `.env` was removed upstream.

The endpoint is also registered as a named provider (`providers:
ollama-macmini`, key/name from `composition_hermes_provider_key` /
`composition_hermes_provider_label`) so the model picker shows
"Ollama Cloud (via Mac Mini)" instead of the generic "Custom endpoint" the
bare `custom` provider gets. The identity is the config key, so renaming the
label later never re-routes sessions.

**Ollama context length.** Hermes refuses to start on a context window under
64,000 tokens: the system prompt, tool schemas and working conversation state
do not fit in less. Malcolm sets `OLLAMA_CONTEXT_LENGTH: 8192`, which looks
like it collides with that, but it does not - it governs models Ollama loads
and runs itself, and the default model (`llm_default_model`,
`glm-5.3-flash:cloud`) is a cloud model, so Ollama proxies to Ollama Cloud
and the model's own window (1,048,576 tokens there) applies.

The cap does bite if Malcolm is ever given a genuinely local model and this
bot is pointed at it. Raise `system_ollama_env.OLLAMA_CONTEXT_LENGTH` in
Malcolm's host_vars to at least 64000 before doing that.

## Webapp

`composition_hermes_webapp: true` turns on the gateway's **Webapp**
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
`composition_hermes_oidc: true` configures the bundled `self-hosted`
OIDC provider against [Authentik](../composition-authentik):

- `dashboard.oauth.self_hosted.issuer` is
  `{{ authentik_url }}/application/o/<app>/` and `client_id` is `<app>` itself,
  both derived from `composition_hermes_oidc_app`, which names the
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

`composition_hermes_trusted_proxies` (default `172.16.0.0/12`) limits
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

`composition_hermes_mcp_servers` is written verbatim under
`mcp_servers:` in `config.yaml`. Keep bearer tokens out of `config.yaml`: put
a `${ENVVAR}` placeholder in the header and supply the value through
`composition_hermes_mcp_env`. The values travel two paths (both `no_log`):
`.environment_vars`, and the role's env-file tasks write `KEY=value` lines
into the launch profile's `/opt/data/.env` and each routed profile's
`data/profiles/<name>/.env` (0600, deploy-user-owned). The multiplex
resolver reads only those files, so only placeholders the servers actually
reference are delivered - keys that serve other consumers (shims, spawned
shells) stay out of the env files. A change notifies `Restart Hermes`: a
running gateway memoizes its secret scopes, and only the per-profile
startup discovery re-reads them.

### Playrunner

`composition_hermes_playrunner: true` lets the agent run deploys of
the playrunner controller itself, as the dedicated `jarvis` actor (see the
playrunner README; the route is a shim, mirroring gh: a file with the pair
plus a wrapper on PATH). Two delivery quirks make that necessary the hard
way: spawned agent shells get a **curated, secrets-free environment** (by
design - `GH_TOKEN`/`N8N_MCP_TOKEN` are not visible to them either), and
compose `env_file:` content reaches a container **only at creation**. So
`mcp_env` values land in `.environment_vars` for `${ENVVAR}` consumers and
for Hermes' own env-override layer (plus the profile env files the
multiplex resolver reads - see Tools), but never in a shell the terminal
tool spawns.

Since Playrunner v0.3.0 the runner also serves MCP at `/mcp` natively, and
the storage instance connects to it through the `mcp_servers.playrunner`
entry: the deploy tools run over MCP, authenticated as the same `jarvis`
actor (`PLAYRUNNER_TOKEN` in `mcp_env` is the same vault field the shim's
env file carries). The shim stays: shells cannot see the MCP surface's
credentials, and the REST route remains the fallback for scripts and
one-off probes.

The role therefore renders `data/.playrunner.env` (`0600`, `no_log`:
`PLAYRUNNER_API` + `PLAYRUNNER_TOKEN`, read from the same vault field the
controller's `jarvis` actor uses - `Global - Ansible`, `token deployer`,
`onepassword_connect` at apply time) and deploys
`{{ composition_root }}/playrunner-shim.sh`, bind-mounted at
`/usr/local/bin/playrunner`: it sources the file fresh on every call
(rotating the actor token is a redeploy; no restart involved), then runs
the given command with the pair exported.

Prefer the `api` builtin - the shell inside the shim composes the URL and
the Authorization header itself, so callers never have to expand
`$PLAYRUNNER_TOKEN` in their own command line (an outer-shell expansion
evaluates before the shim runs: empty or stale value, 401):

```console
playrunner api GET /api/v1/playbooks
playrunner api POST /api/v1/playbooks/utility/playrunner-smoke/run -m 40 \
  -H 'Content-Type: application/json' \
  -d '{"playbook": {"limit": ["minipc-8gb-camina"], "check": true}}'
```

The `exec` fallback stays for scripts and non-interactive callers that
compose their own curl:

```console
playrunner curl -sS "$PLAYRUNNER_API/api/v1/..." \
  -H "Authorization: Bearer $PLAYRUNNER_TOKEN" \
  -H 'Content-Type: application/json' -d '{"playbook": {"limit": ["minipc-8gb-camina"]}}'
```

If the outer shell must expand the variables - it usually should not - hand
the expansion to a shell inside the shim (`playrunner bash -c '...'`); see
the playrunner README.

`playrunner --help` (also `-h`, `help`) prints a fixed usage block - endpoint
primer, POST body contract, quoting advice - on stdout and exits 0, *before*
any env-file check, so it works even while the file is broken. Everything
else keeps the plain exec behaviour automation relies on.

One activation rule worth pinning, learned with `.environment_vars`:
`docker restart` re-runs the container with the environment it was
**created** with; changed `env_file` content is only picked up by a
recreate (e.g. `docker compose up -d --force-recreate`, or letting the next
full apply recreate on compose-config changes). A restart is not an
activation step for rendered secret files.

`composition_hermes_disabled_toolsets` is written to
`agent.disabled_toolsets`, applied last. It is **toolset**-granular only:
individual tool names are silently ignored, so to drop `browser_exec` /
`browser_vault_*` you disable the whole `browser` toolset.

### Camofox

`composition_hermes_camofox: true` gives the agent the stealth browser API on
this host (see `composition-camofox`): it renders `data/.camofox.env` (0600,
`no_log`: `CAMOFOX_URL` + `CAMOFOX_ACCESS_KEY`; the key from the 1Password
item `App - Camofox`, field `access key`). Same delivery logic as the
playrunner token: the agent's shells are secrets-free, so skill scripts source
the file fresh on every call (`. /opt/data/.camofox.env` in the container),
and no restart is involved. Toggling the flag back to false leaves the file
in place - only a teardown removes it; delete the file by hand to force.

### Agent skills (awfulwoman/agents)

`composition_hermes_agent_skills: true` wires the Hermes profiles the agents
repo's skills target. The repo is the source of truth for *which*: each
`skills/<name>/SKILL.md` may carry the agentskills.io `metadata` extension
flag (`metadata.hermes.profiles: [coding]` - see the repo README, "Targeting
other agents"). On every apply the role runs its sync script
(`composition_hermes_agent_skills_repo`, default `awfulwoman/agents` over
`composition_hermes_agent_skills_profiles`) inside the container: it lists
the repo's first-party skills through the GitHub Contents API - `gh`'s own
shim provides the rotating App token - reads each flag, installs the
matches into the named profiles with `hermes -p <profile> skills install
<repo>/skills/<name> --yes --force`, and prunes `awfulwoman-*` skills from
a profile that no longer names them. Hermes's own packs are never touched,
and skills land in the profile's `skills/` directory like the seeded ones.

`--force` is part of the flow because Hermes' Skills Guard scans community
sources and flags any script that reads env vars or runs subprocesses - a
caution, not a danger. The scripts are ours, PR-gated in the agents repo,
and the App token's installation is the access control; the review is the
security step.

`composition_hermes_agent_skills_version` is a deploy-side refresh record,
not a repo ref: the role records the applied value in a data-volume file
and passes `--refresh` once whenever the variable changes (first enable
included), so installed skills re-pull main's current content. Otherwise
the script installs only what is missing; a fresh clone of main lands on
the next bump. Note that installs are content-pinned by the apply, not by
a commit: a skill update in the agents repo takes effect at the next
`--refresh`, and the pull at the initial install is whatever main held
(both like every other nightly apply). The beszel and camofox skills are
currently flagged `[coding]` on storage.

The beszel skill is usable only with its env file:
`composition_hermes_beszel: true` renders `data/.beszel.env` (0600,
`no_log`: `BESZEL_URL`, `BESZEL_EMAIL`, `BESZEL_PASSWORD`; the email is the
hub's shared read-only account from `beszel_agent_email` and the password
comes from the `App - Beszel` `agent password` field - the same field the
hub role rotates). The camofox skill's env file is the Camofox section
above; both are sourced fresh by their skill scripts per call.

### Agentmemory (optional profile)

`composition_hermes_agentmemory_profile` names a second profile that is
wired to the shared agentmemory store (composition-agentmemory on camina)
through the upstream native provider plugin
([integrations/hermes](https://github.com/rohitg00/agentmemory/tree/main/integrations/hermes)
in [rohitg00/agentmemory](https://github.com/rohitg00/agentmemory); installed
from the Hermes plugin catalog, the Hermes-reviewed commit). Empty (the
default) runs no extra profile. The intent on storage is one `coding`
profile sharing memory with the coding agents while the default profile
(personal assistant) touches nothing.

**What the provider is.** A direct REST client of the server - per-turn
capture, prefetch recall, session lifecycle, MEMORY.md/USER.md write
mirroring - plus three scoped native tools (`memory_save`,
`memory_recall`, `memory_search`). It is *not* an MCP consumer. Every
read and write carries the profile's own `agentId` (a hash of the Hermes
home and, on a gateway, the turn author), so per-profile isolation is
automatic and cannot leak in either direction.

**Why the profile also gets an MCP shim entry.** Two engine facts:

- Hermes registers MCP tools as `mcp__agentmemory__<raw name>` (50 for
  the untrimmed shim), so there is **no name collision** with the native
  trio - the two surfaces coexist by construction.
- Every native provider read filters by exact `agentId`. Records written
  without an agentId - opencode's capture plugin, which shares this store
  deliberately (see the root `mcp_servers.agentmemory` entry) - are
  **invisible to native recall**. Only the shim's tools read them.

The profile's shim entry is therefore trimmed to read tools
(`composition_hermes_agentmemory_mcp_tools`: `memory_recall`,
`memory_smart_search`, `memory_lesson_recall`): cross-agent keyword,
semantic and lesson recall without carrying 47 further tool schemas.
Direction summary: opencode sees the profile's capture by default (its
own recall applies no agent filter); the profile sees opencode only
through the shim.

**What the tasks do** (all inside the profile's own home,
`data/profiles/<name>/`; profiles are independent islands, so the root
config is never merged into it):

- `hermes profile create <name> --description ...` when the home is
  absent (Hermes seeds the model block from the launch profile, applies
  the image's own `_config_version`, and installs the catalogue's default
  plugins into the profile's own home - profiles are independent
  islands, so that state belongs to the profile and the role leaves it
  alone).
- Root mcp_servers entries named in
  `composition_hermes_agentmemory_profile_mcp_servers` are copied into the
  profile's own `mcp_servers` verbatim (full tool surface) - the deploy
  tools, search and browser, scoped per host. The merge keeps key order so
  the trimmed agentmemory shim entry always wins its own key; placeholder
  values resolve through the profile's `.env` (generic delivery below).
- `AGENTMEMORY_URL` / `AGENTMEMORY_SECRET` written into the profile's
  `.env` (0600, `no_log`) from
  `composition_hermes_agentmemory_url` (domain-relative default) and
  `composition_hermes_agentmemory_secret` (the same 1Password
  `App - AgentMemory` bearer the coding agents read). Under multiplex
  the provider resolves its credentials only through Hermes' secret
  scope - i.e. this file - so the delivery is mandatory; the provider
  never reads this role's other secret deliveries.
- `AGENTMEMORY_PROJECT_NAME` in the same `.env`, only when
  `composition_hermes_agentmemory_project` is set. Storage leaves it
  empty on purpose: unpinned, the provider names projects like
  opencode's capture does (git repository or cwd basename), which is the
  join key between the two agents.
- The provider plugin installed into the profile's `plugins/` directory,
  only when absent. The catalog entry pins Hermes' reviewed commit - it
  may lag npm, and upgrades are deliberate (see the defaults file). The
  `HERMES_HOME` environment override given to that install is the
  CONTAINER path (`/opt/data/profiles/<name>`, where the compose file
  mounts `data/`) - a host path names a directory the container does not
  see.
- `data/profiles/<name>/config.yaml` **merged**, not rendered: the role
  reads what Hermes seeded and combines in exactly four keys -
  `memory.provider: agentmemory`, the trimmed shim entry under
  `mcp_servers.agentmemory` (raw names in `tools.include`; Hermes serves
  them as `mcp__agentmemory__...`), `agentmemory` appended to the
  seeded `plugins.enabled` list (the same keep-loaded trick the root
  config uses for the mobile connector) and
  `security.allow_lazy_installs: false` (the same boot guard the root
  config carries). The seeded model block, provider entry, plugin set
  and `_default_plugins_installed` marker are hers and survive. The role
  cannot full-render this file: the seed carries the image's
  `_config_version` (61 today, ahead of the root config's 60) and the
  plugin state, and a later render would fight both.
- The profile's `SOUL.md` gains a **memory routing** block (marked,
  idempotent): the provider's own guidance points the model at
  `memory_recall`, which by design returns only the profile's own
  records - the block is where the model learns that everything the
  sharing is for lives behind the `mcp__agentmemory__*` tools, and that
  automatic recall will never bring it.

Registering a second profile makes v1.0.8 **multiplex-only** regardless
(the boot settles and persists the mode itself), so
`composition_hermes_multiplex_profiles: true` must be rendered - the
validate assert refuses the profile without it. Under multiplex the
root's MCP placeholder delivery pass also writes the root entries'
placeholder keys into the new profile's `.env` (same run, because the
task discovers profile directories live); that is expected, not a leak.

**Verification** after a deploy:

```bash
docker exec hermes hermes profile list
docker exec -e HERMES_HOME=/opt/data/profiles/coding hermes hermes memory status
docker exec -e HERMES_HOME=/opt/data/profiles/coding hermes hermes mcp test agentmemory
```

`memory status` should name the provider, `mcp test` should discover only
the trimmed tools. The provider's first capture appears as a
`hermes-…`-prefixed session in the agentmemory viewer.

## Conduit (retired)

The third-party [hermes-conduit-notifier](https://github.com/kaishi00/hermes-conduit-notifier)
plugin was removed in infra#532, replaced by the Hermes mobile app through
the official connector plugin below. The role uninstalls a leftover copy and
its pairing state (`data/conduit-push.json`, `data/conduit-push-devices/`,
`data/plugin-data/conduit_push/`) on every present run; the Conduit speech
server (malcolm's `system-speech-to-speech`) stays installed, unused.

## Hermes mobile app (iOS/Android)

`composition_hermes_mobile_app_connector: true` installs the official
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
`composition_hermes_mobile_app_connector_version`. Note the image
would install this plugin by itself (its catalogue marks it `default: true`);
the role's pinned install keeps whatever boot happened to lay down aligned
with the version this role declares.

The plugin needs the Webapp (the apps sign in through it), which the assert
enforces. Pairing is a one-off manual step on the phone: in the app,
**Settings → Notifications → Set up notifications** pairs the instance and
enables push (approvals, questions, cron deliveries). Push previews are
end-to-end encrypted (AES-256-GCM); the relay and the push providers cannot
read them.

## Memory Wiki

`composition_hermes_memory_wiki: true` installs the official
[memory-wiki](https://github.com/NousResearch/hermes-official-plugins/tree/main/memory-wiki)
plugin from a pinned commit into `/opt/data/plugins`, the same shape as the
mobile connector above (`--ref` install, pin recorded in `.install-metadata.json`
under the manifest name `memory-wiki`, re-pinned when the installed revision
differs). The plugin is read-only: it builds subject pages and daily logs from
each profile's `state.db` with no LLM calls, and shows `MEMORY.md` / `USER.md` in
an audit panel. It overlaps with the agentmemory viewer for session search but
covers the profiles that do not use agentmemory, and it is the only view of the
built-in memory files.

The gateway serves one profile's plugin code and runs any other served profile's
requests (`?profile=<name>`, which Desktop sends for the active profile) against
that profile's own `plugins.enabled`, so the install above shows only the launch
profile. `composition_hermes_memory_wiki_profiles` lists the other profiles. For
each one whose home exists under `data/profiles/` the role reads
`plugins/.install-metadata.json` and, when the `memory-wiki` record is missing,
unpinned or at another revision, runs
`hermes -p <name> plugins install <repo> --ref <sha> --force --yes-deps --enable`.
The profile needs its own copy because `hermes -p <name> plugins enable` only
knows plugins in that profile's own `plugins/` directory. The install only adds the
plugin to that profile's `plugins.enabled`, so it works for profiles the role does
not manage (created by hand) and does not fight the agentmemory profile's config
merge. Expect one extra Restart Hermes the first time, when the merge re-renders
the agentmemory profile's config after Hermes rewrote it.

Desktop needs the other half separately: the backend installs on the gateway, but
`desktop/plugin.js` must be present on the client (Capabilities -> Plugins ->
Rescan, then enable Memory Wiki; or Install from Git). Nothing here installs it.

## Managed scope

Hermes has an administrator config layer, the *managed scope*: a directory
holding `config.yaml` (and optionally `.env`), at `/etc/hermes` in the
container. Hermes overlays it on every profile's own `config.yaml` at load
time. A key set there wins in every profile, and `hermes config set` on it is
refused with a message naming the file. Keys it does not set stay with the
profile, with Hermes and with the user. It never writes into the profile's
file, so it cannot disagree with Hermes' own boot-time writes.

`composition_hermes_managed_scope: true` makes the role write
`templates/managed-config.yaml.j2` to `composition_hermes_managed_scope_dir`,
mount it read-only at `/etc/hermes`, and stop rendering the same things into
the launch profile's `config.yaml`:

| In the managed scope (same everywhere, infrastructure) | Stays with Hermes and the user |
|---|---|
| providers | model, auxiliary and delegation models |
| the Gateway Webapp, its public URL and trusted proxies | toolsets, skills |
| Authentik sign-in (OIDC) | every profile's own `enabled` choice per MCP server |
| MCP server definitions (url, headers, tool filters) | anything else in a profile's `config.yaml` |
| `security.allow_lazy_installs: false`, so Hermes' boot fetches no plugins into any profile | |

Unless `composition_hermes_default_profile_merge` is on (see config.yaml
ownership), the launch profile's `config.yaml` is still rendered whole (model,
terminal, the byte-stable boot pins in
`test_hermes_config_immutable_render.py`); the managed scope only takes the
sections above out of it.

- **Lists are replaced, not merged, and a pinned leaf cannot be overridden.**
  Put in the managed file only what is meant for every profile. In particular
  it carries no `enabled` key on an MCP server: the filter
  `hermes_mcp_definitions` strips it from `composition_hermes_mcp_servers`,
  and refuses a server declared disabled there.
- **`${VAR}` placeholders** in the managed servers resolve from each profile's
  own secret scope - its `.env` under multiplex, never the container
  environment - so the same definition can carry a different token per
  profile, and a profile that lacks the value fails closed with the
  placeholder left in place. The MCP env-file delivery below fills every
  profile's `.env`.
- **If the mount goes missing, Hermes fails open**: no sign-in provider, so
  the Webapp refuses to start.
- A per-profile header override on a server (an own `Authorization`) no longer
  applies: the managed definition wins. Give the profile its own value for the
  placeholder instead.

## Profiles and their MCP servers

```yaml
composition_hermes_profiles:
  researcher:
    description: "Used only when the profile is created"
    mcp_enabled: [searxng, weather]   # start ON; every other managed server starts OFF
```

Every profile sees every managed server. Whether it uses one is the profile's
own `mcp_servers.<name>.enabled`, and `hermes mcp enable|disable` and the
dashboard toggle can only flip a server the profile's `config.yaml` already has
an entry for (a server defined only in the managed scope reads "not found").
So the role writes one `enabled: true|false` entry per managed server the
profile lacks, through `plugins/filters/hermes_mcp_seed.py`, and never touches
an entry that exists. From then on the choice is Hermes', the user's, and the
agents the user directs; Ansible does not revert it. A server added to the role
later is seeded on the next apply. A profile named here that does not exist is
created; one that exists is never recreated. Leaving `mcp_enabled` out starts
everything on.

- To turn a server on or off for a profile afterwards, use
  `hermes -p <profile> config set mcp_servers.<name>.enabled true|false`
  (works for a server only the managed scope defines; `hermes mcp disable` only
  after the entry exists, which the seed guarantees). `hermes mcp remove` does
  not remove a managed server from a profile: the managed definition wins.
- The file is rewritten only when the seed adds something, so Hermes
  reformatting its own file does not fire `Restart Hermes`.
- Not managed: model, toolsets, skills, `SOUL.md`, `profile.yaml`, cron, and
  the `.env` values beyond the MCP placeholders.

## Shared work (syncthing)

`composition_hermes_share_dir` names the host path of a syncthing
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

## Work dataset

`composition_hermes_work_dir` mounts a host directory into the
container at `/opt/work` for user-related agent work the runtime should
keep beyond session cleanup. On storage it is the dedicated
`slowpool/charlie/hermes` dataset (declared in that host's `datasets`
tree), so snapshots cover it like any other user data. The role
creates the mountpoint owned by the deploy user - the container's
`HERMES_UID` - on every play, so compose deploys never race the dataset
into existence as root:root. Empty (the default) mounts nothing.

## Obsidian vault

`composition_hermes_obsidian_vault_dir` mounts a host directory read-write into
the container at `/opt/obsidian/charlie`, so the `obsidian` skill (file tools,
no login) can read and edit the vault. On storage it is the
`slowpool/charlie/obsidian/charlie` dataset that `composition-obsidian-headless`
keeps in sync with Obsidian Sync: a note written here reaches Charlie's devices
within seconds, and so does a bad edit (the dataset has `critical` snapshots
and Obsidian Sync keeps version history). Every profile in the container shares
the mount.

The skill finds the vault through `OBSIDIAN_VAULT_PATH`. Set it with
`composition_hermes_mcp_env: {OBSIDIAN_VAULT_PATH: /opt/obsidian/charlie}` and
list the key in `composition_hermes_mcp_env_extra_deliveries`: that writes it to
`/opt/data/.env` and each routed profile's `.env` (under multiplex a routed
profile does not read the container environment). The role refuses to deploy
if the directory is not a mounted dataset, and the path joins
`HERMES_WRITE_SAFE_ROOT` behind the same gate as the volume.

## Write sandbox

The image bakes `HERMES_WRITE_SAFE_ROOT=/opt/data`: the file tools deny
writes outside the roots in that list, and on hosts with the optional
mounts that single baked root made every write under `/opt/share` and
`/opt/work` fail with "Write denied: ... is outside HERMES_WRITE_SAFE_ROOT"
while cron jobs kept reporting `ok` regardless (upstream issue #49535,
fixed upstream 2026-06-26; v1.0.8 carries the fix and splits the value on
`:` PATH-style). `.environment_vars` therefore derives the list from the
same conditionals the compose template mounts with: `/opt/data` always,
each optional root exactly when its volume is. A new mount needs its
container path added to both templates together
(`tests/test_hermes_write_safe_root.py` pins that pairing). The guard is
defense-in-depth, not a security boundary: the terminal tool runs as the
same OS user and can still write anywhere, and credential denials apply
independent of the roots.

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

**Local work.** When `composition_hermes_git_github_login` is set,
the role writes `/opt/data/.gitconfig`. `/opt/data` is `HOME` inside the
container and is the persistent volume. The file sets the helperbot's name
and noreply email; the role looks up the email's numeric ID from the public
GitHub API at deploy time. It also sets a credential helper that reads
`$GH_TOKEN` from the environment when git asks, so the token is not
written to disk. The terminal toolset can then `git clone` the helperbot's
fork over HTTPS, edit and test it, and push. The image has `git` and
`python3` but no `gh` CLI, and nothing installs a repo's own toolchain.
An optional `[user]` override (`composition_hermes_git_user_name` /
`composition_hermes_git_user_email`) stamps a different commit
identity while the credential helper stays as-is.

**GitHub App (opencode method).** With `composition_hermes_github_app: true`,
git authenticates as a GitHub App installation, the same way `system-opencode`
does, instead of the helperbot PAT.

- 1Password `External - GitHub` › `app private key` is written to `<composition_root>/github-app.pem`
  (0600). That directory is not mounted into the container, so Jarvis cannot
  read the key.
- A host systemd timer (`{{ composition_name }}-github-token.timer` - `hermes-github-token.timer` on a default install) runs
  `mint-github-token.sh` every 45 minutes. It signs a JWT, trades it for a
  1-hour installation token, and writes `/opt/data/.gh-token` atomically.
- The git credential helper reads that file on each call, so the token rotates
  under a running container. Container env vars cannot be refreshed, which is
  why the file is used.
- Commit identity is `<app_slug>[bot]`. `composition_hermes_github_app_slug`
  defaults to `global_github_helper_bot_name` (group_vars/all.yaml) - the
  fleet-wide GitHub App the agents act as - so renaming the App is a one-line
  inventory change. That App is not the helperbot PAT account above: the two
  are separate GitHub identities, and the PAT account stays a per-role setting.
- Optional override: with `composition_hermes_git_user_name` /
  `composition_hermes_git_user_email` set (both, or neither - a role
  assert enforces the pairing), the `[user]` block is stamped with that
  identity instead. Attribution moves, auth does not: pushes still carry the
  App installation token, so repos the App is installed on keep working.
- Limits: the App reaches only repos it is installed on, so no forks of third-party
  repos. The helperbot PAT (`GH_TOKEN`) is only used when the App is off.

**gh CLI.** With `composition_hermes_gh: true` (needs the App), the role
installs the static `gh` release (`composition_hermes_gh_version`,
Renovate-tracked) to `/opt/data/bin/gh-real` on the data volume. A shim
(`<composition_root>/gh-shim.sh`) is bind-mounted read-only at
`/usr/local/bin/gh`. It reads `/opt/data/.gh-token` per call, so the rotating App
token works, and keeps gh's config in `/opt/data/.config/gh`. `gh` can only do
what the App's permissions and install scope allow; it cannot fork third-party repos.

## Model routing

`composition_hermes_auxiliary_models` maps a Hermes auxiliary task to a
model ID, and `composition_hermes_delegation_model` sets the subagent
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
| `composition_hermes_model` | `{{ llm_default_model }}` | Model ID passed to Ollama |
| `composition_hermes_base_url` | `{{ llm_default_openai_uri }}` | Ollama's OpenAI-compatible endpoint (`https://ollama.{{ domainname_infra }}/v1`, Traefik on camina in front of Malcolm) |
| `composition_hermes_context_length` | `64000` | Hermes' floor for agent use |
| `composition_hermes_terminal_backend` | `local` | Shell tool backend |
| `composition_hermes_mcp_servers` | `{}` | MCP servers for this bot |
| `composition_hermes_disabled_toolsets` | `[]` | Toolset names to drop (`agent.disabled_toolsets`) |
| `composition_hermes_mcp_env` | `{}` | `ENVVAR: value` pairs → `.environment_vars` plus the launch and profile env files for the `${ENVVAR}` in `mcp_servers` - see Tools |
| `composition_hermes_mcp_env_extra_deliveries` | `[]` | `mcp_env` keys delivered to the env files although no `mcp_servers` entry references them: for a profile whose own config.yaml (not rendered here) names its own `${ENVVAR}` placeholders, e.g. a per-profile token |
| `composition_hermes_git_github_login` | `""` | GitHub login to commit as; writes `/opt/data/.gitconfig` - see GitHub section above |
| `composition_hermes_git_user_name` | `""` | Optional `user.name` override for the gitconfig; set together with `_git_user_email`, or neither |
| `composition_hermes_git_user_email` | `""` | Email half of the commit-identity override |
| `composition_hermes_github_app` | `false` | Git via GitHub App installation token (timer-refreshed file); the slug defaults to `global_github_helper_bot_name` |
| `composition_hermes_gh` | `false` | Install `gh` plus token shim; needs `_github_app` |
| `composition_hermes_auxiliary_models` | `{}` | Auxiliary task → model ID; see Model routing |
| `composition_hermes_delegation_model` | `""` | Subagent model; empty = inherit |
| `composition_hermes_webapp` | `false` | Run the gateway Webapp listener (9120): browser UI + mobile apps behind Traefik - see Webapp section |
| `composition_hermes_webapp_port` | `9120` | Webapp listener port (Traefik service label + healthcheck) |
| `composition_hermes_oidc` | `false` | Sign in through Authentik (self-hosted OIDC); needs `_webapp` and an `authentik_oidc_apps` entry |
| `composition_hermes_oidc_app` | `hermes` | Slug of the `authentik_oidc_apps` entry used for issuer, client id and secret |
| `composition_hermes_trusted_proxies` | `172.16.0.0/12` | `dashboard.trusted_proxies` - the Docker block Traefik forwards from; never `/0` |
| `composition_hermes_dashboard_theme` / `_font` | `""` | Passed through to `config.yaml`'s `dashboard:` block |
| `composition_hermes_mobile_app_connector` | `false` | Install the official Hermes mobile connector plugin (pairing + E2EE push) - see Hermes mobile app section |
| `composition_hermes_mobile_app_connector_repo` | `https://github.com/NousResearch/hermes-official-plugins#hermes-mobile-app-connector` | Plugin install source, the catalogue's own `install_identifier` (Git URL + `#subdir`) |
| `composition_hermes_mobile_app_connector_version` | catalogue pin SHA | Commit the role installs and re-pins the plugin to - see Hermes mobile app section |
| `composition_hermes_memory_wiki` | `false` | Install the official Memory Wiki plugin (read-only session and memory browser) - see Memory Wiki section |
| `composition_hermes_memory_wiki_repo` | `https://github.com/NousResearch/hermes-official-plugins#memory-wiki` | Plugin install source (Git URL + `#subdir`) |
| `composition_hermes_memory_wiki_version` | pinned SHA | Commit the role installs and re-pins the plugin to |
| `composition_hermes_memory_wiki_profiles` | `[]` | Profiles besides the launch profile that get the plugin enabled; entries without a home under `data/profiles/` are skipped; each gets its own pinned copy |
| `composition_hermes_api_server` | `false` | Expose the OpenAI-compatible API on 8642, and publish it through Traefik at `hermes-api.{{ domainname_infra }}` |
| `composition_hermes_manage_config` | `true` | Let Ansible own `config.yaml` |
| `composition_hermes_multiplex_profiles` | `false` | Render `gateway.multiplex_profiles: true` on opt-in hosts: the byte-stability pin for the boot's own persist write. In v1.0.8 the mode is multiplex-only once 2+ profiles are registered (the boot settles it and persists the key; an explicit false is rewritten), so this is not a switch that turns multiplexing off - `${ENVVAR}` in `mcp_servers` resolves only from the profile env files, which the role populates. See config.yaml ownership |
| `composition_hermes_share_dir` | `""` | Host path of the shared-work syncthing folder, mounted at `/opt/share` - see Shared work section |
| `composition_hermes_obsidian_vault_dir` | `""` | Host path of an Obsidian vault dataset, mounted read-write at `/opt/obsidian/charlie` - see Obsidian vault section |
| `composition_hermes_agentmemory_profile` | `""` | Name of a second profile wired to agentmemory; empty = none - see the agentmemory section |
| `composition_hermes_agentmemory_profile_description` | coding-profile text | Passed to `hermes profile create --description` |
| `composition_hermes_agentmemory_plugin` | `agentmemory` | Catalog identifier installed into the profile's `plugins/` when absent |
| `composition_hermes_agentmemory_shim_version` | `0.9.40` | `@agentmemory/mcp` tag in the profile's shim entry; keep in step with composition-agentmemory |
| `composition_hermes_agentmemory_url` | `https://agentmemory.{{ domainname_infra }}` | Agentmemory server URL the provider and shim resolve |
| `composition_hermes_agentmemory_secret` | `""` | Shared bearer, delivered to the profile's `.env`; assert refuses empty |
| `composition_hermes_agentmemory_project` | `""` | Optional `AGENTMEMORY_PROJECT_NAME` pin; empty = name projects like opencode does |
| `composition_hermes_agentmemory_mcp_tools` | 3 read tools | Raw MCP names the profile's shim passes through |
| `composition_hermes_managed_scope` | `false` | Write the managed scope (providers, Webapp sign-in, MCP server definitions) to `composition_hermes_managed_scope_dir`, mount it at `/etc/hermes` and stop rendering those into the launch profile's `config.yaml` - see Managed scope |
| `composition_hermes_default_profile_merge` | `false` | Merge declared keys into the launch profile's `config.yaml` instead of rendering it whole; needs the managed scope - see config.yaml ownership |
| `composition_hermes_default_mcp_enabled` | `null` | Managed MCP servers that start on for the launch profile (null = all); written once, then the user's |
| `composition_hermes_profiles` | `{}` | Profiles beside the launch profile, created when missing, and the MCP servers that start on for each (`mcp_enabled`); needs the managed scope - see Profiles and their MCP servers |
| `composition_hermes_agent_skills` | `false` | Sync the agents repo's flagged skills into `composition_hermes_agent_skills_profiles` - see Agent skills section |
| `composition_hermes_agent_skills_repo` | `awfulwoman/agents` | Skills source repo, the Contents API and install identifiers' prefix |
| `composition_hermes_agent_skills_profiles` | `[]` | Profiles the sync script targets; empty = install nothing |
| `composition_hermes_agent_skills_version` | `"1"` | Deploy-side refresh record; bumping it re-pulls main's content once |
| `composition_hermes_beszel` | `false` | Render `data/.beszel.env` for the beszel skill (hub URL + the read-only agents account) |
| `composition_hermes_beszel_url` | `https://beszel.{{ domainname_infra }}` | Hub URL written into the env file |
| `composition_hermes_agent_skills_version_file` | data volume file | Where the last applied `_skills_version` is recorded |

## Secrets

| Secret | Required | Description |
|--------|----------|--------------|
| 1Password `App - Authentik` › `<oidc app> client secret` (default: `hermes client secret`) | when OIDC is on | Authentik OIDC client secret, rendered as `HERMES_DASHBOARD_OIDC_CLIENT_SECRET`; minted by the provision-secrets `authentik-hermes` spec |
| 1Password `App - Hermes Jarvis` › `api server key` | when API server is on | Bearer key for the API endpoint |
| 1Password `App - Beszel` › `agent password` | when `composition_hermes_beszel` is on | Hub's read-only agents account, rendered into `data/.beszel.env` (same field composition-beszel creates and rotates) |

The basic-auth era secrets are gone with the dashboard: 1Password
`Infra - Hermes Jarvis` › `password` and `App - Hermes Jarvis` ›
`dashboard secret` are no longer read by this role - retire both items by
hand. OIDC does not need a generated cookie secret: Hermes signs session
tokens with the IdP-verified flow itself. The Matrix token went with the
Matrix platform (infra#530).

## Volumes

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/data` | Everything Hermes keeps: `config.yaml`, `.env`, `auth.json`, `SOUL.md`, `memories/`, `skills/`, `cron/`, `sessions/`, `logs/` |

## config.yaml ownership

Two modes. With `composition_hermes_default_profile_merge: true` (needs the
managed scope) the role does **not** own the file: Hermes does, as it owns
every other profile's, and the role merges declared keys into it. Otherwise
the role renders the whole file, described further down.

### Declared keys (`composition_hermes_default_profile_merge`)

`templates/default-profile.yaml.j2` declares three kinds of key, applied by
`plugins/filters/hermes_default_config.py` (unit tested) and
`hermes_mcp_seed.py`:

| Kind | What | Behaviour |
|---|---|---|
| enforced | `platforms.api_server.port`, `terminal.backend`, `gateway.multiplex_profiles` (when the host serves profiles) | Put back on every apply. An edit to these in the app is reverted, silently. |
| added to | `plugins.enabled` (the plugins the role installs), `plugins.disabled: [basic]` under OIDC, `agent.disabled_toolsets` | The role adds entries the file lacks and never removes one: a plugin you switch on in the app stays on. |
| seeded once | the `model` block, `auxiliary`, `delegation`, dashboard theme and font, and an `enabled` entry per managed MCP server (`composition_hermes_default_mcp_enabled`, default all on) | Written only where the file has nothing. After that the value is yours and is never reverted. |

- **Write on a difference in value only.** Boot stamps, reformatting and
  migrations Hermes does to its own file never fire `Restart Hermes`, and a
  stale `_config_version` no longer causes a restart on every apply.
- **Fresh volume.** A missing file is created with just the schema version
  (`composition_hermes_config_version`); the merge fills in the rest in the
  same run.
- **Switching a seeded value later.** Change it in the app (or with
  `hermes config set`). The role's value only matters on a fresh volume. An
  endpoint change in Ansible updates the provider in the managed scope but not
  the `model.base_url` already seeded: change that one in the app too.
- **Two settings are handled apart.** `security.allow_lazy_installs: false`
  is pinned in the managed scope (Hermes' boot reads it with that layer applied, so
  the UI refuses a change with a message; it reaches every profile, and
  explicit `hermes plugins install` still works). `gateway.multiplex_profiles`
  is enforced in the launch profile's file and deliberately not pinned in the
  managed scope: the boot reads it raw from this file, and a managed value
  would also reach every profile's own gateway process.
- **Not declared, so yours:** toolsets, skills, every other key.

### Whole-file render (`composition_hermes_default_profile_merge: false`)

Ansible templates `config.yaml` on every run, so `hermes setup` and
`hermes config set` inside the container do not survive. Change the role
variables instead. To hand the file back to Hermes - to run the interactive
provider wizard, say - set `composition_hermes_manage_config: false`.

Hermes rewrote the file itself, too: boot stamped `gateway.multiplex_profiles`
and the default-plugins pass stamped `_default_plugins_installed`, so every
render differed from live and the container restarted on every run just to
erase the stamps. The template now disables that boot write
(`security.allow_lazy_installs: false` - the boot pass refuses before it
records anything, while explicit `hermes plugins install` still works) and
renders the multiplex key on opt-in hosts
(`composition_hermes_multiplex_profiles`), so the deployed file matches its
render byte for byte from the first post-merge run on.

The flag was later found to change runtime behaviour, not just bytes, and
the multiplex opt-out deploy proved what the boot itself does in v1.0.8
(`gateway_multiplex_mode.py`): once two or more profiles are registered the
mode is multiplex-only - `resolve_multiplex_mode` treats an explicit false
as retired (resolved like an unset key), the boot settles multiplex itself
and `persist_resolved_default` writes `gateway.multiplex_profiles: true`
into the file (never on a guard refusal). So the render with the key
omitted changed on every apply and `Restart Hermes` fired against the
boot's own write-back - the churn a5769e5e stopped. The key therefore
renders as `true` on hosts that serve profiles beside the default one,
matching what the boot holds, and the deployed file is byte-identical from
the first post-merge run on. Under multiplex `${ENVVAR}` placeholders in
`mcp_servers` resolve only from the profile env files - the flag is a
byte-stability pin for where the runtime has to end up, not a topology
switch - so the role's env-file tasks deliver the referenced values into
`/opt/data/.env` and each `data/profiles/<name>/.env` (see Tools and the
.env section below); `.environment_vars` keeps carrying the same values for
the rest of the container.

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

The file is also a role input now, not only a shadow risk: the MCP
placeholder keys the `mcp_servers` reference (intersected with non-empty
`mcp_env` values) are delivered here - and into each routed profile's
`profiles/<name>/.env` - by the env-file tasks in `tasks/main.yaml`,
`no_log`, owned by the deploy user at 0600. `lineinfile` maintains the
`KEY=value` lines on every apply, so a hand-edited value survives only
until the next run, and changes notify `Restart Hermes`: a running gateway
memoizes its secret scopes, and only the per-profile startup discovery
re-reads the files. The profile copies are written for the same key set,
so a profile created after a deploy picks its values up on the next apply.

## Isolation: a network of its own

The container is the most privileged workload in the fleet - its terminal tool
runs inside it, and it holds rotating credentials. It can therefore be taken
off the shared `{{ default_docker_network }}` every other composition peers
on, onto a small dedicated bridge: set `composition_hermes_network` on the
host (server-64gb-storage opts in with `hermes-net`). The host's ensure task
creates the network before compose up, the compose file references it as
external (compose must not prune it), and the host's reverse proxy joins it so
the published routes work - `reverseproxy_extra_networks: [hermes-net]` in
that host's vars. Hosts that do not opt in keep the shared network. Consequences
to understand before re-extending it:

- No other container can reach the agent over docker networking, and the
  agent cannot reach its peers sideways - it reaches the LAN at large (so
  Malcolm's Ollama, camina's playrunner and the DNS zone all still work)
  only through the routing layer, never from a peer position on their
  networks.
- Reachability is intentionally via the reverse proxy only. The Webapp and
  API listeners publish through Traefik labels; no host ports.
- composition-common still ensures the shared network EXISTS on the host (it
  creates `{{ default_docker_network }}` for deployments that use it); this
  composition simply never joins it. If hermes ever needs a deliberate peer
  (a future MCP server, say), mount the access by joining THAT network on
  the hermes side - never by widening Traefik's view.

## DNS

Registers subdomains: `hermes` (Webapp) and `hermes-api` (API
server). The API record exists even while the API server is off - the compose
file only routes it when it is on.

## Deploy

The fresh install runs from server-64gb-storage's composition list (with
`composition: hermes`, label `hermes`); the rename is a live no-op on agatha.

```bash
ansible-playbook playbooks/hosts/minipc-8gb-agatha/core.yaml --tags composition -e target_composition=hermes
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
sudo zfs destroy -r <pool>/compositions/hermes
```

Then drop the entry from `compositions:` and re-run `infra-named` on bertha to
retire the CNAME.
