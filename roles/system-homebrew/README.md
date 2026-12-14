# system-homebrew

This role installs [Homebrew](https://brew.sh/) on macOS (Apple Silicon and
Intel) and Linux, then installs lists of formulae and casks. It handles
architecture-specific binary paths automatically. On Linux, it installs
build prerequisites through apt and configures `shellenv` in `~/.bashrc`.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `system_homebrew_formulae` | `[]` | Formulae to install |
| `system_homebrew_casks` | `[]` | Casks to install (macOS only) |
| `system_homebrew_bin` | platform/arch-specific | Brew binary path, resolved per OS and architecture |

During installation, the role adds a temporary passwordless sudo rule. It
always removes the rule afterward.
