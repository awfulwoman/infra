# Script to share my personal site's repo

This role deploys `share-site.sh` plus a set of demo content, and schedules the script with cron (daily at 23:00). The script takes the self-hosted, private repo for the [personal site](https://awfulwoman.com) and edits it for public release: it removes the real content, replaces it with the demo content, and force-pushes the truncated repo to GitHub.

The script clones `awfulwoman/personal-site` from the internal Gitea, deletes `public/`, `resources/`, `content/` and `.git`, copies the demo `content/` into place, re-initialises the repository, and force-pushes to `github.com/awfulwoman/personal-site`. The GitHub token is read from 1Password `External - GitHub` › `share-site token` at deploy time and baked into the script.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `script_share_personal_site_path` | `/opt/scripts/share-site` | Working directory for the script, clone and demo content |
| `script_share_personal_site_name` | `personal-site` | Name of the clone directory |

## Deploy

Runs on deedee:

```bash
ansible-playbook playbooks/hosts/raspberry-pi4-2gb-deedee/core.yaml --tags script-share-personal-site
```

* Website: https://awfulwoman.com
* Public GitHub repo: https://github.com/awfulwoman/personal-site
