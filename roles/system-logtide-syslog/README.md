# system-logtide-syslog

Forwards a Linux host's syslog to the central Logtide server
([`composition-logtide`](../composition-logtide) on storage). The role installs
rsyslog and deploys one forwarding rule (`/etc/rsyslog.d/90-logtide.conf`) that
sends `*.*` — every facility, every priority — to `logtide.{{ domainname_infra }}`
on the configured port. It runs on every managed Linux host; macOS hosts use
[`system-logtide-fluent-bit-macos`](../system-logtide-fluent-bit-macos) instead,
since macOS has no rsyslog.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `logtide_syslog_host` | `logtide.{{ domainname_infra }}` | Logtide syslog target |
| `logtide_syslog_port` | `514` | Target port (Logtide listens on both UDP and TCP) |
| `logtide_syslog_protocol` | `udp` | `omfwd` protocol: `udp` or `tcp` |

## Design Notes

- The Logtide container publishes port 514 directly (UDP and TCP), not through
  Traefik, so the DNS label must resolve to the Logtide host itself.
- The forward is fire-and-forget: if Logtide is down, messages are dropped, not
  queued.
- rsyslog restarts only when the forwarding rule changes.

## Deploy

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags system-logtide-syslog
```
