# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository Overview

This is a personal home infrastructure management repository using Infrastructure-as-Code. Everything here controls actual home infrastructure - servers, networking, IoT devices, and containerized applications.

**Key technologies**: Ansible (primary), Terraform (Run from within Ansible), ESPHome (embedded devices), Docker Compose (web-based applications and services)

## Common Commands

```bash
# Install Ansible Galaxy dependencies
ansible-galaxy install -r meta/requirements.yaml
```

Playbooks are organised into two directories:

```bash
# Run a group playbook (e.g. bootstrap all Ubuntu servers)
ansible-playbook playbooks/groups/ubuntu/bootstrap.yaml

# Run a host-specific playbook
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml
```

Filter and lookup plugins (`plugins/filters/`, `plugins/lookup/`) with pure-Python logic are unit tested with pytest (install via `brew install pytest`, matching the Ansible/pre-commit Homebrew convention — no venv). Some tests need PyYAML, which isn't bundled with the pytest formula — install it into pytest's own venv, since it's isolated from the system/Ansible Python:

```bash
$(dirname "$(readlink -f "$(which pytest)")")/python -m pip install pyyaml
pytest
```

## Github

- Your primary method of interacting with GitHub should be the GitHub CLI tool, `gh`.
- If the GitHub CLI tool is not installed, alert the user.

## Architecture

### Ansible

The primary configuration management tool. Structure:

- **`inventory/`**: Host definitions (`hosts.yaml`), `host_vars/`, `group_vars/`
- **`roles/`**: ~93 roles following naming conventions:
  - `bootstrap-*`: Essential configurations for a host type (personal machines, Ubuntu servers)
  - `composition-*`: Docker Compose applications (~39 roles - homeassistant, gitea, jellyfin, etc.)
  - `backups-zfs-*`: ZFS backup infrastructure (client, server, offsite)
  - `backups-restic-offsite`: The Offsite copy, sent by the backup server with restic (ADR-0002)
  - `system-*`: System configurations (docker, zfs, zfs-policy, security)
  - `server-*`: Server half of client-server pairs (nfs, nut)
  - `client-*`: Client half of client-server pairs (nfs, nut)
  - `virtual-*`: Virtualisation roles (qemu-host, qemu-guest, hetzner)
  - `hardware-*`: Hardware-specific configs (raspberry-pi, zigbee-conbee, rtl-sdr)
  - `automation-*`: Scheduled automation on a host (e.g., `automation-key-updater` refreshes authorized SSH keys from GitHub). Scheduled playbook runs live in Semaphore on camina (`composition-semaphore`)
  - `monitoring-*`: Monitoring integrations (healthchecksio, linux2mqtt)
  - `network-*`: Network configuration
    - `network-netplan`: Netplan-based network configuration for primary interface (supports static IP and DHCP)
    - `network-register-subdomain`: DNS subdomain registration
    - `network-ip-address-forwarding`: IPv4 forwarding via sysctl
    - `network-tailscale-token`: Exchanges Tailscale OAuth credentials for an API bearer token
    - `network-tailscale-authkey`: Mints a one-time Tailscale enrolment key
    - `network-tailscale-address`: Pins a host's Tailscale IPv4 to the inventory's `host_tailscale_ipv4`
    - `network-tailscale-dns`: Sets the tailnet's global nameservers (run from bertha)
  - `infra-*`: Infrastructure resources provisioned via Terraform
- **`playbooks/`**: Split into `hosts/` (per-host) and `groups/` (per-group), plus `utility/`
  - Each host directory has several playbook files:
    - `core.yaml`: This configures the entire host, including Docker Compose
    - `compositions.yaml`: This configures just Docker Compose applications
    - `dev.yaml`: For adhoc and experimental tasks
- **`plugins/filters/`**: Custom Ansible filter plugins (e.g., `zfs_datasets.py` for processing declarative `zfs:` structures)

**Ansible configuration** (`ansible.cfg`):

- Inventory: `./inventory/hosts.yaml`
- Galaxy roles: `/opt/ansible/galaxy/roles` (Linux); macOS uses `{{ ansible_path }}/galaxy/roles`
- Galaxy collections: `/opt/ansible/galaxy/collections` (Linux); macOS uses `{{ ansible_path }}/galaxy/collections`
- Vault identity: `beanpod`
- `vault_password_file` is hardcoded to `/opt/ansible/.vaultpassword` — only correct on Linux; macOS hosts override via `ansible_vault_password_file` in host_vars

