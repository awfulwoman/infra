# Kiwix

[Kiwix](https://www.kiwix.org/) serves offline copies of websites (Wikipedia, manuals, guides) as ZIM files. The role deploys `ghcr.io/kiwix/kiwix-serve`, which serves every `*.zim` file in a shared library directory read-only, with a built-in catalog and reader UI.

The library at `{{ composition_kiwix_zim_path }}` is not written by this role: it is populated by the `zim-library-download` service deployed by `composition-mcp-openzim`, which runs on the same host. The composition stores no data of its own, and port 8080 is internal — Traefik is the only way in, at `kiwix.{{ domainname_infra }}`.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `composition_kiwix_zim_path` | `/slowpool/shared/zim/library` | ZIM library, mounted read-only at `/data` |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=kiwix
```

## DNS

Registers subdomain: `kiwix`
