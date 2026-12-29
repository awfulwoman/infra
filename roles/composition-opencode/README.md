# composition-opencode

One long-lived [opencode](https://opencode.ai) **server** in a hardened
container, with thin clients attaching to it. The server owns sessions,
configuration, plugins, permissions and tool execution, so one database, one
auth store, one toolchain and one token are shared by construction, and a
session survives a client disconnect or a container restart.

The image comes from [`awfulwoman/opencode-server`](https://github.com/awfulwoman/opencode-server),
built and tested by GitHub Actions. The reference pin lives in
`templates/docker-compose.yaml.j2` so Renovate's docker-compose manager bumps it.

## Model

- **Server**: `opencode serve` in the container, on the loopback and the
  Tailscale address only. No Traefik route: an agent with shell access does not
  belong behind a public hostname.
- **Clients**: `opencode` on this host is a thin wrapper that adds
  `--server` and the password. It renders prompts; it runs no tools. When an
  interactive session ends it prints the session id and a resume line, so a
  conversation can be picked up by id. `opencode-local` is the break-glass
  path, the standalone wrapper owned by `system-opencode`.
- **Telling the two apart**: the paths are distinguishable at every layer. The
  terminal tab title names the path (`opencode (container)` against
  `opencode-local (host)`); the TUI's own title updates are off, so it does not
  overwrite the label. In `ps`/`ss`, this client shows `--server <url>` against
  the composition's fixed port (default 4096, loopback and tailnet), while an
  `opencode-local` session runs `--standalone` with a private server on an
  ephemeral `127.0.0.1` port. Sessions live in separate databases — this
  composition's under `composition_opencode_data_dir`, `opencode-local`'s in
  `~/.local/share/opencode/opencode.db` — so an explicit `-s <id>` is guarded
  here: an id that is not on the server fails loudly, naming
  `opencode-local -s` as the other path's command, instead of silently
  resuming an empty context. `-s` means "continue, or create if it does not
  exist", so the wrong path would otherwise mint a blank session under the id
  you meant.
- **Sessions**: rows in `/app/.local/share/opencode/opencode.db`, on the
  compositions dataset. They survive every restart; work in flight does not.
- **Token**: a host systemd timer mints a GitHub App installation token every
  45 minutes into `secrets/gh-token`. The App private key never enters the
  container, so a prompt-injected agent cannot read it. The image, not this
  role, is what puts the token to work: its `gh` wrapper and its system git
  config read the file on every call, so `gh issue create` and `git push` keep
  working across rotations with no environment to keep in step.

## Mounts

| Host | Container | Mode |
|---|---|---|
| `{{ composition_opencode_data_dir }}` | `/app` | rw — session db, auth, mise |
| `{{ composition_opencode_config_dir }}` | `/app/.config/opencode` | ro |
| each `composition_opencode_mounts` source | its `target`, e.g. `/awfulwoman` | rw |
| `{{ composition_root }}/secrets` | `/run/opencode` | ro |

The secrets **directory** is mounted, not the token file: the host replaces the
file by rename, and a file bind mount pins the inode, which is how the previous
container served a token minted once at start-up and never again.

Add another project by adding an entry to `composition_opencode_mounts`, for
example `{source: "~/Code/employer", target: /employer}`. Only the composition
can add one — inside the container the agent sees a fixed set of mounts — and
the first entry is the working directory a new session starts in.

## No Docker in the container

The image ships a Docker client and no daemon. `docker compose config` works;
`build`, `run`, `ps` and `logs` do not. Application images are built and tested
by GitHub Actions, and privileged work goes through Playrunner. That is the
trade for keeping the container a real boundary: a socket, DinD or a remote
builder is root on the host.

## Variables

| Variable | Default | Meaning |
|---|---|---|
| `composition_opencode_mounts` | `~/Code/awfulwoman` → `/awfulwoman` | read-write project mounts; the first is the working directory |
| `composition_opencode_workdir` | first mount's target | the directory a new session starts in |
| `composition_opencode_port` | `4096` | API port, bound to loopback and the tailnet address |
| `composition_opencode_password` | `App - OpenCode` › serve password | required by every client |
| `composition_opencode_memory` / `_cpus` | `6g` / `3.5` | one budget for every session |
| `composition_opencode_data_dir` | `{{ composition_config }}/data` | session state, on the critical dataset |
| `composition_opencode_github_token_refresh_minutes` | `45` | token timer interval |
| `composition_opencode_server_url` | tailnet address | what the client wrapper connects to |
| `composition_opencode_remove_legacy` | `true` | remove `system-opencode-container`'s leftovers once the migrated database exists |

## Cutover and rollback

The session database moves from `~/.opencode-container` to
`{{ composition_opencode_data_dir }}`. Stop the old containers first (their
refreshers die with them), move the tree, start the composition, and check
`session list` shows the pre-existing sessions.

Rollback: stop the composition, move the tree back, restore the previous roles.
Sessions are unaffected either way because they are data, not processes.

## Snapshot before a version bump

The dataset carries the `critical` policy: 36 hourly, 30 daily, 3 monthly and 5
yearly snapshots, a backup-server copy and an off-site push. A newer image may
migrate the database forward, so take a snapshot before the bump and never point
an older image at a migrated database.
