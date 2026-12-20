# system-apple-calendar-server

This role installs [`apple-calendar-server`](https://github.com/awfulwoman/apple-calendar-server)
as a per-user LaunchAgent on this host. It is a small authorized REST API in
front of the real macOS Calendar app, through `EventKit`.

It is the sibling of [`system-apple-reminders-server`](../system-apple-reminders-server)
and [`system-apple-contacts-server`](../system-apple-contacts-server).
It acts as the calendar backend for [`composition-mcp-pim`](../composition-mcp-pim).
It supports multiple calendars: `GET /calendars`, filtering by calendar, and
writes to named calendars.

## Requirements

- macOS only, and specifically **Malcolm**. Malcolm is the one host in this
  infra that stays logged into a GUI session at all times. EventKit's Calendar
  TCC permission needs this: a headless LaunchDaemon can never see the
  permission prompt or hold the grant.
- `uv`, installed through Homebrew. This role installs it if the host does not
  have it.

The role clones and updates the `awfulwoman/apple-calendar-server` repo itself,
over SSH, into `system_apple_calendar_server_repo_dir`. Set
`system_apple_calendar_server_repo_update: false` to pin
the checkout instead of pulling on every deploy.

## Permission stability (code signing)

This works the same way as the reminders and contacts servers. TCC pins the
Calendar grant to a **code identity**, so the role does **not** launch the
server through `uv run`. An ad-hoc-signed interpreter's cdhash changes on
every `uv sync` or Python upgrade, and this silently drops the grant.

Instead, the role runs `uv sync` and re-signs the interpreter on every deploy
(`scripts/sign_runtime.sh`), then launches the signed interpreter directly
(`.venv/bin/python3 -m apple_calendar_server.main`).

The signing identity is **shared** with the reminders and contacts servers:
all three pin the same `.python-version`, so uv hard-links them to one
CPython file, and `codesign --force` replaces the whole signature — if each
signed with its own identifier, the last deploy would break the other two
grants. The `system-apple-reminders-server` role (deploys first in the host
playbook) owns provisioning and trusting the shared cert
(`awfulwoman-apple-reminders-server-signing`). This role fails fast if it is
missing; otherwise it only re-signs.

Re-signing needs `system_apple_calendar_server_keychain_password` on **every**
deploy, so `sign_runtime.sh` can unlock the login keychain over SSH. Left
empty, the re-sign step still runs but codesign fails headlessly against a
locked keychain — run `scripts/sign_runtime.sh` by hand in a GUI session once.

## One manual step this role cannot automate

The **first** time the LaunchAgent starts, macOS shows a Calendar permission
dialog in Malcolm's GUI session. Someone must click "Allow" in person, once:

```bash
ssh malcolm
launchctl print gui/$(id -u)/com.awfulwoman.apple-calendar-server | grep state
# if not "running", the permission dialog is likely waiting on-screen
```

Thanks to the stable signature, this approval happens only once. It does not
recur after `uv sync` or Python upgrades.

## Variables

| Variable | Default | Description |
|---|---|---|
| `system_apple_calendar_server_repo_dir` | `~/.local/share/apple-calendar-server` | Role-owned runtime checkout (holds the venv the LaunchAgent executes) |
| `system_apple_calendar_server_port` | `4101` | Local port the service listens on |
| `system_apple_calendar_server_bearer_tokens` | 1Password `App - Apple Calendar Server` › `gateway token` | Shared secret. Add this vault key before you run the role |
| `system_apple_calendar_server_default_calendar` | `Calendar` | Calendar (EKCalendar) used when an event names none |
| `system_apple_calendar_server_window_past_days` / `_future_days` | `30` / `365` | Default `GET /events` window when the client sends no `start`/`end` |
| `system_apple_calendar_server_db_path` | `~/.local/state/apple-calendar-server/meta.db` | Sidecar SQLite database: id mapping, LWW timestamps, tombstones |
| `system_apple_calendar_server_keychain_password` | `""` | Login-keychain password, from vault. Needed on every deploy so headless re-signing can unlock the keychain |

## Reaching it from Gateway

Gateway runs on `server-64gb-storage`, a different host, so this server is not
reachable over a shared Docker network. Gateway reaches it over the infra
zone that bertha serves, at
`apple-macmini-m4-16gb-malcolm.xberg.ber.{{ domainname_infra }}` (port `4101`).
There is no public DNS and no Traefik, since Malcolm runs no composition
roles at all.

## Checking status

```bash
ssh malcolm
launchctl print gui/$(id -u)/com.awfulwoman.apple-calendar-server
tail -f ~/.local/share/apple-calendar-server/logs/apple-calendar-server.log
```
