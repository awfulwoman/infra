# Whoami

Deploys [traefik/whoami](https://github.com/traefik/whoami), a tiny debug server that answers every HTTP request with the headers it received — useful for checking that Traefik routing, TLS and forwarded headers behave as expected. It needs no configuration and stores nothing.

The container publishes `127.0.0.1:8282` → container port 80, and Traefik routes `whoami.<hostname>.{{ domainname_infra }}` to it.

No host currently deploys this composition. The reverseproxy role has its own `reverseproxy_whoami` flag that runs the same image as `whoami-{host}.{{ domainname_infra }}`; it is off everywhere too.

## Design Notes

The dotted router name `whoami.<hostname>.{{ domainname_infra }}` cannot be covered by the internal wildcard certificate (see #271), and `composition_whoami_subdomains` is not one of the `composition_dns_subdomains` labels that `infra-named` derives, so the name is never registered in internal DNS. Deploy it as-is for a quick debug check, or fix both up before relying on it.

## Ports

| Port | Protocol | Purpose |
|---|---|---|
| 8282 (localhost only) | TCP | whoami HTTP (also routed via Traefik) |

## Deploy

Not in any host's compositions list today. To try it, add `whoami` to a host's compositions and run:

```bash
ansible-playbook playbooks/hosts/<host>/core.yaml --tags composition -e target_composition=whoami
```
