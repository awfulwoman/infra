---
name: ansible-deploy
description: Use when deploying Ansible playbooks to hosts or groups, selecting
  the right playbook file, targeting specific roles or role types with tags,
  running a deploy through Playrunner on camina, or reading the result of one.
---

Deploys run on **camina**, through Playrunner (`composition-playrunner`).

- `core.yaml` (if present) is the default playbook for a host or group
- Read the `name` key of a playbook to determine relevancy to the task at hand
- Each host or group can have multiple task-specific playbooks
- Deploy all roles of a certain type using a tag based on the relevant prefix (e.g. `composition` for composition-* roles)
- Roles listed statically in a playbook carry their own name as a tag, allowing fine-grained deployment
- **Exception: most composition-* roles have no tag of their own** — see "Deploying a single composition" below

## What a run deploys

- **Every run is GitHub `main`.** Uncommitted work and branches cannot be
  deployed through Playrunner: merge first. Anything applied by hand and left
  unpushed is reverted that night. Push it, or pause that host's schedule with
  `enabled: false` in `composition_playrunner_schedules` and deploy the
  playrunner composition.
- **Playbooks are named by path** under `playbooks/`, without the extension:
  `hosts/<host>/core`, `groups/ubuntu/bootstrap`, `utility/<name>`.
- **Runs take host locks.** Runs that touch different hosts can go in parallel.

## Running a deploy

From an agent session, use the Playrunner MCP tools, or its REST API with your
actor token (`roles/composition-playrunner/README.md`):

1. `service_info` — `git_sha` is the commit a run would deploy. Check that it
   includes your merge.
2. `run_playbook(path="hosts/<host>/core", tags=["composition"], extra_vars={"target_composition": "<name>"})`
   — `tags` must exist in the playbook, and only allowlisted extra vars are
   accepted. It returns a run id, not the outcome.
3. `run_details(run_id)` for state and recap, `run_log(run_id)` for output.
   `list_locks` shows what a waiting run is waiting for.

Do not poll on a fixed short sleep for a composition deploy: Docker Compose
builds and health checks take 3–5 minutes, sometimes much longer on a first
build.

`cancel_run` stops a run. The most common cause of a run that never ends is a
container whose healthcheck never passes while a dependent service waits on it:
fix the healthcheck, then redeploy.

## Running a playbook from a shell

To try uncommitted work, use a **shell on camina** as the `awful` user, not an
agent sandbox, which cannot read the vault password:

```bash
cd ~/Code/awfulwoman/infra
ansible-playbook playbooks/utility/<name>.yaml [--tags <tags>] [--limit <host>] [-e KEY=VALUE]
```

`ansible.cfg` supplies the inventory, `roles_path`
(`/opt/ansible/galaxy/roles`) and `vault_password_file`
(`/opt/ansible/.vaultpassword`), so no flags are needed for those. `-e` short
form works here, unlike the old `aw-deploy run`.

## Deploying a single composition

Most hosts deploy compositions data-driven: `system-compositions` loops over the host's
`compositions:` list and `include_role`s each `composition-*` in turn. Those included roles
inherit only the `composition` tag from the playbook entry — **there is no `composition-<name>`
tag**. Target one composition with `target_composition` instead:

```
tags: ["composition"], extra_vars: {"target_composition": "<name>"}
```

`target_composition` also accepts a comma-separated list. It reads `compositions:` directly,
so nothing has to be kept in sync by hand.

A few composition roles *are* listed statically in a playbook (e.g. `composition-reverseproxy`
and `composition-zfs-api` on albion and the zfs_backup groups) and do carry their own tag.
Check the playbook before assuming which form applies.

**`--tags composition-<name>` is not an error — it silently matches nothing.** The run
exits 0 with a recap of `ok=1 changed=0` and `Gathering Facts` as the only task. Always read
the recap task count, not just the exit code.

`--check` is unreliable in this repo: many read-only `command` tasks are skipped in check
mode, and the facts parsed from them are then missing.

## DNS registration for new compositions

Public DNS (`*.<domain>` CNAMEs) is managed by the `infra-named` role on `router-4gb-bertha`, which writes records to Hetzner DNS. CNAMEs are derived automatically from the `compositions:` list in each host's `host_vars`. After adding a new composition to that list, register its subdomain by running `hosts/router-4gb-bertha/core` restricted to that tag — `infra-named` is a statically listed role, so it carries its own tag:

```
tags: ["infra-named"]
```

This is needed whenever a composition is first added — deploying the composition itself does not register DNS.

## Common failure patterns in this repo

**`ansible.builtin.copy` leaves stale files on the remote** — the `copy` module only adds/updates, never deletes. If a large directory (e.g. `.venv`) gets copied once, it persists and causes future deploys to hang while Ansible checksums thousands of files. Use `ansible.posix.synchronize` with `delete: true` and `rsync_opts` excludes for directory syncs.

**`ansible.builtin.uri` runs on the control node** — to call `localhost:PORT` on the target host (e.g. a sidecar API), add `delegate_to: "{{ inventory_hostname }}"`. Without it, Ansible calls the external URL from camina, which may fail due to a TLS cert race after DNS registration.

**`ansible.posix.synchronize` without `delegate_to`** — correctly pushes from the control node to the target via SSH. Adding `delegate_to: inventory_hostname` makes rsync run on the target using control-node paths, which fails immediately.

**New subdomain + HTTPS immediately** — after `network-register-subdomain`, Traefik needs 30–120s to complete the ACME challenge. Don't call the HTTPS URL in the same play; use `delegate_to` + `http://localhost:PORT` instead.

**A pinned upstream version can vanish** — a PyPI release can be yanked, and a Docker tag can be rebuilt against a newer base. A nightly run then fails on a `docker compose build` that worked last week. The build log names the failing `RUN` line; check the release still exists and that the base image is the one the role comments say it is deliberately pinned to.

**Alpine images and `/dev/tcp`** — Alpine's busybox `sh` does not support `/dev/tcp`. Any role that runs on `louislam/uptime-kuma` or other Alpine-based images must use `bash -c 'echo > /dev/tcp/...'` in healthchecks (bash is present). See the "Docker healthchecks" section of `AGENTS.md`.

**Socket.io / slow-connecting APIs** — lazy-connecting sidecar services (e.g. uptime-kuma-api) may take 60s+ to authenticate on first request. Set `timeout: 120` on any `uri` task that triggers the first connection.
