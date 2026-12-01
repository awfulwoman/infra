# system-opencode-container

Runs [opencode](https://opencode.ai) inside a hardened container on the host,
instead of inside a [nono](https://github.com/nolabs-ai/nono) sandbox.

The point is containment at the container boundary rather than the syscall
boundary, so that opencode's own permission rules can be relaxed: an agent that
can only write its workspace and its own state directory has far less to do
with a misjudged command. It also removes two constraints of the nono path —
the sandbox denies writes outside its grants, and opencode v2's background
server cannot be contained, which is why that path forces `--standalone`.

## What it does

- Builds a local image, `opencode-container:<version>`, on the host. Nothing is
  published to a registry.
- Installs `~/.local/bin/opencode-container`, which runs the image with a
  read-only root filesystem, all Linux capabilities dropped,
  `no-new-privileges`, and only the workspace and a private state directory
  writable.
- Mounts the `system-opencode` config directory read-only, so the agent cannot
  rewrite its own permissions, plugins or rules.
- Runs interactive sessions with `--standalone`, so opencode keeps its server
  inside the process instead of spawning a background one (see below).
- Auto-approves every permission that is not explicitly denied (`--auto`), which
  is the point of the boundary: the container is the safety rail, not the prompt.
- Keeps the GitHub App private key off the container: a token is minted on the
  host and mounted as a file.
- Installs toolchains with `mise`, persisted in `~/.opencode-container`.

## Requirements

Docker or Podman on the host, and `system-opencode` for the config directory
and the token minter. The image builds with a plain `docker build`: no BuildKit
feature is used, so the buildx plugin is not required.

## Variables

| Variable | Default | Meaning |
|---|---|---|
| `system_opencode_container_opencode_version` | `2.3.2` | opencode version to install |
| `system_opencode_container_mise_version` | `system_mise_version` | mise release to install |
| `system_opencode_container_base_image` | `debian:13-slim` | runtime base image |
| `system_opencode_container_state_dir` | `~/.opencode-container` | mounted at `/app`, the only persistent writable path |
| `system_opencode_container_config_dir` | `system_opencode_config_dir` | mounted read-only |
| `system_opencode_container_launcher_path` | `~/.local/bin/opencode-container` | launcher location |
| `system_opencode_container_memory` | `4g` | container memory limit |
| `system_opencode_container_cpus` | `4` | container CPU limit |
| `system_opencode_container_mise_tools` | `{gh: 2.105.0, node: 26.13.1}` | toolchains installed into the state directory at role run |
| `system_opencode_container_agentmemory_mcp_version` | `0.9.33` | `@agentmemory/mcp` installed with npm into the state directory |
| `system_opencode_container_git_user_name` | `Global - Git` | commit identity, from 1Password |
| `system_opencode_container_git_user_email` | `Global - Git` | commit identity, from 1Password |

## Using it

```bash
opencode-container                 # this directory is the workspace
opencode-container --memory 8g
opencode-container run "fix the login bug"
OPENCODE_WORKSPACE=~/Code/infra opencode-container
```

Flags before the first non-flag argument are the launcher's (`-w`, `-e`,
`--memory`, `--cpus`, `--host-access`); everything else is passed to the
opencode CLI.

Installing a toolchain is normal mise:

```bash
mise use -g node@22
```

It lands in `~/.opencode-container/.local/share/mise` and is still there next
session. The image ships mise, not a toolchain: `system_opencode_container_mise_tools`
is installed at role run (`gh`, so the GitHub token is usable immediately), and
anything else is installed when asked for.

## GitHub

`system-opencode` already mints a one-hour GitHub App installation token on the
host. This role reuses that: the launcher mints a token into
`~/.opencode-container/github/gh-token` and refreshes it from the host for as
long as the container runs. The credential helper and the `gh` shim read the
file each time they run, so a running session picks up a fresh token without
restarting.

The **directory** is what gets mounted, read-only, at `/run/opencode` — not the
file. A bind mount of one file pins that file's inode, and the refresh writes
atomically (`mktemp` plus `mv`), which replaces the inode. Mounted that way the
container would keep reading the token minted at start-up, watch it expire an
hour later, and never see a refresh. Mounting the directory makes the rename
visible while `:ro` still keeps it read-only inside the container.

The App private key never enters the container, and the container has no way to
mint a token for itself.

## Git identity

Authentication is only half of a working `git commit`: git also needs an author.
The role writes `~/.opencode-container/.gitconfig` with a `[user]` section, which
inside the container is the global config because `HOME` is `/app`.

The name and email are `system_opencode_container_git_user_name` / `_email`,
which default to `global_git_user_name` / `_email` in
`inventory/group_vars/all.yaml`. Those read the **`Global - Git`** item in
1Password: fields `user name` and `user email`. It is the same item
`system-git` reads for a host's own git config, so an agent commits as the same
person from either path, and the repository carries no personal identity.

Provision or change them with:

```bash
export OP_CONNECT_TOKEN_WRITE='<token>'

GIT_USER_NAME='<name>' GIT_USER_EMAIL='<email>' \
  ansible-playbook playbooks/utility/provision-secrets.yaml -e subject=global
```

The values are read from the environment because `-e key=value` cannot carry an
apostrophe: Ansible splits that form with shlex, so `Charlie O'Hara` opens a
quote that never closes.

The spec adds fields without touching the others, so it is safe against the
existing item. The lookup raises if either field is missing, so a deploy fails
loudly rather than leaving an agent that cannot commit.

Only the identity is written. Repository-local settings, and git's own defaults
for everything else, are untouched.

## Why not the upstream image

[pkhamre/opencode-container](https://github.com/pkhamre/opencode-container) is
the reference for the run flags, and this role keeps the same shape. Three
things ruled it out here:

- **It does not build.** Its Dockerfile pins a sha256 for
  `https://opencode.ai/v2/install`, which is a mutable URL. The pin has already
  drifted once and `make build` fails at `b0b60a2`. This role instead installs
  opencode from the versioned npm tarball and verifies it against that
  version's own `dist.integrity`.
- **Distroless conflicts with mise.** Its ADR-0001 rejects shipping `bash`.
  mise's core backends are bash scripts. This role uses Debian slim and gets its
  isolation from the run flags instead.
- **Its secret handling is a fixed allow-list** of six env-var names. This role
  mounts the credential files `system-opencode` already writes.

## Permissions

Sessions run with `--auto`, which approves anything not explicitly denied. The
agent no longer asks before editing files, running commands or reading outside
`/workspace`; it cannot ask anyone, because there is nobody at the terminal it
would be asking.

The rules in `system_opencode_permissions_extra` still refuse. Today that is only
`provider.use opencode` — there is **no** shell deny, so `git push` runs
unattended using the container's GitHub token. To keep a barrier, add the deny
there; `--auto` honours it:

```yaml
system_opencode_permissions_extra:
  - {action: shell, resource: "git push *", effect: deny}
```

`--auto` is a root-command and `run` flag only. Placed before a subcommand it
makes opencode print that subcommand's help instead of running it, so the
launcher adds it per form: `--standalone --auto` for the TUI, and
`--standalone run --auto` for `run`. Other subcommands get `--standalone` alone.

## Why `--standalone`

The config directory is shared with the host, and the host's `opencode serve`
records its own endpoint in `~/.config/opencode/service.json` — including the
Tailscale address it listens on. Left alone, opencode in the container reads that
file, spawns a background server, and fails with:

```
EADDRNOTAVAIL: address not available, listen
```

because that address is not in the container's network namespace. `--standalone`
keeps the server private to the process, which is the same thing the nono wrapper
does for the same reason. Administrative subcommands (`serve`, `auth`, `models`,
`--version` and the rest) have no `--standalone` and are passed through as-is.

If you ever want the container to talk to the host's server instead, that is a
deliberate change: stop sharing `service.json` and point the container at the
host through `--host-access`.

## Trade-offs to be explicit about

- **Network is unrestricted**, in the container and under nono alike.
- **Secrets become environment variables.** Under nono they are injected by the
  proxy and never enter the process environment; here the MCP tokens are
  container env, readable by any command the agent runs. That is a regression,
  accepted in exchange for the filesystem boundary.
- **No compiler in the image.** mise installs prebuilt backends happily
  (`node`, `python`, `ruby`, `go`, `rust`, `aqua:`, `ubi:`, `github:`) but
  anything that builds from source, such as `cargo:` or `go:`-installed tools,
  fails without `cc`. Prebuilt binaries can also need a system library that
  Debian slim does not carry: Node 24 and newer want `libatomic.so.1`, which is
  why `libatomic1` and `libstdc++6` are in the image. A toolchain that fails on
  a missing `.so` needs it added to the Dockerfile, not installed with mise.
- **The workspace mount is read-write**, so the agent can still delete the
  repository it is working in. It cannot touch anything outside it.
- **`opencode` is the container.** `system-opencode`'s wrapper delegates every
  invocation except `serve` to this role's launcher, so the command you type is
  containerised.
- **`serve` is not.** It is a systemd unit that binds a host port, and the
  container publishes none; it stays on the host under nono.

## Not done yet

- `system_opencode_permissions_*` is unchanged; the container just stops asking
  (`--auto`), which is not the same as having narrower rules.

## What the agent is told

`templates/container-rules.md.j2` is written to
`~/.opencode-container/rules/container.md`, which the container sees as
`/app/rules/container.md`. The launcher passes it to opencode through
`OPENCODE_CONFIG_CONTENT`, alongside the shared rules glob, so the container
gets a short brief the host does not: what is writable, what is installed, and
how to add software with mise.

It is deliberately terse. Anything that belongs in the user's project rules
belongs in the project's `AGENTS.md`, not here.

## Image tags

The tag is `<opencode version>-<digest of the rendered Dockerfile>`, for example
`2.3.2-ba8f8c6f`. The digest means an edit to the image definition always
builds, instead of being masked by a tag that already exists — which is how a
missing system library can survive the fix that adds it. Superseded tags are
removed on each run so a 900 MB image does not accumulate per edit.

The base image is pinned by tag (`debian:13-slim`), not by digest, so it tracks
Debian's updates. A base change surfaces as a new tag rather than silently.
