# User Site Deployment

Creates a dedicated system user to deploy static website content to the host over SSH.

The role creates the user with a fixed UID (1100) and no home directory. It authorizes the user with a specific public key from 1Password. This lets a CI/CD pipeline or local build tool send files to the server with `rsync` or `scp`. It does not need a full privileged account to do this.

## Variables

Both come from the 1Password item `External - Site Deployer`.

| Variable | 1Password field | Description |
|---|---|---|
| `user_site_deployment_user` | `user` | Username for the deployment account |
| `user_site_deployment_public_key` | `public key` | SSH public key authorised for this user |

The field `private key` on the same item holds the matching private key. Only the deploying pipeline needs it; no role reads it.

## Design Notes

- Include the role only on hosts that need a deployment user. The 1Password lookup stops the run if the item or a field is missing.
- The user gets bash as its shell to support `rsync`-over-SSH workflows.
- A commented-out `key_options` line in the tasks hints at a future improvement. It can restrict the key to allow only `rsync` commands, with `restrict,command="rsync"`.
- UID 1100 is hardcoded to keep the account's identity stable across rebuilds.
