# mise instead of Homebrew: pros and cons for this infra

Researched 2026-11-29. Primary sources only: mise's own docs and source at
`jdx/mise` `main` (`f5a35fad`), Homebrew's docs, manpage and release metadata.
`UNVERIFIED` marks a claim I did not confirm in a primary source.

Short answer: mise can now replace Homebrew as an *installer* (it pours Homebrew
bottles itself, without `brew`), but it cannot replace three things this infra
depends on: `brew services`, Homebrew's cask trust model, and native Ansible
modules. The clear win for mise is per-user development toolchains, especially on
camina, where Linuxbrew is a poor fit.

## 1. How Homebrew is used here today

Two managed hosts plus one personal playbook:

| Where | What |
|---|---|
| `apple-macmini-m4-16gb-malcolm` (macOS, Apple Silicon) | `system-homebrew` role: 9 formulae, 1 cask, plus 15 role-level `community.general.homebrew` calls |
| `minipc-8gb-camina` (Ubuntu, x86_64) | `system-homebrew` role installs Linuxbrew at `/home/linuxbrew/.linuxbrew`: `opencode`, `nono`, `pre-commit`, `exiftool`, `gh` |
| `playbooks/groups/personal/macos.yaml` (`hosts: localhost`) | ~22 formulae and ~20 casks for the laptop, including `upgrade_all: true` |

Blast radius in the repo:

- 20 roles call `community.general.homebrew` or `homebrew_cask` directly.
- 36 hardcoded `/opt/homebrew` or `/home/linuxbrew` paths in roles.
- 11 `launchd` plists put `/opt/homebrew/bin` on `PATH`.
- `AGENTS.md` and `.opencode/rules/python.md` make Homebrew the source of
  `ansible`, `pre-commit` and `pytest`.
- `inventory/host_vars/*/core.yaml` holds the declarative package lists.

What each category actually needs:

| Category | Examples | Homebrew feature used |
|---|---|---|
| CLI tools | `jq`, `git`, `ffmpeg`, `wget`, `direnv`, `watch`, `herdr`, `pocket-tts`, `exiftool`, `pre-commit` | formula + `PATH` |
| Language runtimes | `uv` (7 roles), `nvm` | formula, then uv/nvm manage the runtime |
| Daemons | `tailscale`, `ollama`, `fluent-bit`, `syncthing`, `colima` | formula plus a service |
| Boot service | `tailscaled` | `sudo brew services start tailscale` → `/Library/LaunchDaemons` |
| GUI apps | `obsidian`, laptop casks (`docker`, `tailscale`, `google-chrome`, …) | cask |
| Removal | Tailscale GUI cask is removed declaratively | `homebrew_cask: state: absent` |
| Orchestration | all of the above | `community.general.homebrew*` modules from Ansible |

Two details matter for the comparison:

1. The macOS services run under `launchd` as the SSH user (ollama, syncthing,
   TTS servers), except `tailscaled`, which is a root LaunchDaemon started by
   `brew services`. The gateway's TCC grants are tied to the `uv`/`python`
   binaries behind `/opt/homebrew`.
2. Every formula used here has a bottle for `arm64_tahoe`/

   `arm64_sequoia` and `x86_64_linux` (checked against `formulae.brew.sh`), so
   source builds are not part of the normal path.

## 2. What mise is in late 2026

mise started as an asdf replacement (runtime versions per project). It now has
two layers that matter here.

**[tools]** — per-project, per-user tool versions with shims or shell
activation, installed from backends (`aqua`, `github`, `npm`, `pypi`, `cargo`,
`go`, `http`, …). Verified registry entries exist for `opencode`
(`aqua:anomalyco/opencode` and an npm fallback), `nono` (`github:`, attestations
since 0.66.0), `pre-commit` (`aqua:`), `exiftool`, and `uv` (`aqua:astral-sh/uv`).

