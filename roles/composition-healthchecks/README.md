# Healthchecks

[Healthchecks](https://github.com/healthchecks/healthchecks) is a dead-man's-switch service. A job pings a URL when it runs. If the pings stop, Healthchecks sends an alert. This role runs a self-hosted instance in place of the hosted healthchecks.io account, which has a limit of 20 checks.

It runs on agatha at `healthchecks.{{ domainname_infra }}`, as one container with a SQLite database.

## What it sets up

- The container, with registration closed (`REGISTRATION_OPEN=False`).
- The first account, `composition_healthchecks_admin_email`. It owns one project, named `infra`.
- The project's API key. The roles that make checks use it.
- Outgoing mail through the personal mailbox, as Gatus does.

The account step runs on every deploy (`files/bootstrap.py`). It does nothing when everything matches. When the password or the API key in 1Password changes, the next deploy applies the change.

The new account has an email integration for its own address. Roles that make checks with `channels: "*"` give every check that integration, so alerts go to that inbox. `composition_healthchecks_admin_email` must be an inbox you read.

## Addresses

| Address | Who uses it |
|---------|-------------|
| `https://healthchecks.<domainname_infra>` | People, through Traefik |
| `http://<agatha tailnet address>:8000` | Pings and API calls from the roles and hosts |
| `127.0.0.1:8000` | This role's own health check |

Hosts use the tailnet address because it needs no DNS answer and no certificate. public01 cannot resolve the private name or route to the LAN address. `ALLOWED_HOSTS` lists the tailnet address, because the app answers any other `Host` header with HTTP 400.

The tailnet address is bound when the container starts. If Tailscale is not up by then, the container does not start. Re-run the deploy.

## Secrets

The 1Password item `App - Healthchecks` holds three generated fields. Make them once:

```bash
ansible-playbook playbooks/utility/provision-secrets.yaml -e subject=healthchecks-app
```

| Field | Use |
|-------|-----|
| `secret key` | Django `SECRET_KEY`. Signs sessions and keys the hash of the API key |
| `admin password` | The first account's password |
| `api key secret` | The random part of the API key. The key is `hcw_` plus this value |

Healthchecks stores only a hash of the API key. Changing `secret key` signs everyone out. The next deploy hashes the API key again.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `composition_healthchecks_port` | `8000` | Port in the container, and on the loopback and tailnet addresses |
| `composition_healthchecks_uid` | `10001` | User the container runs as. Owns the data directory |
| `composition_healthchecks_admin_email` | `alert@<personal domain>` | First account, and the inbox that receives alerts |
| `composition_healthchecks_project_name` | `infra` | Name of the project that holds the checks |
| `composition_healthchecks_allowed_hosts` | DNS name, tailnet address, loopback | Names the app answers to |
| `composition_healthchecks_smtp_*`, `_from_email` | The personal mailbox | Outgoing mail |
| `composition_healthchecks_api_key` | `hcw_` + the 1Password field | The key the roles use |
| `composition_healthchecks_heartbeat`, `_heartbeat_interval`, `_heartbeat_timeout`, `_heartbeat_grace` | `true`, `300`, `600`, `300` | The hosted-account heartbeat, in seconds |

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/data` | The SQLite database, mounted at `/data`. Owned by `composition_healthchecks_uid` |
| `{{ composition_config }}/bootstrap.py` | The account script, mounted read-only |

`state: absent` stops the container and leaves the data in place.

## What uses it

`healthchecks_api_url` and `healthchecks_ping_url` (group_vars/infra) point at the tailnet address above. These roles make and ping checks there: `system-zfs-policy` (snapshots), `backups-zfs-server` (pulls), `client-cert-distribution`, `infra-named` (public DNS) and `monitoring-healthchecksio`. Each role finds its check by name and makes it when missing, so a new instance fills itself on the next run of each host.

`composition-playrunner` does not use it: the Playrunner app only pings `https://hc-ping.com`, so its checks stay on the hosted healthchecks.io account.

Every check these roles make is given the account's email integration (`channels: "*"`), so a missed ping emails `composition_healthchecks_admin_email`. Without it a check only changes colour in the web UI.

A check stays `new`, and does not alert, until its first ping.

Every host that runs one of these roles must reach agatha's tailnet address on port 8000. If agatha is down, the tasks that make checks fail on those hosts.

## Monitoring

Gatus checks `/api/v3/status/`. That endpoint returns 200 only when the app can read its database.

## Heartbeat

A Healthchecks instance cannot alert about its own death, so the hosted healthchecks.io account watches it (`composition_healthchecks_heartbeat`, on by default).

- The role makes one check on the hosted account, `<host> - Healthchecks instance`. It expects a ping every 10 minutes and alerts after 5 more. It is attached to the account's **email** integrations only, by id, so other integrations on the account are not used.
- A systemd timer on this host (`healthchecks-heartbeat.timer`, every 5 minutes) runs `/usr/local/bin/healthchecks-heartbeat`. If the local `/api/v3/status/` answers, which needs a working database, it pings the hosted check. If not, it sends the `/fail` ping, which alerts at once.
- If agatha, its network or the timer stops, the pings stop and the hosted account alerts when the period and grace run out.
- The ping URL is in `/etc/healthchecks-heartbeat.env`, mode `0600`, owned by root.
- If the hosted account cannot be reached during a deploy, the role prints a warning and continues. The timer and check from an earlier run keep working.
- `state: absent` stops the timer and leaves the hosted check in place.

It tests the instance and its database. It does not test that mail leaves the instance.

## Deploy

Runs on agatha.

```bash
ansible-playbook playbooks/hosts/minipc-8gb-agatha/core.yaml --tags composition -e target_composition=healthchecks
```

Then run `infra-named` on bertha, to publish the DNS name.

## DNS

Registers subdomain: `healthchecks`
