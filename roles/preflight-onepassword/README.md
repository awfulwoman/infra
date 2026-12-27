# preflight-onepassword

Stops a run early, with a clear message, when 1Password Connect cannot serve
secrets. Without it the same fault shows up halfway through a deploy as an
unrelated lookup error.

It checks, once per play and from the controller:

1. `onepassword_connect_token` is set and not empty.
2. `{{ onepassword_connect_host }}/health` answers within
   `preflight_onepassword_timeout` seconds (default 5).

Neither check reads a secret. Add it as the first role of a host's `core.yaml`,
for hosts in the `infra` group (the ones that get the Connect variables).

## Write token

Reading needs only the read token in Ansible Vault. Creating or changing
items (`playbooks/utility/provision-secrets.yaml`, `scripts/onepassword.py`)
needs a write token. It is `vault_onepassword_connect_infra_token_write` in
Ansible Vault; the provisioning playbook uses it unless `OP_CONNECT_TOKEN_WRITE`
is set in the shell. See `docs/1password-connect.md`.

1. In 1Password, open the Connect server and add a token scoped to the Infra
   vault only, with read and write access.
2. Encrypt it with the `beanpod` vault identity, reading from stdin so that it
   stays out of your shell history:

   ```bash
   ansible-vault encrypt_string --encrypt-vault-id beanpod \
     --stdin-name vault_onepassword_connect_infra_token_write
   ```

3. Put the result in `inventory/group_vars/infra/vault_composition_onepassword_connect.yaml`.
