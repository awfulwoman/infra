# awfulwoman.com

This role serves the [awfulwoman.com](https://awfulwoman.com) personal website through an nginx container. A dedicated deploy user, with an SSH public key, deploys the site content separately into a shared directory on the host. This role provisions the nginx container, its config, and the OS users and groups that this setup needs.

The container handles multiple hostnames: the primary personal domain, plus two legacy domains. `www.<primary>` redirects permanently to the apex. TLS is not requested from Traefik: the certificates for these public names are issued on bertha and distributed to the host, and Traefik picks the matching one by SNI.

## Key Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `awfulwoman_sites_base` | `/fastpool/sites` | Base path for site content on the host |
| `awfulwoman_path` | `{{ awfulwoman_sites_base }}/awfulwoman` | Full path to the site content directory |
| `awfulwoman_deploy_user` | 1Password `External - Site Deployer` › `user` | OS user that CI/CD deploys content as |
| `awfulwoman_deploy_group` | `nginx` | Shared group between the deploy user and the nginx container user |

## Volumes

| Path | Purpose |
|------|---------|
| `{{ awfulwoman_path }}` | Site HTML content root |
| `{{ composition_config }}/nginx.conf` | Custom nginx configuration |
| `{{ composition_config }}/default.conf` | Nginx server (vhost) configuration |

## Integrations

- **Traefik**: Routes `{{ domainname_personal }}`, `{{ vault_domainname_wc }}`, and `{{ vault_domainname_se }}` to the container, using the bertha-issued certificates. No Let's Encrypt certresolver.
- **Deploy user**: A separate system user (1Password `External - Site Deployer` › `user`), with an authorized SSH key, deploys content to `awfulwoman_path`. Both the deploy user and the Ansible user belong to the `nginx` group, for shared directory access.

## Notes

The role adds a default `index.html` when none exists, so the site is never empty after the first deployment.

## Deploy

Runs on public01.

```bash
ansible-playbook playbooks/hosts/vps-hetzner-public01/core.yaml --tags composition -e target_composition=awfulwoman
```