**[bootstrap]** — declarative machine setup applied by `mise bootstrap`:
packages (`apt`, `dnf`, `brew`, `brew-cask`, `winget`, …), files, users and
groups (Linux), services, macOS LaunchAgents and LaunchDaemons, systemd units,
Docker Compose, dotfiles, git config, macOS defaults, and SSH hosts. It has
`status --missing` (exit 1 on drift), `plan --detailed-exitcode` (`0` clean,
`2` changes, `1` unknown), and `apply --dry-run`.

The parts that would replace Homebrew:

| Homebrew feature | mise equivalent | Limitation |
|---|---|---|
| `brew install jq` | `[bootstrap.packages] "brew:jq"` | no `brew` needed; pours bottles from ghcr.io |
| `brew install --cask obsidian` | `"brew-cask:obsidian"` | macOS apps only; Linux fonts only |
| `brew services start tailscale` | `[bootstrap.macos.launchd.daemons]` | you write the daemon yourself; **mise does not implement `brew services`** |
| `brew upgrade` | `mise bootstrap packages upgrade --manager brew` | no `brew outdated`, no dependents upgrade |
| `brew pin` | none | bottles exist only for the current version |
| `homebrew_cask: state: absent` | none | `brew` and `brew-cask` do not support `state = "absent"` |
| Brewfile | `mise.toml` | no lock for host packages, same as a Brewfile |

## 3. Head to head, category by category

### 3.1 CLI tools and runtimes

Both can install the same bottles. The differences are operational.

mise:

- Installs into the standard Homebrew prefix itself, and writes
  Homebrew-compatible receipts, so `brew list` sees mise-installed formulae and
  mise sees brew-installed ones. A gradual migration is possible.
- Is a single Rust binary, per-user, no Ruby, no `sudo` for formulae.
- Adds lockfiles (`mise.lock`: version, URL, sha256 per platform), `--locked`,
  `mise lock --check`, a 24-hour default `minimum_release_age`, and provenance
  checks (SLSA, cosign, minisign, GitHub attestations) for the backends that
  publish them.
- Removes the need for Linuxbrew on camina: `opencode`, `nono`, `pre-commit`,
  `exiftool` and `uv` all have `[tools]` backends. `gh` is `UNVERIFIED` (no
  `registry/gh.toml`; it may be an alias).
- `[tools]` replaces `nvm` with one mechanism, and already understands the
  repositories' `.python-version` files once enabled.

Homebrew:

- Handles dependency conflicts, upgrades of dependents, and `brew bundle`.
- Installs per-user formulae without sudo, but needs a writable prefix; the
  current role grants temporary passwordless `sudo` to create it.
- Has no lockfile. `brew pin` holds a version, but there are no checksums and no
  reproducible install; `brew upgrade` is rolling by design.

For this infra the version-pinning story is the strongest mise argument, because
the fleet is provisioned from Ansible and a lockfile would give the same
reproducibility the Python services already get from `uv.lock`.

### 3.2 GUI apps and casks

This is where mise is weakest, and the gap is not only features.

- mise's `brew-cask` manager installs macOS apps from Homebrew's cask API
  without Homebrew, and leaves casks that Homebrew installed alone. It records
  its own casks in `/opt/homebrew/Caskroom`; by default `brew` does not see them
  (`brew doctor` reports the Caskroom entry as invalid). Only
  `homebrew_metadata = true` hands them back to `brew`, which then owns them.
- mise **strips the `com.apple.quarantine` attribute** from downloaded archives
  and installed app bundles ("so Gatekeeper doesn't block the app", in
  `crates/mise-system-packages/src/brew/cask/mod.rs`). Homebrew does the
  opposite: it applies quarantine so Gatekeeper checks the app, and it audits
  official casks against Gatekeeper, deprecating ones that fail. On a laptop
  with 20 casks, that is a real reduction in defence.
- Replacing an app bundle can make macOS **drop the app's Privacy & Security
  permissions** (mise documents this; it applies to the TCC grants this infra
  works hard to keep).

Verdict: keep Homebrew for casks. The only cask on a managed host is Obsidian,
and the laptop set is exactly the case where Homebrew's notarisation and audit
policy earns its keep.

