# TubeSync

[TubeSync](https://github.com/meeb/tubesync) archives YouTube channels and playlists into the local media library: it subscribes to channels, downloads new media on a schedule and writes it in the standard media layout. Downloads land directly in the shared YouTube media path, so the media server library picks them up without further wiring.

The web UI listens on container port 4848, published on localhost only; it is reached via Traefik at `tubesync.{{ domainname_infra }}`.

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}` | TubeSync config and database (mounted at `/config`) |
| `{{ shared_media_path }}/youtube` | Downloaded media (mounted at `/downloads`) |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=tubesync
```

## DNS

Registers subdomain: `tubesync`
