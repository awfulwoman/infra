# Playrunner

[Playrunner](https://github.com/awfulwoman/playrunner) runs Ansible playbooks
from reviewed `main` through a REST API, **by path**: a caller names a playbook
under `playbooks/`, adds tags, allowlisted extra vars, a limit and check mode,
and gets back a run it can stream and cancel. Tags, variables and limits are
validated at submit; overlapping host sets are rejected with a 409 that names
the blocker; each run executes from a git worktree pinned to the SHA it was
accepted with. It replaced the deployer's ID-only catalog in the meta#41
cutover (the deployer role and its `deployments.yaml` catalog are gone).
Design: `meta/specs/playrunner/01-design.md`.

## Services

The Compose project `playrunner` has one controller and two runners. The
controller keeps the Compose service and container name `playrunner`.
Its component identity is `controller`. The runners use `runner-a` and
`runner-b` for both their service and component identities.

## Ports

None published. Traefik routes `playrunner.{{ domainname_infra }}` to the
container on the shared network, reachable from the tailnet and the LAN, never
the public internet. `/healthz` is unauthenticated; everything under `/api/v1`
and the MCP endpoint `/mcp` need a bearer token from the tokens file. Agents
that speak MCP connect to `playrunner.{{ domainname_infra }}/mcp` with the
same actor tokens instead of using the REST API with curl.

## Volumes

| Host path | Container path | Mode | Purpose |
|-----------|----------------|------|---------|
| `{{ composition_root }}/state` | `/var/lib/playrunner` | `rw` | Shared SQLite, run artifacts, worktrees, Git mirror, and HOME |
| `{{ composition_config }}/ssh/id_ed25519` | `/run/secrets/ssh/id_ed25519` | `ro` | Deploy key, runners only |
| `{{ composition_config }}/vaultpassword` | `{{ ansible_vault_password_file }}` | `ro` | The Ansible vault password |
| `{{ composition_config }}/tokens.yaml` | `/var/lib/playrunner/tokens.yaml` | `ro` | Actor tokens, controller only |
| `{{ composition_config }}/playrunner` | `/etc/playrunner` | `ro` | Schedules, controller only |
| `{{ ansible_path }}/galaxy` | `{{ ansible_path }}/galaxy` | `ro` | Roles and collections, at the path `ansible.cfg` names |
| — | `/tmp` | `tmpfs` | Ansible's local tmp and SSH control sockets |

Keep the state directory on local ZFS. SQLite WAL cannot use a network file
system. The controller and runners must share the same state directory.

Unlike the deployer, there is **no checkout mount**: the service owns its bare
`--mirror` of `awfulwoman/infra` on the state volume. The repo is public, so
the app clones and fetches it itself, with no credentials in the container;
each accepted run gets a `git worktree` at the SHA it was pinned with, and the
worktree is freed when the run ends.

## Secrets

One global item, `{{ composition_playrunner_secret_item }}`, in the 1Password
Infra vault. Group tag `global`, tag `ansible`, category `secure note`.

| Field | Type | Used by |
|-------|------|---------|
| `private key` | text | this role: the ed25519 private half, mounted at `/run/secrets/ssh/id_ed25519` |
| `public key` | string | `automation-key-updater`: installed on every host it manages |
| `vault password` | concealed | this role: a copy of the controller's file, compared before use |
| `token <actor>` | concealed | one per caller; see `composition_playrunner_actors` |

The item is made once, by hand, because it holds a key pair: `onepassword.py
apply` can generate passwords but not SSH keys. The item's key pair is the
deployer's old one, now the fleet's automation key; a fresh pair could be
generated instead:

```bash
# 1. The key pair. No passphrase: the container has no agent.
ssh-keygen -t ed25519 -N '' -C 'playrunner (fleet)' -f /tmp/playrunner-key

# 2. In 1Password, create a Secure Note "Global - Ansible" in the Infra
#    vault with the fields above. Paste /tmp/playrunner-key into `private key`
#    (a *Text* field: a *Password* field collapses it onto one line) and
#    /tmp/playrunner-key.pub into `public key`; copy the vault password from
#    the controller's {{ ansible_vault_password_file }} into `vault password`;
#    generate one token per actor (letters and digits, 32 characters) into
#    `token <actor>` fields.
```

Actors are declared per host (or in group vars) — every run records its actor:

```yaml
composition_playrunner_actors:
  - actor: opencode
    scopes: [read, run]
    token: "{{ lookup('onepassword_connect', 'Global - Ansible', 'token opencode') }}"
```

Changes to actor tokens or schedules replace only the controller. An image or
shared Compose configuration change can also replace the runners.

## Deploy and recover

For the first split deployment, wait until Playrunner has no queued or active runs.
Use a shell. Target Playrunner explicitly:

```bash
ansible-playbook playbooks/hosts/minipc-8gb-camina/core.yaml \
  --tags composition -e target_composition=playrunner
```

The role changes one service at a time and waits for its health check. When a
runner deploys Playrunner, it updates its siblings first, then the controller.
If the executing runner also needs replacement, it writes a handoff for a
sibling. The handoff and its retry target that service in the installed Compose
file. A Compose plugin update can change every service hash and cause a rollout.

If a handoff fails, submit the targeted deployment again. If no runner can
claim it, run `playbooks/utility/playrunner-repair.yaml` from a shell with
`-e playrunner_service=<service>`. Run it once per service that needs recovery.
The playbook uses the installed image and removes stranded `Created` containers
only for that project and service. It waits for the service to become healthy.

The role validates schedules in the Playrunner image before it installs them.
Schedule times use `Europe/Berlin`. The clock check is separate from the per-schedule checks. Set
`healthcheck: true` on an enabled schedule to provision its check. The
application error check accepts explicit failure pings and has a one-year
period. The clock check monitors availability. To use an existing check for it,
set `composition_playrunner_clock_check_key` to that check's unique key; the role
then names it `composition_playrunner_clock_check_name`. The role can use an existing
application error check through `composition_playrunner_alert_ping_url`.

## The smoke playbook

`playbooks/utility/playrunner-smoke.yaml` (this repo) proves the path end to
end without changing anything. It is `hosts: all`, so it needs a limit:

```bash
curl -fsS -X POST -H "Authorization: Bearer $PLAYRUNNER_TOKEN" \
  -d '{"playbook":{"limit":["minipc-8gb-camina"]}}' \
  "https://playrunner.{{ domainname_infra }}/api/v1/playbooks/utility/playrunner-smoke/run"
```

For a recovery test, submit a non-check smoke run with the tag
`playrunner-smoke-hold`. The run waits for two minutes on its target host.

The deployer
is retired: the meta#41 cutover removed the role and its catalog, and its old
key pair lives on as the fleet's automation key in `Global - Ansible`
(`automation-key-updater` installs it on every host it manages).
