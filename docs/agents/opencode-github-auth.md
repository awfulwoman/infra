# How the AI agent talks to GitHub

An explanation of the git and GitHub authentication system that the opencode
agent uses, written for a reader who meets it for the first time. The
authoritative references are
[the server role README](../../roles/composition-opencode/README.md) and
[the local role README](../../roles/system-opencode/README.md).

## The problem this system solves

The user runs an AI agent, opencode, that writes code and pushes it to GitHub.
GitHub must know who sends each push. Humans normally prove their identity with
a credential that stays valid for years. The agent must not have such a
credential, because a hostile party could steal it.

## Two ways to connect

Git can connect to GitHub in two ways: with SSH or with HTTPS.

- **SSH** uses a private key file. The key sits in `~/.ssh` and stays valid for
  years.
- **HTTPS** uses a user name and a password. For a program, the password is a
  *token*. A token is a text string that GitHub creates for one caller, and
  each token has a limited life.

## The agent has no permanent secrets

The agent runs inside a container on camina (the `opencode` composition). The
container has no SSH key, no `gh` login and no GitHub App private key. It cannot
leak what it does not have.

## A bot identity with a one-hour token

The system gives the agent a bot identity: a GitHub App. The App has its own
private key. The key sits on the host, in the composition's root directory
(`/fastpool/compositions/opencode/github-app.pem`, mode 0600), outside every
container.

A systemd timer on the host uses this key and asks GitHub for a token every 45
minutes. GitHub sends back a token valid for one hour. The host writes it,
atomically, to `/fastpool/compositions/opencode/secrets/gh-token`. That
directory is mounted read-only at `/run/opencode` in the container, and the
container's `OPENCODE_GITHUB_TOKEN_FILE` points at the file.

The private key never enters the container, so a prompt-injected agent cannot
mint tokens of its own.

Why a file rather than an environment variable? A server's environment is fixed
at start. A file can change at any time, and every reader sees the new value on
its next read. That is why the token lives in a file and the reader is a helper
program, not a variable.

The **directory**, not the file, is what gets mounted. A bind mount of a single
file pins that file's inode; replacing the file by rename — the atomic write —
leaves the container reading the old inode forever. That was a real bug in the
previous, per-session container, and it is why this one mounts the directory.

## Who uses SSH and who uses HTTPS

Every repo points to GitHub with an SSH address, for example
`git@github.com:awfulwoman/infra.git`. For manual work, the user's git connects
over SSH with the key in `~/.ssh`. The repos keep their SSH addresses, so
manual work stays the same.

Inside the agent container, git is configured through `GIT_CONFIG_*` to replace
every SSH address with an HTTPS address, so the agent always connects over
HTTPS:

| Who | Channel | Credential |
|-----|---------|------------|
| The user, manual git | SSH | the key in `~/.ssh` |
| The agent, git push and fetch | HTTPS (rewritten from SSH) | the one-hour App token |
| The agent, `gh` | HTTPS (GitHub API) | the same token |

During each push, git asks a credential helper for the password. The helper is
baked into the image at `/usr/local/libexec/opencode/git-credential-github`. It
reads the token file and answers with the name `x-access-token` plus the current
token.

## The `gh` helper

The `gh` tool reads its token from an environment variable, so the file trick
alone does not work for it. The image puts a small shim at `/usr/local/bin/gh`.
It reads the token file each time it runs, exports `GH_TOKEN`, and executes the
real binary from `/usr/local/libexec/opencode/gh-real`.

## The local (break-glass) path

`opencode-local` runs opencode on the host inside the nono sandbox instead of
the container. It has its own copy of the same scheme: the wrapper mints a token
before starting, writes it to `~/.config/opencode/gh-token`, and a background
loop refreshes it every 45 minutes for as long as the session lives. Its App
key is `~/.config/opencode-secrets/github-app.pem`. Nothing is mounted, so the
file is read directly and the inode problem cannot occur.

## How the system grew

The commit history of this repo shows the lessons:

- **Nov 12:** First version. Git inside the sandbox could not read the App key,
  so pushes went out with an empty token. The fix: the wrapper creates the
  token outside the sandbox.
- **Nov 14:** `gh` receives its own config directory inside the sandbox. It no
  longer reads the long-lived login of the user.
- **Nov 15:** The token file and the 45-minute refresh loop arrive. Before this
  change, a session older than one hour pushed with an invalid token.
- **Dec 1:** The per-session container bind-mounted the token *file* and replaced
  it by rename, so the token was minted once at start-up and never refreshed.
  Fixed by mounting the directory. Its other costs (a container and a refresher
  per session, a token minted at every launch, orphaned refreshers) led to the
  composition, which is now the normal path.

## The security payoff

If a hostile party takes control of the agent, it holds no permanent key. It
holds one token that becomes invalid within the hour, and the App reaches only
the repos where the user installed it. The App has only two permissions: read
and write for git content, and read and write for issues.
