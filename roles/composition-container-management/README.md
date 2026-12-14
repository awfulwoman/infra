# Container Management

Deploys [Watchtower](https://github.com/nickfedor/watchtower), the container
that manages the others: on a schedule it pulls fresh images and recreates
every running container whose image has changed. It is the only service in
this composition. It has no web UI, no published port and no Traefik route —
it reaches the Docker daemon through a read-write mount of
`/var/run/docker.sock`.

## Behaviour

- Updates run hourly at minute 30 (`WATCHTOWER_SCHEDULE`, a 6-field cron
  with seconds). `WATCHTOWER_CLEANUP=true` removes the superseded images
  after each update.
- `WATCHTOWER_UPDATE_ON_START` is deliberately unset. On startup it swept
  and recreated every container immediately, which on 2026-11-25 raced a
  core run and took the Docker daemon down mid-deploy (homebrain #721).
  The schedule alone does the work.
- A container can opt out with the
  `com.centurylinklabs.watchtower.enable=false` label. Roles whose images
  are pinned for Renovate set it (authentik, paperless-ngx, downloads,
  finances and others), because watchtower updating a `depends_on` target
  stops the containers waiting for it.

## Deploy

Runs on homebrain, deedee, storage, backups and public01. Redeploy on one host:

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=container-management
```
