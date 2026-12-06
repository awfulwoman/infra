# Deployer

The [deployer](https://github.com/awfulwoman/deployer) runs pre-declared
Ansible deployments **by ID**: a caller names an ID and nothing else — no
playbook, inventory, tags, extra vars or command line. The catalog in
`deployments.yaml` is the allowlist and is loaded once at start-up, so a
deployment definition and the playbook it runs are reviewed together.

It sits beside Semaphore, not in place of it. Semaphore keeps the nightly runs
and the UI; the deployer is the reviewed, ID-only path for people and agents.
Design: `meta/specs/ansible-deploy-api/01-design.md`.

## Ports

None published publicly and no Traefik route. Bound to loopback and the
host's tailnet address, port `{{ composition_deployer_port }}`. `/healthz` is
unauthenticated; everything under `/v1` needs a bearer token.

## Volumes

| Host path | Container path | Mode | Purpose |
|-----------|----------------|------|---------|
| `{{ composition_root }}/state` | `/var/lib/deployer` | `rw` | SQLite, run artifacts, the service's HOME — the only writable mount |
| `{{ composition_deployer_checkout_path }}` | `/srv/infra` | `ro` | A clone of reviewed `main`: the catalog and the playbooks |
| `{{ composition_config }}/ssh/id_ed25519` | `/run/secrets/ssh/id_ed25519` | `ro` | The deploy key |
| `{{ composition_config }}/vaultpassword` | `{{ ansible_vault_password_file }}` | `ro` | The Ansible vault password |
| `{{ ansible_path }}/galaxy` | `{{ ansible_path }}/galaxy` | `ro` | Roles and collections, at the path `ansible.cfg` names |
| — | `/tmp` | `tmpfs` | Ansible's local tmp and SSH control sockets |

The checkout is a **deploy-only clone**, never the working copy on the
control node: a run executes the playbook content that was pushed, and the run
row records its git SHA. The role refuses to update the clone while a run is
active, because changing the files under a running playbook is exactly what the
SHA is there to prevent.

## Secrets

One global item, `{{ composition_deployer_secret_item }}`, in the 1Password
Infra vault. Group tag `global`, tag `ansible`, category `secure note`.

| Field | Type | Used by |
|-------|------|---------|
| `private key` | concealed | this role: the ed25519 private half, mounted at `/run/secrets/ssh/id_ed25519` |
| `public key` | string | `automation-key-updater`: installed on every host it manages |
| `vault password` | concealed | this role: a copy of the controller's file, compared before use |
| `read token` | concealed | `DEPLOYER_TOKEN_READ` |
| `deploy token` | concealed | `DEPLOYER_TOKEN_DEPLOY` |

The item is made once, by hand, because it holds a key pair: `onepassword.py
apply` can generate passwords but not SSH keys.

```bash
# 1. The key pair. No passphrase: the container has no agent.
ssh-keygen -t ed25519 -N '' -C 'deployer (fleet)' -f /tmp/deployer-key

# 2. In 1Password, create a Secure Note "Global - Deployer" in the Infra vault
#    with the fields above. Paste /tmp/deployer-key into `private key` and
#    /tmp/deployer-key.pub into `public key`; copy the vault password from the
#    controller's {{ ansible_vault_password_file }} into `vault password`;
#    generate the two tokens (letters and digits, 32 characters). Tag it
#    `global` and `ansible`.

# 3. Destroy the copies on disk.
shred -u /tmp/deployer-key /tmp/deployer-key.pub
```

The public half reaches hosts through `automation-key-updater`, which reads it
on the controller and writes it to `/etc/automation-keys/deployer.pub`; its
cron script installs it under its own markers. The key is **not** added to the
GitHub account — unlike a key there it cannot authenticate to GitHub at all.

The private half is checked against the public field on every role run, and the
vault password copy is compared with the controller's file. Either mismatch
fails the role with a message naming both places, because which copy is right
is a decision for a human.

## Rotation

- **Tokens.** New value in 1Password, then redeploy this role (Semaphore:
  `minipc-8gb-camina: core` with
  `["--tags", "composition", "-e", "target_composition=deployer"]`). No restart
  of anything else is needed; the env file is rewritten and the container
  recreated.
- **Deploy key.** Replace both halves together. Then run the Ubuntu bootstrap
  (or `automation-key-updater` on malcolm) so hosts install the new public
  half, and redeploy this role. Removing a host's access is `chmod`-free: cut
  the key out of 1Password and let the updater rewrite `authorized_keys`.
- **Vault password.** Two places, always: the controller's
  `{{ ansible_vault_password_file }}` and the 1Password field. Rotate the file
  first, then 1Password, then redeploy — the role refuses while they differ.

## ZFS

`fastpool/compositions/deployer` is declared `policy: high` on camina: the run
history and its artifacts are the audit trail of what was deployed when, and
the checkout beside them is recreatable but small.

## Runbook

Adding a deployment, watching a run, retention and recovering a wedged run are
in the service's own
[runbook](https://github.com/awfulwoman/deployer/blob/main/docs/runbook.md).
