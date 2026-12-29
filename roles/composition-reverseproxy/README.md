# Reverse Proxy

Deploys [Traefik v3](https://traefik.io/) as the central HTTP/HTTPS reverse proxy for all Docker Compose services. Traefik auto-discovers containers through Docker socket labels (`traefik.enable=true`), redirects all HTTP traffic to HTTPS, and routes every other composition through the shared `default_docker_network`. The dashboard and API answer at `traefik-{host}.{{ domainname_infra }}`.

## TLS

Two flags set the host's TLS posture. They are defined in `inventory/group_vars/all.yaml` rather than role defaults, because every composition that emits a `certresolver` label reads them (see #276):

- `reverseproxy_use_letsencrypt` (default `true`): ACME resolver with a Let's Encrypt DNS challenge via the Hetzner nameservers, stored in `{{ composition_config }}/letsencrypt/acme.json`, cert email `certs@{{ domainname_personal }}`.
- `reverseproxy_wildcard_cert` (default `false`): mounts the internal `*.{{ domainname_infra }}` wildcard bundle and makes it Traefik's default certificate (requires the `wildcard-cert` provider). Extra bundles in `reverseproxy_extra_cert_dirs` are offered alongside it; Traefik picks by SNI.

No host uses ACME any more — every host serves the internal wildcard, and public names get their certificates from bertha's bundles too. On a dual-mode host the role prunes old internal-domain certificates from the ACME store (`files/prune-acme-internal-certs.py`, Traefik stopped while the store is rewritten): an exact-name match beats the wildcard during SNI selection, so those certs would otherwise be renewed forever.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `reverseproxy_use_letsencrypt` | `true` (group_vars) | Run the ACME resolver with a Hetzner DNS challenge |
| `reverseproxy_wildcard_cert` | `false` (group_vars) | Serve the internal wildcard bundle as the default certificate |
| `reverseproxy_wildcard_cert_dir` | `/etc/ssl/internal-wildcard` | Where `client-cert-distribution` installs the internal wildcard bundle |
| `reverseproxy_extra_cert_dirs` | `[]` | Further cert bundles to mount and offer by SNI |
| `reverseproxy_whoami` | `false` | Deploy the `traefik/whoami` debug service at `whoami-{host}.{{ domainname_infra }}` |
| `reverseproxy_traefik_domain` | `traefik-{host}.{{ domainname_infra }}` | Hostname for the Traefik dashboard and API |
| `traefik_providers` | unset | Pre-built provider files to install into `{{ composition_config }}/providers/` |
| `reverseproxy_vm_routes` | unset | Static routes to services on QEMU VMs (internal NAT): `name`, `host`, `backend`, optional `middlewares` |
| Ansible Vault `vault_hetzner_api_key_rw` | *(vault)* | Hetzner DNS API token for the ACME challenge |

## Ports

| Port | Protocol | Purpose |
|---|---|---|
| 80 | TCP | HTTP (redirects to HTTPS) |
| 443 | TCP | HTTPS |

## Providers

`traefik_providers` copies pre-built provider files from `templates/providers/` into `{{ composition_config }}/providers/`: `esphome`, `gateway`, `gotosocial`, `homeassistant`, `immich`, `musicassistant`, `ollama`, `personalsite`, `watchyourlan` and `wildcard-cert`.

The `ollama` provider serves `ollama.{{ domainname_infra }}` over TLS and proxies to Ollama on malcolm (`llm_default_ollama_backend_url`). It is enabled on camina, which also claims the `ollama` DNS label. Consumers use `llm_default_ollama_base_url` / `llm_default_openai_uri`, which point at that name.

`reverseproxy_vm_routes` renders `providers/vm-routes.yaml` with one file-provider router per VM.

## DNS

Registers `whoami-{host}` and `traefik-{host}` labels — a single hyphenated label, because a `*.{{ domainname_infra }}` wildcard cannot cover a multi-level name (see #271). The internal CNAMEs are derived by the `dns_records` filter in `infra-named` from `composition_dns_subdomains`; some hosts suppress the default labels and register their own.

## Deploy

Runs on agatha, backups, camina, deedee, homebrain, public01, randolph and storage.

```bash
ansible-playbook playbooks/hosts/<host>/core.yaml --tags composition -e target_composition=reverseproxy
```
