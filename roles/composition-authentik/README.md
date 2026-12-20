# composition-authentik

[authentik](https://github.com/goauthentik/authentik): self-hosted identity provider (OIDC, SAML, LDAP, forward-auth proxy).

Endpoint: `https://authentik.{{ domainname_infra }}/`

## Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `composition_authentik_secret_key` | 1Password `App - Authentik` › `secret key` | `AUTHENTIK_SECRET_KEY`. Do not rotate: it breaks stored data |
| `composition_authentik_db_password` | 1Password `App - Authentik` › `db password` | Postgres password |

Image tags are pinned in `templates/docker-compose.yaml.j2` (not in variables) so Renovate can update them. Server and worker share a tag: bump both together. Postgres stays on 16 until a planned major upgrade.

## Data

All under `{{ composition_config }}`: `postgres/`, `data/`, `certs/`, `blueprints/`, `custom-templates/`. ZFS policy: `critical` (every login and app link depends on it).

## OIDC apps

Apps are declared once in `inventory/group_vars/infra/authentik.yaml` (`authentik_oidc_apps`, keyed by slug). `templates/blueprint-oidc-apps.yaml.j2` turns each entry into an OAuth2 provider and application. The app's own role reads the same entry for its client id (the slug), secret and issuer (`{{ authentik_url }}/application/o/<slug>/`). Do not edit these objects in the UI; the next blueprint apply overwrites them.

To add an app: add an entry to `authentik_oidc_apps` (client secret as a `onepassword_connect` lookup on `App - Authentik`), deploy authentik, then template the app's own config. The blueprint reads each secret from `AUTHENTIK_OIDC_<SLUG>_SECRET` in `.environment_vars` (`!Env`), never from the blueprint file itself.

### Restricting who can use an app

Entries may name `allowed_group`: the blueprint binds that Authentik group, as a group-membership policy binding with `order: 0`, to the application — only members of the group may use the app. Apps without the key behave exactly as today (binding-free, open to every authenticated account). Group bindings are found again on the next apply by `target` + `order`; change `allowed_group` in the entry and the binding updates. Deleting the key from the entry leaves the binding behind — remove it in the UI or with one apply that also drops the binding.

## Notes

- Redis is gone upstream (2026.x), so there is no Redis sidecar.
- The worker mounts the Docker socket and runs as root, per upstream, for outpost auto-deploy.
- First run: open `/if/flow/initial-setup/` to set the `akadmin` password.
- Postgres dir is owned by uid 70 (postgres:alpine).
- Watchtower skips this stack: every image is pinned and updated by Renovate, and watchtower updating a `depends_on` target stops the containers that wait for it.

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=authentik
```

## DNS

Registers subdomain: `authentik`
