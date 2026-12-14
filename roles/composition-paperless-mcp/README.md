# composition-paperless-mcp

MCP server for Paperless-ngx
(https://github.com/OrellBuehler/paperless-mcp) — exposes the Paperless REST
API as MCP tools, so an agent can search, filter, tag and organise the archive
without touching the database directly. Optional semantic search over a local
sqlite-vec index.

Runs in HTTP mode as a sidecar to the `paperless-ngx` composition, at
`https://paperlessmcp.{{ domainname_infra }}/mcp`.

## Authentication

Every client sends its **own Paperless API token** as
`Authorization: Bearer <token>` (or `X-Paperless-Token`). Nothing is stored
server-side for clients to share, and each caller sees only what its Paperless
account can see — the same shape as `composition-mcp-kagisearch`.

`PAPERLESS_TOKEN` in the environment is separate: it is the admin/indexer token.
It builds the shared embedding index and is the only token that may call
`sync_embeddings`. It is read from the same 1Password field
`composition-paperless-ngx` uses, so the two cannot drift.

## HTTP mode is deliberately narrower

Upstream unregisters the tools that touch the server's own disk, because that
disk is shared by every caller: `upload_document`, `upload_document_version`,
`bulk_download_documents`, `extract_document_pages`. Use `upload_from_url` to
add a document, which refuses private and loopback addresses. Reads, search,
metadata edits, bulk edit, delete, trash, share links, workflows and mail rules
all work.

## Semantic search

`EMBEDDINGS_ENABLED=true` with `EMBEDDING_PROVIDER=ollama`, pointed at
`{{ llm_default_ollama_base_url }}` (malcolm, over Traefik) using
`nomic-embed-text` — 768 dimensions.

`composition-agentmemory` uses `embeddinggemma` instead, but that model will not
load on this Ollama: `llama-server` reports `done_getting_tensors: wrong number
of tensors; expected 316, got 314` against a complete, freshly pulled blob (the
manifest size matches the file). `nomic-embed-text` embeds fine and is the
provider's documented default. The store is keyed by model, so switching back
later is one `sync_embeddings` run.

The index is not built by the role. Run `sync_embeddings` once through a client
with the admin token, and again when a batch of documents lands:

```
sync_embeddings            # indexes whatever is not yet in the store
embedding_status           # how far along it is
```

The store lives in `/data` and is cheap to rebuild, so it is not part of the
backup contract.

## Variables

| Variable | Purpose |
| --- | --- |
| `composition_paperless_mcp_api_token` | Admin/indexer token, from 1Password |
| `composition_paperless_mcp_api_version` | REST API version; `10` matches 3.5.x |
| `composition_paperless_mcp_embedding_model` | Ollama model for embeddings |
| `composition_paperless_mcp_embedding_dimensions` | Its vector width |

The image tag is inline in `docker-compose.yaml.j2` so Renovate can see it.

## Data

`{{ composition_config }}/data` — the sqlite-vec index. Declared `policy: none`
in the host's ZFS block: it is derived from the archive and rebuilt by
`sync_embeddings`.

## Healthcheck

`nc -z 127.0.0.1 3001`, not the usual `/dev/tcp` probe. The image is Alpine (no
bash), and no path answers 2xx — `GET /` is 404 and `GET /mcp` is 401 without a
token, so `wget --spider` fails on a perfectly healthy server. busybox `nc`
handles `-z`.

## Adding a client

opencode / Claude Code (HTTP transport):

```bash
claude mcp add --transport http --scope user paperless \
  https://paperlessmcp.{{ domainname_infra }}/mcp \
  --header "Authorization: Bearer <PAPERLESS_API_TOKEN>"
```

## Deploy

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml \
  --tags composition -e target_composition=paperless-mcp
```