### 3.3 Services and boot daemons

`brew services` is the one Homebrew feature with no mise equivalent:
"mise does not implement `brew services`."

The concrete loss is `tailscaled`. Today one task does:

```yaml
ansible.builtin.command: /opt/homebrew/bin/brew services start tailscale
```

with `become: true`, which writes a root `LaunchDaemon` from the formula's own
service block. Under mise you would either:

- declare a `[bootstrap.macos.launchd.daemons]` entry and reproduce the
  `tailscaled` arguments yourself (mise writes
  `/Library/LaunchDaemons/dev.mise.<name>.plist`, `root:wheel`, `0644`, and
  loads it with `launchctl bootstrap system`), or
- keep Homebrew installed for this one service.

mise's daemon support is otherwise good: `requires_paths` stops a restart loop
before the binary exists, `--dry-run` and `status` are honest, and user services
work on macOS and Linux. But the service definition becomes ours to maintain,
and it lives in a second configuration system.

### 3.4 Supply chain

Homebrew (from its own security guide):

- every package change is human-reviewed; names are curated, so typosquats are
  rejected;
- default installs use **JWS-signed** API metadata, not locally evaluated Ruby;
- bottles are built by Homebrew's sandboxed CI and checksummed;
- `HOMEBREW_VERIFY_ATTESTATIONS` verifies bottle provenance against Sigstore;
- install steps are sandboxed, and casks pass Gatekeeper;
- cooldowns exist for npm/PyPI/Cargo resources used inside formulae.

mise:

- verifies downloads per backend, including attestations and signatures where
  the upstream publishes them, and records what it verified in `mise.lock`;
- delays new releases by 24 hours by default (`minimum_release_age`);
- has a config-trust model, safe mode and paranoid mode, and verifies its own
  self-updates;
- but its `brew` backend reads `formulae.brew.sh`'s plain per-package JSON and
  checks the bottle's sha256 against it. The code
  (`crates/mise-system-packages/src/brew/api.rs`) contains no JWS or signature
  check for that metadata, so mise loses one of Homebrew's cross-checks.
- `brew-cask` drops quarantine, as above.

So mise is stronger on *reproducibility* (lockfile, release-age delay) and
weaker on *metadata authenticity* for the brew path, and clearly weaker for
casks.

### 3.5 Ansible and idempotency

`community.general` has `homebrew`, `homebrew_cask`, `homebrew_services` and
`homebrew_tap`; it has no `mise` module. Under mise every package task becomes a
`command`/`shell` task with `changed_when`/`failed_when` derived from exit codes,
or one `mise bootstrap packages apply --yes` per host.

That is workable — mise prints `--dry-run` output and gives
`status --missing`/`plan --detailed-exitcode` — but it is less precise than
Ansible's native modules, and `--yes` is needed because mise prompts without a
terminal.

The larger question is ownership. mise's `[bootstrap]` covers almost exactly what
Ansible covers here (packages, files, services, launchd, dotfiles, users). Either:

- Ansible stays the orchestrator and calls `mise bootstrap packages ...`, with
  package lists kept in `inventory/host_vars` (no real win over the brew
  modules), or
- `mise.toml` becomes the source of truth for macOS/Linux host setup and
  Ansible only handles what mise cannot. That is a second configuration system
  next to Semaphore/Ansible, and a much bigger migration than swapping a package
  manager.

### 3.6 Privileges, paths and platform coverage

| Concern | Homebrew | mise |
|---|---|---|
| Install location | `/opt/homebrew`, owned by the admin user | `~/.local/bin/mise`; formulae still go to `/opt/homebrew` |
| Ownership | single owning account; sudo is discouraged and dangerous | runs as you; `sudo` only to create the prefix and for daemons/pkg casks |
| Root services | `sudo brew services` (with the documented sudo-trust caveat) | `[bootstrap.macos.launchd.daemons]`, root plist |
| Intel Mac | Tier 3, still works | **`brew` manager unavailable on Intel Macs**; `brew-cask` works |
| Linux arm64 | bottles for most formulae | bottles for most; builds from source otherwise |
| Current version | 7.0.17 (2026-11-27); 7.0.0 in Sept 2026 | calendar versions (`2026.11.x`), frequent; docs say version numbers say nothing about compatibility |

