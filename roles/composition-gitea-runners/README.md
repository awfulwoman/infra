# Gitea Act Runners

Deploys [Gitea Act Runner](https://gitea.com/gitea/act_runner) instances that execute Gitea Actions CI/CD jobs. Runners connect to the Gitea instance at `https://gitea.{{ domainname_infra }}` and run jobs inside Docker containers.

One runner (`runner01`) is active. A second (`runner02`) is defined but commented out in the compose template.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `gitea_runner_registration` | 1Password `App - Gitea` › `runner registration token` | Registration token for the Gitea instance |
| `gitea_runner_port` | `8999` | Cache server port |

## Runner Configuration (`templates/config.yaml`)

- **Capacity**: 2 concurrent jobs per runner.
- **Labels**: `ubuntu-latest`, `ubuntu-22.04`, `ubuntu-latest-slim`, `ubuntu-22.04-slim` (all Docker-based using official Gitea runner images).
- **Cache server**: enabled, bound to the host's Tailscale IP (`ansible_facts['tailscale0']['ipv4']['address']`) on port `{{ gitea_runner_port }}`, storing in `/opt/gitea/cache` (mounted as `/cache`).
- **Tool cache**: `/opt/gitea/hostedtoolcache` mounted as `/opt/hostedtoolcache` inside the container.

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/runner01` | Runner state and registration data |
| `/opt/gitea/cache` | Actions cache storage |
| `/opt/gitea/hostedtoolcache` | Hosted tool cache (e.g., Node, Python) |
| `/var/run/docker.sock` | Docker socket for spawning job containers |

## Notes

- Runs privileged with the host Docker socket mounted; job containers join `{{ default_docker_network }}`.
- The runner name is `{{ ansible_facts['hostname'] }}-runner01`, for easy identification in the Gitea UI. The role is host-agnostic — any host that can reach the Gitea instance can run it.

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=gitea-runners
```
