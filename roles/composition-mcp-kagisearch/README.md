# MCP Kagi Search

Kagi MCP server — exposes Kagi search and content extraction to MCP clients over Streamable HTTP. The role builds a small image from a templated Dockerfile (`python:3.12-slim` plus `pip install kagimcp`) and serves it on port 8000 via Traefik at `kagimcp.{{ domainname_infra }}`.

The server runs in HTTP mode. Each client supplies its own Kagi API key via
`Authorization: Bearer` header — no server-side key is stored.

The tasks also remove the old `kagimcp` container and its ZFS dataset: this
role is the rename of `composition-kagimcp`.

## Design Notes

The Python 3.12 pin in the Dockerfile is deliberate: kagimcp 1.0.0 declares
`Requires-Python ==3.12.*`, and 1.1.0 drags in pydantic-core, which has no
cp315 wheels. Renovate bumped this to 3.15 twice (#308, #321) and broke the
build both times, so `renovate.json` ignores the file.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `composition_mcp_kagisearch_version` | `1.0.0` | kagimcp version pip-installed into the image |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mcp-kagisearch
```

## Adding to Claude Code

Get your API key from https://kagi.com/settings?p=api, then:

**Global** (all projects, stored in `~/.claude/`):
```bash
claude mcp add --transport http --scope user kagi https://kagimcp.{{ domainname_infra }}/mcp \
  --header "Authorization: Bearer <YOUR_KAGI_API_KEY>"
```

**Project** (shared with repo, stored in `.claude/`):
```bash
claude mcp add --transport http --scope project \
  --header "Authorization: Bearer <YOUR_KAGI_API_KEY>" \
  kagi https://kagimcp.{{ domainname_infra }}/mcp
```
