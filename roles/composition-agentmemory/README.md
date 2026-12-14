# agentmemory

[agentmemory](https://github.com/rohitg00/agentmemory): persistent memory for coding agents (MCP and REST).

- REST API: `https://agentmemory.{{ domainname_infra }}` (Traefik, port 3111)
- Viewer: `https://agentmemory-viewer.{{ domainname_infra }}` (port 3113)
- API calls need `Authorization: Bearer <secret>`. The viewer page itself loads without it and prompts for the token; `/agentmemory/livez` is also open.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `composition_agentmemory_secret` | 1Password `App - AgentMemory` › `secret` | `AGENTMEMORY_SECRET`, the bearer token |
| `composition_agentmemory_llm_model` | `deepseek-v4.1-flash:cloud` | LLM for on-demand reflect/consolidate/crystallize |
| `composition_agentmemory_llm_base_url` | `{{ llm_default_openai_uri }}` | OpenAI-compatible endpoint of malcolm's Ollama, for LLM and embeddings |
| `composition_agentmemory_embedding_model` | `embeddinggemma` | Local embedding model for semantic recall |
| `composition_agentmemory_embedding_dimensions` | `768` | Vector dimension of the embedding model |

## Decisions

- Image is the upstream prebuilt `ghumarerohit/agentmemory` (amd64 and arm64), pinned inline for Renovate.
- The LLM is malcolm's Ollama over its OpenAI-compatible `/v1` endpoint, for on-demand reflect/consolidate/crystallize. Auto-compress stays off: it makes one call per captured observation. Embeddings (`embeddinggemma`, also local on malcolm) power semantic recall. The API key is the placeholder `ollama`, which the endpoint ignores — no key, no secret, nothing leaves the network.
- The container starts as root, chowns `/data`, then drops to `node`.
- The first start downloads the `state` and `http` workers from the iii registry, so it needs network and about a minute (`start_period: 90s`).
- Long-lived opencode sessions raise `MAX_OBS_PER_SESSION` to 5000, the maximum safe for export/import.

## Data

`{{ composition_config }}/data` holds memories and state. ZFS policy `high`.

## Deploy

Runs on camina.

```bash
ansible-playbook playbooks/hosts/minipc-8gb-camina/core.yaml --tags composition -e target_composition=agentmemory
```

The two DNS labels only resolve after the zone is published from bertha:

```bash
ansible-playbook playbooks/hosts/router-4gb-bertha/core.yaml --tags infra-named
```
