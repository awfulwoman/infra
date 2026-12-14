# MCP SearXNG

Deploys [mcp-searxng](https://github.com/isokoliuk/mcp-searxng) (`isokoliuk/mcp-searxng`), an MCP server that exposes SearXNG search to MCP clients over Streamable HTTP on port 3000, fronted by Traefik at `searchmcp.{{ domainname_infra }}`.

Requests authenticate with a bearer token (`MCP_HTTP_AUTH_TOKEN`). The server queries the SearXNG instance deployed by `composition-searxng` at `http://searxng:8080` over the shared Docker bridge network, so that composition must run on the same host. `MCP_HTTP_ALLOW_PRIVATE_URLS=true` lets it open private (Tailscale) URLs when fetching results. The composition stores no data of its own.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| 1Password `App - MCP SearXNG` › `auth token` | *(1Password)* | Bearer token for the MCP endpoint |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mcp-searxng
```

## DNS

Registers subdomain: `searchmcp`
