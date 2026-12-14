# system-apple-contacts-server

This role installs [`apple-contacts-server`](https://github.com/awfulwoman/apple-contacts-server)
as a per-user LaunchAgent on this host. It is a small authorized REST API in
front of the real macOS Contacts app, through the `Contacts` framework.
[`composition-gateway`](../composition-gateway) uses it as its contacts
backend, in place of the earlier Radicale/CardDAV backend.

## Requirements

- macOS only, and specifically **Malcolm**. Malcolm is the one host in this
  infra that stays logged into a GUI session at all times. The Contacts
  framework's TCC permission needs this: a headless LaunchDaemon can never see
  the permission prompt or hold the grant.
- `uv`, installed through Homebrew. This role installs it if the host does not
  have it.

The role clones and updates the `awfulwoman/apple-contacts-server` repo
itself, over SSH, into `system_apple_contacts_server_repo_dir`. Set
`system_apple_contacts_server_repo_update: false` to pin the checkout instead
of pulling on every deploy.

## Permission stability (code signing)

macOS TCC pins the Contacts grant to a **code identity**. The role does
**not** launch the server through `uv run`. That command spawns an
ad-hoc-signed interpreter. The cdhash of that interpreter changes on every
`uv sync` or Python upgrade, and this silently drops the grant. Instead the
role:

1. runs `uv sync` on the venv,
2. re-signs the interpreter with the shared stable identity on every deploy
   (`scripts/sign_runtime.sh`), and
3. launches the signed interpreter directly from the plist
   (`.venv/bin/python3 -m apple_contacts_server.main`).

The signing identity is **shared** with the reminders and calendar servers:
all three pin the same `.python-version`, so uv hard-links them to one
CPython file, and `codesign --force` replaces the whole signature — if each
signed with its own identifier, the last deploy would break the other two
grants. The `system-apple-reminders-server` role (deploys first in the host
playbook) owns provisioning and trusting the shared cert
(`awfulwoman-apple-reminders-server-signing`). This role fails fast if it is
missing; otherwise it only re-signs.

Re-signing needs `system_apple_contacts_server_keychain_password` on **every**
deploy, so `sign_runtime.sh` can unlock the login keychain over SSH. Left
empty, the re-sign step still runs but codesign fails headlessly against a
locked keychain — run `scripts/sign_runtime.sh` by hand in a GUI session once.

## One manual step this role cannot automate

The **first** time the LaunchAgent starts, macOS shows a Contacts permission
dialog in Malcolm's GUI session. Someone must click "Allow" in person, once:

```bash
ssh malcolm
launchctl print gui/$(id -u)/com.awfulwoman.apple-contacts-server | grep state
# if not "running", the permission dialog is likely waiting on-screen
```

Until that happens, the service starts, but every Contacts framework call
blocks or fails. Thanks to the stable signature, this approval happens only
once. It does not recur after `uv sync` or Python upgrades.

## Variables

| Variable | Default | Description |
|---|---|---|
| `system_apple_contacts_server_repo_dir` | `~/.local/share/apple-contacts-server` | Role-owned runtime checkout (holds the venv the LaunchAgent executes) |
| `system_apple_contacts_server_port` | `4102` | Local port the service listens on |
| `system_apple_contacts_server_bearer_tokens` | 1Password `App - Apple Contacts Server` › `gateway token` | Shared secret. Also set as `composition_gateway_contacts_server_bearer_token` |
| `system_apple_contacts_server_db_path` | `~/.local/state/apple-contacts-server/meta.db` | Sidecar SQLite database: id mapping only, no LWW or tombstones (see the service's own README) |
| `system_apple_contacts_server_keychain_password` | `""` | Login-keychain password, from vault. Needed on every deploy so headless re-signing can unlock the keychain |

## Reaching it from Gateway

Gateway runs on `server-64gb-storage`, a different host, so this server is not
reachable over a shared Docker network. `composition-gateway` reaches it over
the infra zone that bertha serves, at
`apple-macmini-m4-16gb-malcolm.xberg.ber.{{ domainname_infra }}`. There is no
public DNS registration and no Traefik, since Malcolm runs no composition
roles at all.

## Checking status

```bash
ssh malcolm
launchctl print gui/$(id -u)/com.awfulwoman.apple-contacts-server
tail -f ~/.local/share/apple-contacts-server/logs/apple-contacts-server.log
```