### Flux/Kubernetes (`flux/`)

GitOps-based cluster management for the "workloads" cluster:

- **`clusters/`**: Cluster configurations
- **`infrastructure/`**: Core K8s infrastructure (storage, DNS, sealed-secrets, longhorn, cert-manager)
- **`apps/`**: Application deployments

The Flux/Kubernetes cluster (`flux/`) is experimental, and should be ignored for now.

### ESPHome (`roles/composition-esphome/`)

Configuration for embedded devices, deployed by the `composition-esphome` role. Device configs (`templates/esphome/`) import shared boilerplate as local packages (`templates/esphome/packages/`: `esphome.yaml`, `wifi.yaml`, `logger.yaml`, `ota.yaml`, `api.yaml`, `time.yaml`).

Devices must define substitutions for secrets since secrets can't be used inside imported code.

### Terraform

Located in `roles/infra-*/templates/` for provisioning infrastructure:

- **Local**: QEMU/libvirt virtual machines
- **Public**: Hetzner Cloud (servers, floating IPs, DNS, firewalls)

Templates are rendered by Ansible during playbook runs.

### Nightly Playrunner runs

Playrunner on camina runs the nightly schedules from 01:30 to 04:20 Europe/Berlin. The list is `composition_playrunner_schedules` in `inventory/host_vars/minipc-8gb-camina/core.yaml`. Semaphore's schedules are kept inactive during the fallback period. See [the cutover and rollback runbook](docs/playrunner-cutover.md).

- **Runs deploy GitHub `main`, not the local checkout.** A change applied by hand and left unpushed can be reverted by that night's run. Push it, or pause the host's schedule with `enabled: false` and deploy the Playrunner composition.
- **Anything in a host's `core.yaml` happens unattended.** That includes Terraform on deedee (`infra-public-resources` applies whenever the plan differs) and certificate issuing on bertha (`infra-certbot`).
- **Certificates renew this way.** bertha issues them; each host's `client-cert-distribution` collects them on its own run. bertha runs after most hosts, so a renewed certificate reaches them the following night.
- **Runs take host locks.** Scheduled runs wait for overlapping Playrunner jobs; separate hosts can run in parallel. Semaphore and shell runs do not take these locks.
- **The clock pings Healthchecks.io.** It monitors the scheduler, while `/api/v1/schedules` reports each job's outcome.

### Scripts (`scripts/`)

Utility shell scripts for common operations (e.g., `flush-dns.sh`).

### Documentation (`docs/`)

Project documentation including architecture guides, runbooks, and reference material.

## Key Patterns

