# Mail Archive Server

[mail-archive-server](https://github.com/awfulwoman/mail-archive-server) is a multi-account mail archive: it syncs IMAP mailboxes into a local Maildir with mbsync and serves fast search over the result (full text, sender, date range, attachment presence) as a REST API. Sync and index are one deployable unit, run from the published `ghcr.io/awfulwoman/mail-archive-server` image.

Deliberately unreachable from outside: no Traefik labels, no published port, no DNS. It shares the compositions Docker bridge network with `composition-mcp-email`, its only consumer, which reads it at `http://mail-archive-server:4103` with a bearer token. The access token is the actual security boundary — the service serves every account by default.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `composition_mail_archive_server_port` | `4103` | Container listen port |
| `composition_mail_archive_server_imap_accounts` | `[]` | Accounts to sync: `{name, host, username, password, port?, patterns?}`. `name` must match `^[a-z0-9][a-z0-9_-]*$` and becomes the Maildir directory and the API account name — renaming re-downloads the account. With none set, the service only serves search over whatever the Maildir already holds. Gmail accounts want `patterns: '* !"[Gmail]/All Mail"'` so messages are not archived twice |
| `composition_mail_archive_server_sync_interval_seconds` | `3600` | Sync interval |
| `composition_mail_archive_server_exclude_folders` | `Trash,Junk` | Folders never archived |
| `composition_mail_archive_server_tokens` | gateway entry | Access tokens: `{label, secret, accounts}`. `accounts` is `*` (default) or a comma-separated allowlist; at least one token is required or the service refuses to start |
| `composition_mail_archive_server_maildir_path` | `{{ composition_root }}/mail` | Maildir root, owned by the composition |
| 1Password `App - Mail Archive Server` › `gateway token` | *(1Password)* | Gateway's bearer token |

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_root }}/mail` | The Maildir — mail deleted server-side that exists nowhere else (`policy: critical`, meta#6) |
| `{{ composition_config }}` | Index database (`index.db`) and mbsync state (`mbsyncrc`) |

Never point `composition_mail_archive_server_maildir_path` at the retired `system-emailbackup` Maildir at `/slowpool/charlie/email`: concurrent mbsync runs against one state directory corrupt it. On a fresh deploy the Maildir starts empty and the service re-syncs from IMAP.

## Deploy

Runs on storage; its accounts come from that host's `charlie_email_accounts` list.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mail-archive-server
```

## DNS

Registers none (`composition_dns_subdomains: []`) — reached only from the gateway over the shared Docker network.
