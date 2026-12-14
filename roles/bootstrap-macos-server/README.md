# Bootstrap macOS Server

This role does the first-time setup for a macOS server (currently malcolm, a Mac Mini): hostnames, shell environment, and the pieces a headless server needs.

## What it does

- Sets the macOS hostnames (`HostName`, `ComputerName`, `LocalHostName`) to `host_name_short`.
- Applies `system-environment` for consistent shell environment variables.
- Installs oh-my-zsh and configures it in `.zshrc` (theme `maran`, plugin `git`).
- Adds a `.zshrc` block that remaps the `TERM` variable from `xterm-256color-ghostty` to `xterm-256color` for SSH connections from the Ghostty terminal. Without this, many CLI tools render incorrectly, because they do not recognize the Ghostty terminfo entry.
- Lets the `admin` group run the DNS flush commands (`dscacheutil`, `killall -HUP mDNSResponder`) without a password.
- Removes GarageBand, iMovie, Keynote, Numbers, and Pages. These large apps use disk space and serve no purpose on a server.
- Runs `system-tailscale-macos`, which installs headless `tailscaled` (Homebrew formula plus LaunchDaemon), enrols the host and pins its Tailscale address — the Tailscale galaxy role does not support macOS.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `bootstrap_macos_server_zsh_theme` | `maran` | oh-my-zsh theme |
| `bootstrap_macos_server_zsh_plugins` | `[git]` | oh-my-zsh plugins |

`host_name_short` comes from the host's `host_vars`.

## Dependencies

This role depends on `system-homebrew`, declared in `meta/main.yaml`. This makes sure that Homebrew is available before the role runs, because later roles on this host use it.

## Deploy

```bash
ansible-playbook playbooks/hosts/apple-macmini-m4-16gb-malcolm/core.yaml --tags bootstrap-macos-server
```
