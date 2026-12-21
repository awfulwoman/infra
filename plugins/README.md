# Ansible Plugins

Custom Ansible plugins for this infrastructure.

## Filter Plugins

Located in `filters/`, these provide custom Jinja2 filters for use in playbooks and templates.

### `zfs_datasets.py`

Filters for processing the declarative `zfs` dictionary structure defined in host variables.

| Filter | Description |
|--------|-------------|
| `zfs_all_datasets` | Returns a list of all dataset paths |
| `zfs_all_pools` | Returns a list of top-level pool names |
| `zfs_datasets_with_config` | Returns datasets with their properties |
| `zfs_critical_datasets` | Returns datasets with `policy: critical` |
| `zfs_backup_datasets` | Returns datasets with `policy: high` or `critical` |
| `zfs_datasets_with_policy` | Returns all datasets with their policy level (supports inheritance) |

**Example usage:**

```yaml
# Get all dataset paths
- debug:
    msg: "{{ zfs | zfs_all_datasets }}"

# Get datasets that need backing up
- debug:
    msg: "{{ zfs | zfs_backup_datasets }}"
```

## Lookup Plugins

Located in `lookup/`. They run on the controller.

### `onepassword_connect`

Reads one field of one 1Password item through Connect. This is how roles and inventory read a secret.

```yaml
github_stars_token: "{{ lookup('onepassword_connect', 'External - GitHub', 'stars token') }}"
```

- **Arguments:** the item title, then the field. The field matches a label first, then a field id (a Login or Server item's built-ins are `username` and `password`). The optional `vault='...'` names another vault; the default is the Infra vault.
- **Settings:** the variables `onepassword_connect_host`, `onepassword_connect_token` (the read token) and `onepassword_connect_vault_id`, set in `inventory/group_vars/infra/core.yaml`.
- **Failure:** a missing item, missing field, duplicate title or label, empty value, HTTP error or unreachable Connect raises an error that names the title and field and never the value. There is no `default=`: a secret that cannot be read must stop the run.
- **Cost:** each item is fetched once per run and cached.
- **Scope:** fields only. Multi-line values and documents are not supported.
- **Never print the result.** Put it in a task with `no_log: true`. See [`docs/1password-connect.md`](../docs/1password-connect.md).

`op_connect_client.py` is its HTTP client, shared with `scripts/onepassword.py`. GETs against Connect are retried twice with a short backoff when Connect never answers (a dropped request must not fail an unattended run); writes are never retried, as a POST that reached the server cannot be replayed. `op_audit.py` holds the checks that `playbooks/utility/audit-secrets.yaml` runs. It works on titles, tags and field labels only, never values. Tests are in `tests/test_op_connect_client.py` and `tests/test_op_audit.py`.

### `composition_dns_subdomains`

Scans `roles/composition-*/defaults/main.yaml` for each role's `composition_dns_subdomains` list and returns a dict of composition name to subdomains. `discover_composition_subdomains.py` holds the pure-Python scan, with tests in `tests/test_discover_composition_subdomains.py`.
