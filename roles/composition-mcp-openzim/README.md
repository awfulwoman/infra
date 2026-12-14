# MCP OpenZIM

Deploys [openzim-mcp](https://github.com/cameronrye/openzim-mcp) (`ghcr.io/cameronrye/openzim-mcp`), an MCP server that lets clients search and read ZIM files — offline copies of Wikipedia and other sites — over Streamable HTTP on port 8000. Requests authenticate with a bearer token (`OPENZIM_MCP_AUTH_TOKEN`).

The ZIM library lives at `{{ composition_openzim_mcp_zim_path }}` (default `/slowpool/shared/zim`), mounted read-only at `/data`; the server serves the files the download service drops into `/data/library`. The role also deploys a oneshot systemd service (`zim-library-download.service` plus `/usr/local/bin/download-zim-library.sh`) that downloads each file in `composition_openzim_mcp_zim_files` when missing and then emails a completion notice. It runs at deploy time, not on a schedule. The same library is served for humans by `composition-kiwix`.

The composition stores no data of its own; the library dataset is `slowpool/shared/zim` with `policy: high` on storage.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `composition_openzim_mcp_zim_path` | `/slowpool/shared/zim` | Library root, mounted read-only at `/data` |
| `composition_openzim_mcp_zim_download_path` | `{{ composition_openzim_mcp_zim_path }}/library` | Where the download service writes ZIM files |
| `composition_openzim_mcp_zim_files` | Wikipedia EN (maxi), zimgit-water, restarters, trueprepper.com | ZIM files downloaded when missing |
| 1Password `App - MCP OpenZIM` › `auth token` | *(1Password)* | Bearer token for the MCP endpoint |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mcp-openzim
```

## DNS

Defaults declare subdomains `zim` and `wiki`, but storage deploys with
`labels: []`, so no DNS records are registered — an override that
reproduces the live state (see the overrides comment in that host's
`compositions:` list).