The hardcoded `/opt/homebrew` paths in 36 places and 11 plists keep working
either way, because mise's brew manager uses the same prefix. That is a point in
mise's favour: it does not invalidate the existing layout.

## 4. Summary

**mise pros, for this infra**

- Removes Linuxbrew from camina; `[tools]` covers `opencode`, `nono`,
  `pre-commit`, `exiftool`, `uv` with checksums and attestations where published.
- Replaces `nvm` with one mechanism and reads `.python-version`.
- Lockfile, `--locked`, `lock --check`, and a release-age delay: reproducible
  host and project toolchains, which Homebrew cannot express.
- No Ruby, no sudo for formulae, one binary, same config on macOS and Linux.
- Coexists with Homebrew in both directions, so a trial is reversible.
- Honest dry runs: `status --missing`, `plan --detailed-exitcode`.

**mise cons, for this infra**

- No `brew services`: `tailscaled` becomes a hand-written LaunchDaemon.
- No native Ansible module; 20 roles become shell tasks.
- Casks: strips quarantine, can drop TCC permissions, invisible to `brew`
  unless you hand ownership back, no declarative removal.
- Brew backend does not verify Homebrew's signed API metadata; it reimplements
  pouring, linking and post-install (a subset of the formula language, fine for
  these bottled formulae but not free).
- No version pins for formulae or casks; `brew pin` has no equivalent.
- Overlapping `[bootstrap]` invites a second source of truth beside Ansible.
- Per-user install; root services need a system-wide mise and bespoke plists.

**Homebrew pros, for this infra**

- Already wired into Ansible, the host_vars convention, the docs and the test
  setup.
- Services (including a root LaunchDaemon for tailscaled) with no bespoke plists.
- Casks with Gatekeeper quarantine, audit, and `state: absent`.
- Strongest metadata and bottle trust model of the two.
- `brew bundle`, dependency handling, `brew as-brew-user` for odd accounts.

**Homebrew cons, for this infra**

- No lockfile and no reproducibility for host tools; rolling upgrades.
- Ruby runtime; `brew update`/`upgrade` can pull in unrelated dependents.
- Linuxbrew on camina needs build tools and a writable `/home/linuxbrew`, for
  five tools that mise can install directly.
- Temporary passwordless `sudo` in `system-homebrew` just to create the prefix.

## 5. Recommendation

1. **Do not replace Homebrew wholesale.** The three losses (services, cask trust,
   Ansible modules) outweigh the gains, and mise still writes into
   `/opt/homebrew`.
2. **Adopt mise on camina first** as the low-risk test: install it, move
   `opencode`, `nono`, `pre-commit`, `exiftool` and `uv` to `[tools]` with a
   committed `mise.lock`, and remove Linuxbrew from that host. This is the
   clearest win and touches no macOS service or cask.
3. **Consider `[tools] node` in place of the `system-nvm` role** once camina is
   proven. It removes one version manager and one shell-hook convention.
4. **Keep macOS as-is for now.** If the goal is fewer package managers rather
   than fewer moving parts, note the trade: mise removes the `brew` CLI and Ruby
   but not the Homebrew prefix or its bottles, and it adds a daemon definition
   and a trust-model regression for casks.
5. **If a full migration is ever wanted**, the work is: a `mise.toml` per host
   (replacing `system_homebrew_formulae`), a LaunchDaemon for `tailscaled`,
   a replacement for the cask removal task, and a decision that `mise bootstrap`
   — not Ansible — owns host package state.

## 6. Things to confirm before deciding

- Does `mise bootstrap packages status` report the existing Homebrew-installed
  formulae correctly on malcolm (it reads the prefix, so it should)?
