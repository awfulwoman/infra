# system-logtide-fluent-bit-macos

Ships a macOS host's log files to the central Logtide server
([`composition-logtide`](../composition-logtide) on storage). macOS has no
rsyslog, so instead of [`system-logtide-syslog`](../system-logtide-syslog) this
role runs Homebrew's [Fluent Bit](https://fluentbit.io) as a per-user LaunchAgent
(`com.awfulwoman.fluent-bit-logtide`), tails log files, parses them, and POSTs
JSON lines to the Logtide HTTPS ingest API with an API key.

## What it does

1. Installs `fluent-bit` via Homebrew.
2. Deploys `fluent-bit.conf` and `parsers.conf` to
   `{{ awfulwoman_opt_dir }}/fluent-bit-logtide` (with `no_log` — the config
   embeds the API key).
3. Deploys the LaunchAgent, which runs `/opt/homebrew/bin/fluent-bit -c
   <config>/fluent-bit.conf` at login, kept alive, logging to
   `~/Library/Logs/fluent-bit-logtide/`.
4. Reloads the agent when the config, plist, or package change.

## Inputs

Built-in tails (`system_logtide_fluent_bit_macos_inputs`), each with a parser
and a `service` label shown in Logtide:

| Name | Path | Parser | Service |
|---|---|---|---|
| `system_log` | `/var/log/system.log` | `syslog_macos` (BSD syslog regex) | `macos-system-{{ host_name }}` |
| `ollama` | `~/.ollama/logs/server.log` | `ollama` (logfmt) | `ollama-{{ host_name }}` |

The Ollama tail only works when Ollama's own plist redirects stdout to that
file (`StandardOutPath`); otherwise set `enabled: false` on it and use
`log show --process ollama`. Add more tails via
`system_logtide_fluent_bit_macos_extra_inputs` with the same fields
(`name`, `enabled`, `path`, `service`, `parser` — `json` or `none` also exist).
Each input keeps a `.db` tail offset file, so shipping resumes where it stopped.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `system_logtide_fluent_bit_macos_api_host` | `logtide.{{ domainname_infra }}` | Logtide HTTPS API host |
| `system_logtide_fluent_bit_macos_api_port` | `443` | HTTPS port |
| `system_logtide_fluent_bit_macos_api_key` | 1Password `App - Logtide` › `fluent bit api key` | Sent as `X-API-Key` to `/api/v1/ingest/single` |
| `system_logtide_fluent_bit_macos_config_dir` | `{{ awfulwoman_opt_dir }}/fluent-bit-logtide` | Config, parsers, tail `.db` files |
| `system_logtide_fluent_bit_macos_log_dir` | `~/Library/Logs/fluent-bit-logtide` | Agent stdout/stderr |
| `system_logtide_fluent_bit_macos_inputs` | `system_log` + `ollama` (above) | Built-in tail inputs |
| `system_logtide_fluent_bit_macos_extra_inputs` | `[]` | Extra tail inputs |

## Deploy

```bash
ansible-playbook playbooks/hosts/apple-macmini-m4-16gb-malcolm/core.yaml --tags system-logtide-fluent-bit-macos
```
