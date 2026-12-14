# GitHub to KaraKeep

Runs [github2karakeep](https://github.com/hasansino/github2karakeep), a background service that syncs GitHub starred repositories into a [KaraKeep](https://karakeep.app/) bookmark list. Starred repos are imported with their topics as tags and grouped under the `github2karakeep` list and tag. No web UI, no exposed ports.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `github2karakeep_gh_token` | 1Password `External - GitHub` › `stars token` | GitHub token used to list starred repos |
| `github2karakeep_kk_url` | `https://karakeep.{{ domainname_infra }}` | KaraKeep instance URL |
| `github2karakeep_kk_token` | 1Password `App - Karakeep` › `github2karakeep api token` | KaraKeep API token |
| `github2karakeep_schedule` | `@daily` | Currently unused; the env template hardcodes `UPDATE_INTERVAL=12h` |

## Behaviour

- Syncs up to 100 repos per page (`GH_PER_PAGE=100`) and extracts GitHub topics as KaraKeep tags (`GH_EXTRACT_TOPICS=true`).
- Exports 10 items per run (`EXPORT_LIMIT=10`), checks every 12 hours (`UPDATE_INTERVAL=12h`).
- All imports are tagged `github2karakeep` and added to the `github2karakeep` list.
- GitHub username is hardcoded to `awfulwoman` in the env template.

## Integrations

- **KaraKeep** (`composition-karakeep`): requires a running instance and a valid API token.

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=github2karakeep
```