- Does `mise bootstrap packages apply --dry-run` handle the `tailscale` formula's
  bottle without post-install steps that mise skips with a warning?
- Does the laptop's cask set survive adoption (`adopt = true` where the app is
  identical), or is a `brew` cask upgrade after adoption lossy?
- Whether the team accepts a second lockfile per host (`mise.lock`) alongside
  `requirements.yaml` and the Python `uv.lock` files.

## 7. Prototype result (camina, 2026-11-29)

Built `roles/system-mise` and ran its steps against an isolated directory on
camina (mise 2026.11.14). Verified:

- `[tools]` parity with the Homebrew versions: `opencode 2.3.2`, `nono 0.82.0`,
  `pre-commit 4.7.0`, `gh 2.105.0`, plus `herdr 0.9.5` and `ripgrep 15.2.0`.
- `mise lock --global` is idempotent (same checksum on a second run) and records
  per-platform URLs, sha256 and, for `gh`, GitHub attestations.
- `mise install --locked` works from the lockfile, and `mise install
  --dry-run-code` returns 0 when installed and 1 when something is missing.
- Shims resolve from the service's real working directory (`~/Code`) with
  `env -i`, no shell activation, and with a read-only `MISE_STATE_DIR`.
- Checksum verification: the binary matches `SHASUMS256.txt`.

Things the prototype changed in the plan:

- mise release assets are named `mise-v<version>-<platform>`, and
  `SHASUMS256.txt` separates the hash from the name with **two** spaces.
- `exiftool`'s registry entry is `conda:` (a conda bootstrap for a Perl
  script), so exiftool stays a distribution package: `libimage-exiftool-perl`,
  which the awfulwoman.com hook already documents.
- `opencode`'s registry default is the npm backend; `aqua:anomalyco/opencode`
  gives the prebuilt binary.
- camina had two undeclared Homebrew tools: `herdr` (installed on request) and
  `ripgrep` (a dependency of the Homebrew `opencode` formula). Both are now
  declared.
- The nono profile grants `~/.local/bin` and `/home/linuxbrew`, but nothing from
  mise. The opencode wrapper execs the shims *inside* the sandbox, so camina
  needs `read` grants for `~/.config/mise` and `~/.local/share/mise`. A
  read-only state dir is enough.
- Linuxbrew's `python@3.15` is only there for the brew `pre-commit` formula. The
  system `python3` 3.12 has PyYAML and `venv`, so the repo's hooks and the
  pre-commit `.pyz` work without it.

Ansible itself could not run inside the sandbox (`/dev/shm` denied), so the role
is validated by `--syntax-check`, a Jinja render of the template, and a shell
mirror of its exact steps. The first real run is the `<host>: core (local)`
Semaphore template.

## 8. Sources

- mise: `docs/faq.md`, `docs/bootstrap.md`,
  `docs/bootstrap/packages/brew.md`, `docs/bootstrap/packages/brew-cask.md`,
  `docs/bootstrap/services.md`, `docs/bootstrap/launchd.md`,
  `docs/security.md`, `docs/dev-tools/mise-lock.md`,
  `docs/installing-mise.md` (all at `jdx/mise` `main`, `f5a35fad`);
  `crates/mise-system-packages/src/brew/api.rs`, `pour.rs`, `cask/mod.rs`.
- Homebrew: <https://docs.brew.sh/FAQ>,
  <https://docs.brew.sh/Installation>,
  <https://docs.brew.sh/Homebrew-on-Linux>,
  <https://docs.brew.sh/Homebrew-Security-and-Supply-Chain>,
  `docs/Manpage.md` (`services`, `pin`, `bundle` sections),
  release notes for `7.0.0`, latest release `7.0.17` (2026-11-27).
- Formula bottle coverage: `https://formulae.brew.sh/api/formula/<name>.json`.
- This repo: `roles/system-homebrew`, `roles/system-tailscale-macos`,
  `roles/system-nvm`, `inventory/host_vars/*/core.yaml`,
  `playbooks/groups/personal/macos.yaml`.