- **Credentials**: New secrets live in 1Password (Infra vault), created with `playbooks/utility/provision-secrets.yaml` and read with the `onepassword_connect` lookup. Existing secrets are still encrypted in the repo with Ansible Vault until they migrate (infra#285)
- **Networking**: Everything accessed via Tailscale
- **Docker Compose apps**: Templated with Jinja2 (`.yaml.j2` files), deployed via `composition-*` roles

## Repo conventions

### Ansible facts

Top-level `ansible_*` fact variables (e.g. `ansible_machine`, `ansible_os_family`) are deprecated and will be removed in ansible-core 2.24. Always access facts via the `ansible_facts` dict; the `ansible_` prefix is dropped inside it:

```yaml
# Bad
ansible_machine == 'arm64'

# Good
ansible_facts['machine'] == 'arm64'
```

### Python

`ansible` and `pre-commit` are installed via Homebrew. No venv is needed for this project. Python scripts defined within Ansible roles are an exception — they will have their own virtual environments defined in the Ansible tasks.

### Pre-commit

Expect the pre-commit hooks (configuration in `.pre-commit-config.yaml`) to run on every commit; they fix or fail the commit. If any errors are shown, fix them before attempting to commit again, and tell the user.

### Docker healthchecks

Do not use `wget` or `curl` in Docker Compose healthchecks unless the image is confirmed to include them (linuxserver.io images do; bare app images like `louislam/uptime-kuma` often do not).

Default to a shell TCP probe. Note: `/dev/tcp` is a bash feature — neither Alpine/BusyBox `sh` nor Debian `dash` (the default `/bin/sh` on Debian/slim images like `python:3.13-slim`) support it. Always use `bash -c`:

```yaml
healthcheck:
  test: ["CMD-SHELL", "bash -c 'echo > /dev/tcp/localhost/PORT'"]
  interval: 30s
  timeout: 10s
  retries: 3
  start_period: 30s
```

**Exception — Alpine images:** Alpine doesn't have `bash`, so `/dev/tcp` won't work. Alpine images always include `busybox wget` — use that instead:

```yaml
healthcheck:
  test: ["CMD-SHELL", "wget -q --spider http://localhost:PORT/ || exit 1"]
  interval: 30s
  timeout: 10s
  retries: 3
  start_period: 30s
```

To detect Alpine: `docker exec <container> cat /etc/os-release | grep Alpine`. Confirmed Alpine images in this repo: `ghcr.io/kiwix/kiwix-serve`.

Using `wget`/`curl` in an image that lacks them causes the container to be permanently unhealthy from first deploy. When combined with Traefik's Let's Encrypt DNS challenge, this leaves stale `_acme-challenge` TXT records in Hetzner DNS, causing duplicate-value ACME errors on the next cert attempt.

**Recovery: stale `_acme-challenge` record.** If Traefik logs show `hetzner: add RRSet records: invalid_input: duplicate value`, a stale challenge record is blocking cert issuance. **Restart Traefik** — it cleans up stale records and immediately retries:

```bash
ssh <host> 'docker restart traefik'
```

Do not attempt to delete the record manually via the Hetzner DNS API (`dns.hetzner.com/api/v1/`). Direct curl calls to that endpoint always redirect to the Hetzner console regardless of token — Traefik/LEGO handles the API differently and a restart is the reliable fix.

### Ansible Vault

#### Never print a secret

A deploy runs with the vault unlocked, so any task that renders a vaulted value into its result writes it, in plaintext, into the run log. Nightly runs are readable over the API, so treat a printed secret as published.

Add `no_log: true` to a task when a secret reaches its result:

- `debug: var:` / `msg:` naming a secret
- `assert: fail_msg:` or `fail: msg:` interpolating one
- `command` / `shell` with a secret in the command line — Ansible prints the whole `cmd` when the task fails
- any module whose arguments hold a secret, when you need it on failure

`no_log` hides the whole task result, so keep it off where the output is the point and print something derived instead. It does not affect `register`: the variable is still populated and usable in `when` / `failed_when`.

`scripts/validate-secret-logging.py` enforces this in pre-commit over `roles/` and `playbooks/`. It matches variable *names* (`vault_*`, and names ending `_password`, `_token`, `_secret`, `_key`), so a badly named variable hides a leak — name secrets accordingly.

### New secrets go to 1Password

Do not add new `vault_*` variables. Create the secret in 1Password and read it with the `onepassword_connect` lookup (see `docs/1password-connect.md`):

1. Declare the item in `playbooks/utility/provision-secrets/<subject>.yaml`. A generated field (`generate: on_create`) is made inside 1Password, so no one sees the value. To copy an existing vault secret instead, give the field `value: "{{ vault_x }}"`.
2. Run `ansible-playbook playbooks/utility/provision-secrets.yaml -e subject=<subject>` (`--check` first), or through Playrunner: `utility/provision-secrets` with `target_composition=<subject>` (`check` first). The playbook uses the write token in Ansible Vault (`vault_onepassword_connect_infra_token_write`, Infra vault only); `OP_CONNECT_TOKEN_WRITE` in the shell overrides it. Never print the token or put it in a file.

   AI agents that can merge to `main` follow these limits, because a merged playbook runs with that token:
   - Do not merge a PR that touches `playbooks/utility/provision-secrets*`, `scripts/onepassword.py`, `roles/preflight-onepassword`, or anything that references the write token. The owner reviews and merges it.
   - Only add new items and `generate: on_create` fields. Do not use `generate: always`, `state: absent` on a field, or overwrite an existing value, without the owner's approval.
   - Do not use the write token for anything except the provisioning playbook.
3. Read it in the role: `lookup('onepassword_connect', 'App - <App>', '<field>')`, inside a task with `no_log: true`.

Existing `vault_*` secrets stay in Ansible Vault until their migration (infra#285); the rule above about never printing them still applies.

## Agent skills

### Project skills

Project-scoped skills live in `.agents/skills/` — the cross-client convention: `ansible-deploy` (Semaphore deploys) and `infra-health` (host reachability, composition health, orphaned cnames). OpenCode reads them natively; Hermes loads them after `hermes skills trust`.

### Issue tracker

Issues and PRDs live as GitHub issues, managed with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: one `CONTEXT.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.
