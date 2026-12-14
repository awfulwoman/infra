# MCP Weather

Weather MCP server ([@dangahagan/weather-mcp](https://github.com/dangahagan/weather-mcp)) — weather tools backed entirely by free public APIs (NOAA, Open-Meteo). No API keys required, and the role gives the container no secrets to guard.

Upstream ships 17 tools (forecasts, alerts, air quality, marine, radar, lightning, rivers, wildfires, historical data back to 1940), but the default `basic` preset enables six: `get_weather_summary`, `forecast`, `current_conditions`, `alerts`, `search_location`, `check_service_status`. Widen it with `composition_mcp_weather_enabled_tools` (`standard`/`full`/`all`, or individual tool names).

Upstream only speaks MCP over stdio, so the image installs `mcp-proxy`, which
spawns the package via `npx` and re-exposes it as Streamable HTTP on port 8000,
fronted by Traefik at `weathermcp.{{ domainname_infra }}`. No auth is
configured; Traefik scopes access to the Tailscale network.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `composition_mcp_weather_package_version` | `1.13.0` | Upstream `@dangahagan/weather-mcp` version run via npx |
| `composition_mcp_weather_proxy_version` | `0.12.0` | `mcp-proxy` version bridging stdio to HTTP |
| `composition_mcp_weather_mcp_sdk_version` | `1.29.0` | Pinned MCP SDK: mcp-proxy 0.12.0's unbounded `mcp>=1.17.0` resolves to mcp 2.0.0, which crashes on import |
| `composition_mcp_weather_port` | `8000` | HTTP listen port |
| `composition_mcp_weather_enabled_tools` | `basic` | Tool preset exposed to clients |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=mcp-weather
```

## DNS

Registers subdomain: `weathermcp`

## Adding to Claude Code

```bash
claude mcp add --transport http --scope user weather https://weathermcp.{{ domainname_infra }}/mcp
```

## Adding to Hermes (jarvis/nabu)

The Hermes agents run on agatha, not storage, so they reach the server through
its Traefik endpoint rather than the bare service name. Add an entry to
`composition_hermes_<name>_mcp_servers` in the consuming host's vars:

```yaml
composition_hermes_jarvis_mcp_servers:
  weather:
    url: "https://weathermcp.{{ domainname_infra }}/mcp"
    enabled: true
```
