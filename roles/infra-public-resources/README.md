# Public Resources

Provisions the internet-facing side of the infrastructure on Hetzner Cloud,
through Terraform templates that Ansible renders and applies. The role runs on
deedee (`playbooks/hosts/raspberry-pi4-2gb-deedee/core.yaml`), whose nightly
run applies the plan whenever it differs.

Domain names are personal, so they stay encrypted (`vault_domainname_*`). The
records themselves are public information.

The role manages:

- **Servers**: one public server (`public-server-01`, Ubuntu 24.04, nbg1)
  with an attached 20 GB volume. Its SSH keys come from
  `github.com/awfulwoman.keys`, but changes to `ssh_keys` and `user_data` are
  ignored in Terraform — the key list changes whenever a GitHub key is added,
  and without this an unrelated apply would destroy the server.
- **Floating IP**: a reserved IPv4, assigned to the server, with reverse DNS.
- **Firewall**: one cloud-level firewall, applied by the `secured` label.
  Inbound: SSH, HTTP, HTTPS and ICMP.
- **DNS**: Hetzner zones and records for the personal domains — A records at
  the floating IP, plus the MX, DKIM, SPF and verification records for the
  mail provider.
- **Storage Boxes**: see below.

One of the zones managed here doubles as the internal infra domain:
[infra-named](../infra-named) serves it on the LAN through split-horizon
views, and publishes the derived record set back to that public zone.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `infra_publicresources_tf_apply` | `true` | Render, plan and apply; `false` renders only |
| `infra_publicresources_tf_plan_only` | `false` | Stop after the plan; with `infra_publicresources_debug` it shows what an apply would do |
| `infra_publicresources_provider_upgrade` | `false` | Run once after changing a version constraint in `versions.tf` (the lock file pins the provider) |
| `infra_publicresources_hcloud_token` | Ansible Vault `vault_hetzner_api_key_rw` | Hetzner API token, passed at apply time so it lands in no `.tf` file or environment variable |

## DigitalOcean

The role no longer manages DigitalOcean resources. It removes a stale
`digitalocean.tf` from the working directory, so a leftover render cannot keep
creating them.

## Storage Boxes

`infra_publicresources_hcloud_storage_box` declares Hetzner Storage Boxes and their sub-accounts. The passwords come from Ansible Vault. The role passes them to Terraform as variables when it applies the plan, so they are not written into the rendered `.tf` files. They are in the Terraform state.

Hetzner assigns the host name and user name of each sub-account. The play prints them after it applies the plan.

A Storage Box has `prevent_destroy` and delete protection set, because replacing one destroys its contents.

## State

The role stores state on the machine that runs it, at
`/fastpool/terraform/public-resources` on deedee. Only one person uses this machine, and only Ansible runs Terraform plans on it, so this is a reasonably safe setup.
