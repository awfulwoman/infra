# certbot

<img width="140" alt="image" src="https://github.com/user-attachments/assets/3d52224f-4850-48f9-8327-2a1033803dbc" align="right" width="10px" />

This is not _really_ certbot. It is a set of Ansible tasks joined to copy some of the function of the [real certbot](https://certbot.eff.org/).

The certificates include wildcards, so the role uses only [DNS-01 challenges](https://letsencrypt.org/docs/challenge-types/#dns-01). The challenge TXT records are created and removed through the Hetzner DNS API (token `vault_hetzner_api_key_rw`), so the zone of every certificate domain must be hosted on Hetzner.

The role downloads the certs to the host. A separate role is needed to distribute them elsewhere.

A domain entry in `infra_certbot_domains` can set `distribute: true`. This copies its newest fullchain and private key into `infra_certbot_distribution_dir` on every run, so the role heals itself if that directory is ever wiped or falls out of sync. This write is local and atomic; the role touches nothing outside the host. Serving that directory to other hosts is out of scope for this role.

An entry without `subdomain` is a certificate for the bare domain. A wildcard does not cover its own apex, so a domain that needs both gets two entries.

An entry can set `key: <filename>` to use a private key other than `infra_certbot_csr_private_key_filename`. The role creates it on first use. Entries that name the same key share it. Every host a bundle is distributed to holds that bundle's key, so give certificates a separate key when they go to fewer hosts than the rest.

## Variables

All paths (ACME account, CSRs, certificates, distribution) live under the host's `acme_path`.

| Variable | Default | Purpose |
|---|---|---|
| `infra_certbot_domains` | throwaway test subdomains | Certificates to manage: `domain`, optional `subdomain`, optional `distribute: true`, optional `key` |
| `infra_certbot_dir` | Let's Encrypt staging directory | ACME endpoint; bertha's host_vars override to the production directory |
| `infra_certbot_email` | `letsencrypt@{{ domainname_personal }}` | ACME account contact |
| `infra_certbot_debug` | `false` | Print ACME account, challenge and renewal details |

## Deploy

bertha runs this role in its `core.yaml`, which the nightly Playrunner run applies. That nightly run is what renews certificates: the role checks each existing certificate's ACME renewal window (ARI) and issues a new one only once Let's Encrypt suggests it.

The defaults alone never mint a real certificate — they point at the staging directory and declare test subdomains. bertha's host_vars switch to production and declare the real certificates.

```bash
ansible-playbook playbooks/hosts/router-4gb-bertha/core.yaml --tags infra-certbot
```
