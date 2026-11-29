# system-mise

Installs [mise](https://mise.jdx.dev/) and declares the host's per-user tools in
its global config. Replaces `system-homebrew` on hosts where Homebrew was only
used to install command-line tools.

## What it does

- Downloads the pinned mise release binary from GitHub Releases and verifies it
  against the release's `SHASUMS256.txt`.
- Writes `~/.config/mise/config.toml` from `system_mise_tools`, with a
  `minimum_release_age` floor.
- Locks the tools (`mise lock --global`) and installs them (`mise install
  --locked`). Checksums are checked on download; backends that publish
  provenance (GitHub attestations, cosign, SLSA) record it in `~/.config/mise/mise.lock`.
- Puts the shims directory on `PATH` in `~/.bashrc`, after the existing `PATH`,
  so `pre-commit`, `gh` and friends work in an interactive shell without mise
  activation and `~/.local/bin/opencode` (the sandboxing wrapper) still wins.
- Installs `system_mise_apt_packages` through apt. These are distribution
  packages that do not belong to a per-user tool manager, such as exiftool.
- Optionally removes the `eval "$(brew shellenv)"` line that
  `system-homebrew` wrote into `~/.bashrc`.

It does not uninstall Linuxbrew. That is a separate, deliberate step once the
host is verified.

## Variables

| Variable | Default | Meaning |
|---|---|---|
| `system_mise_version` | `2026.11.14` | mise release to install |
| `system_mise_tools` | `{}` | `name: version` mapping, e.g. `nono: "0.82.0"` |
| `system_mise_apt_packages` | `[]` | apt packages, e.g. `libimage-exiftool-perl` |
| `system_mise_minimum_release_age` | `24h` | release-age floor for non-exact requests |
| `system_mise_remove_brew_shellenv` | `true` | remove the old Homebrew shellenv line |

Use a backend-qualified name when the registry default is not the backend you
want. `opencode` defaults to the npm backend; `aqua:anomalyco/opencode` installs
the prebuilt binary instead.

## Why

- Tools are per-user and need no `sudo`; the version of each tool is explicit.
- The global lockfile records download URLs and checksums, so a reinstall is
  reproducible and a tampered artifact fails loudly.
- The same mechanism covers Linux and macOS, which Homebrew on Linux does not
  do well (it needs build tools and a writable `/home/linuxbrew`).

## Services

mise shims resolve the tool version from `~/.config/mise/config.toml`, so they
work in a `systemd` unit or `launchd` plist that never loads a shell. Point
service definitions at `~/.local/share/mise/shims/<tool>`. A service that needs
a fixed version should pin it in `system_mise_tools` rather than rely on a
project's `mise.toml`.

## Cutover on a host that used Linuxbrew

1. Run the host playbook for the roles this touches:

   ```sh
   ansible-playbook playbooks/hosts/<host>/core.yaml --tags system-mise,system-opencode
   ```

   `system-opencode` rewrites the wrapper and the nono profile, and the wrapper
   change restarts `opencode-serve`. Run this from Semaphore (the
   `<host>: core (local)` template runs the working checkout) rather than from
   inside an agent session, because the restart ends that session.

2. Verify the tools resolve without activation:

   ```sh
   opencode --version; nono --version; pre-commit --version
   herdr --version; rg -V | head -1; exiftool -ver
   ```

3. Remove Linuxbrew only after that, as its owner:

   ```sh
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/uninstall.sh)"
   ```

   The system python3 on Ubuntu covers what Linuxbrew's python did for the
   pre-commit hooks (`python3-yaml` and `python3-venv` are present on camina).

To roll back, restore the `system-homebrew` role and its formulae in the host
vars and run the playbook again.

## Not a Homebrew replacement

mise does not implement `brew services` and its cask support differs from
Homebrew's trust model. See `docs/research/mise-vs-homebrew.md`. Keep
`system-homebrew` on macOS hosts and on any host that still needs Homebrew-only
features.
