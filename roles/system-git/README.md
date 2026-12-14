# System Git

Configures global git settings for the Ansible user. Sets identity, pull behaviour, and default branch name via the `community.general.git_config` module.

## Key Variables

| Variable | Default | Description |
|---|---|---|
| `system_git_user_name` | `{{ global_git_user_name }}` | Git `user.name` — 1Password `Global - Git` › `user name` |
| `system_git_user_email` | `{{ global_git_user_email }}` | Git `user.email` — 1Password `Global - Git` › `user email` |
| `system_git_pull_rebase` | `true` | Sets `pull.rebase` — avoids merge commits on pull |
| `system_git_init_defaultbranch` | `main` | Sets `init.defaultBranch` |

## Design Notes

The role applies all settings at global scope (`~/.gitconfig` for the Ansible user).

The identity comes from the `Global - Git` item, via `global_git_user_name` /
`global_git_user_email` in `inventory/group_vars/all.yaml`. It is the same item
the agent container reads, so a person commits as themselves whether git runs on
a host or inside the container, and the repository carries no personal identity.
`pull.rebase` and `init.defaultBranch` stay role defaults: they are behaviour,
not identity, and do not need a trip to 1Password to change.
