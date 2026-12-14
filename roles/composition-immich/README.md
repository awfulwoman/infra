# Immich

[Immich](https://immich.app) is a self-hosted photo and video management solution ([GitHub](https://github.com/immich-app/immich)).

The composition runs four services: `immich-server` (the web app, pinned `v3.4.2`), `immich-machine-learning` (same version, for smart search etc., CPU only), Valkey (Redis-compatible cache), and Immich's Postgres image (with vector extensions for ML search). The originals live outside the composition: `UPLOAD_LOCATION` points at the existing photo library on `{{ compositions_immich_photo_path }}` (default `/slowpool/charlie/photos`), which is ZFS-backed and backed up as `critical` — the composition dataset only holds the database.

Exposed at `https://immich.{{ domainname_infra }}` via Traefik (port 2283).

## OAuth login (Authentik)

OAuth settings come from `templates/immich-config.json.j2` (mounted via `IMMICH_CONFIG_FILE`). This makes the whole Admin > Settings UI read-only; only `oauth` is set, the rest stays at Immich defaults. Change settings in the template, not the UI.

- `autoRegister` is off: a user with no matching Immich account fails to log in instead of getting an empty duplicate. Create the Immich user first.
- First OAuth login matches the Immich account by **email**, so the Immich email must equal the Authentik user's email. After that the stable Authentik user ID is stored. Alternatively, link from Account Settings while logged in with a password.
- Password login stays on as a fallback if Authentik is down.
- The client secret comes from `authentik_oidc_apps` (1Password `App - Authentik` › `immich client secret`), shared with the Authentik application definition.
- Mobile apps use the dedicated redirect URI (`mobileOverrideEnabled`).

## Data

| Path | Purpose |
|------|---------|
| `{{ compositions_immich_photo_path }}` | Original photos/videos (existing library, not managed by this role) |
| `{{ composition_config }}/postgres` | Postgres database (container-owned, no chmod) |
| `model-cache` Docker volume | Machine-learning model cache |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=immich
```

## DNS

Registers subdomain: `immich`
