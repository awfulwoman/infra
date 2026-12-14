# Wiki.js

[Wiki.js](https://github.com/Requarks/wiki) 2.x wiki with a PostgreSQL sidecar.

- Endpoint: `https://wikijs.{{ domainname_infra }}` (Traefik, port 3000)
- Has its own auth; the first visit runs the setup wizard (admin account).
- The image is the floating `2` major tag and deploys pull `always`, so the nightly run picks up new 2.x releases; 3.x (beta upstream) is never pulled.

## Variables

| Variable | Purpose |
|---|---|
| 1Password `App - Wiki.js` › `db password` | DB password, shared by app and db |

## Data

`{{ composition_config }}/postgres` holds everything (pages, users, config). Content lives in the DB only, so the ZFS policy is `high`.

## Deploy

```bash
ansible-playbook playbooks/hosts/minipc-8gb-camina/core.yaml --tags composition -e target_composition=wikijs
```
