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

## Ports

None published. Traefik routes `playrunner.{{ domainname_infra }}` to the
container on the shared network, reachable from the tailnet and the LAN, never
the public internet. `/healthz` is unauthenticated; everything under
`/api/v1` needs a bearer token from the tokens file.

## Volumes

| Host path | Container path | Mode | Purpose |
|-----------|----------------|------|---------|
| `{{ composition_root }}/state` | `/var/lib/playrunner` | `rw` | SQLite, run artifacts, per-run worktrees, the bare mirror, HOME — the only writable mount |
| `{{ composition_config }}/ssh/id_ed25519` | `/run/secrets/ssh/id_ed25519` | `ro` | The deploy key |
| `{{ composition_config }}/vaultpassword` | `{{ ansible_vault_password_file }}` | `ro` | The Ansible vault password |
| `{{ composition_config }}/tokens.yaml` | `/var/lib/playrunner/tokens.yaml` | `ro` | Per-agent tokens → named actors |
| `{{ ansible_path }}/galaxy` | `{{ ansible_path }}/galaxy` | `ro` | Roles and collections, at the path `ansible.cfg` names |
| — | `/tmp` | `tmpfs` | Ansible's local tmp and SSH control sockets |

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

A token change restarts the service, so token churn is auditable rather than
silent (§6.3).

## The smoke playbook

`playbooks/utility/playrunner-smoke.yaml` (this repo) proves the path end to
end without changing anything. It is `hosts: all`, so it needs a limit:

```bash
curl -fsS -X POST -H "Authorization: Bearer $PLAYRUNNER_TOKEN" \
  -d '{"playbook":{"limit":["minipc-8gb-camina"]}}' \
  "https://playrunner.{{ domainname_infra }}/api/v1/playbooks/utility/playrunner-smoke/run"
```

Semaphore keeps the nightly runs until its own replacement phase. The deployer
is retired: the meta#41 cutover removed the role and its catalog, and its old
key pair lives on as the fleet's automation key in `Global - Ansible`
(`automation-key-updater` installs it on every host it manages).
