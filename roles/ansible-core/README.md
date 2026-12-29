# Ansible Core

This role installs Ansible and its dependencies on a host. It then makes sure that the directory structure for local playbook runs exists. It supports macOS, through Homebrew, and Ubuntu/Debian, through the official Ansible PPA.

## Platform Behavior

- **macOS:** Installs `ansible` and `ansible-lint` through Homebrew.
- **Ubuntu/Debian:** Adds the `ppa:ansible/ansible` repository. Then it installs `ansible` and `ansible-lint` through apt.

After installation, the role does two things, in this order:

1. It creates the directories referenced by `ansible_path`, `ansible_log_path`, `ansible_collections_path`, and the absolute entries of `ansible_roles_path`. This gives later Ansible runs a consistent working environment.
2. It copies this repo's `meta/requirements.yaml` from the controller to `ansible_path`. If `ansible_core_galaxy_install` is `true`, it then runs `ansible-galaxy install` for the roles and `ansible-galaxy collection install` for the collections. The default is `false`, which leaves the installed copies alone. The host needs no checkout of this repo.

Both commands are needed: `ansible-galaxy install` reads only the `roles:` key of a requirements file, so collections need their own command. Without it, `ansible_collections_path` stays empty of the collections that most playbooks use, and the controller only worked because Debian's `ansible` package ships its collections elsewhere. Anything that mounts `ansible_collections_path` on its own, such as playrunner, could not resolve them.

The collections command takes `--force`. Without it `ansible-galaxy` finds the collection in dist-packages, decides the requirement is met, and writes no copy into the target path, which leaves the problem in place. The cost is a fetch on every run. Collections are pinned in `meta/requirements.yaml`, because an unpinned one moves to the latest release each time.

The order matters. `ansible-galaxy` writes straight into the roles and collections paths, so on a fresh host it fails unless those directories already exist and the connecting user can write to them. The directories are created with `become`, because `ansible_path` is usually under `/opt`, and are then owned by `ansible_user`, which is the account that runs `ansible-galaxy`.

The role does not create the file named by `ansible_vault_password_file`. Placing it remains a manual, out-of-band step.

## Variables

These variables are expected in `host_vars` or `group_vars` as part of the Ansible automation setup for a host:

| Variable | Description |
|---|---|
| `ansible_path` | Base working directory for Ansible (e.g. `/opt/ansible`) |
| `ansible_log_path` | Path where Ansible logs are written |
| `ansible_collections_path` | Path for installed Galaxy collections |
| `ansible_roles_path` | Colon-separated path(s) for installed Galaxy roles |
| `ansible_core_galaxy_install` | Install roles and collections from Galaxy (default `false`: hosts keep the copies they have; a fresh host needs `true`) |
