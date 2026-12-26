#!/usr/bin/env python3
"""Sync the awfulwoman/agents skills the Hermes profiles ask for.

Deployed by the composition-hermes role to data/bin and run inside the
container on every apply (README.md#agent-skills). The source of truth for
"which skill for which agent" is each skill's SKILL.md frontmatter in the
agents repo:

    metadata:
      hermes:
        profiles: [coding]

The agentskills.io spec reserves `metadata` as the client-specific map and
Hermes's own skills write `metadata.hermes.*` blocks, so that namespace is
the sanctioned targeting flag. The discovery path is the GitHub Contents API
through `gh` (the container's shim holds the rotating GitHub App token), and
the install path is Hermes's own manager, `hermes -p <profile> skills
install <repo>/skills/<name> --yes --force`; skills land in the profile's
skills/ directory, beside the packs the profile was seeded with. Only first
party names (awfulwoman-*) are ever uninstalled, so a withdrawn or re-flagged
skill is pruned from a profile it no longer targets and nothing of Hermes's
own is ever touched.

Output: human lines plus one machine summary, the last line of stdout:

    installed=awfulwoman-beszel,awfulwoman-camofox pruned= skipped=11 changed=2
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

# In-container view of the composition's data volume (the host's
# {{ composition_config }}/data). The container mounts it at /opt/data.
DATA_ROOT = Path("/opt/data")
SKILLS_SUBDIR = "skills"
# Only names with this prefix are ever uninstalled; the prefix doubles as
# the first-party marker the agents repo documents.
FIRST_PARTY_PREFIX = "awfulwoman-"
# First-party skills declare the block in exactly this shape (README of the
# agents repo); anything else is treated as unflagged.
FRONTMATTER_RE = re.compile(r"\A---\n(.+?)\n---\n", re.DOTALL)


def gh_api(*args: str, timeout: int = 60) -> str:
    result = subprocess.run(
        ["gh", "api", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(f"gh api {' '.join(args[:2])}... failed: {result.stderr.strip()[:400]}")
    return result.stdout


def list_first_party_skills(repo: str) -> dict[str, list[str]]:
    """Map skill name -> profiles it flags, from the repo's skills/*/SKILL.md."""
    listing = json.loads(gh_api(f"repos/{repo}/contents/{SKILLS_SUBDIR}"))
    targets: dict[str, list[str]] = {}
    for entry in listing:
        if entry.get("type") != "dir":
            continue
        name = entry["name"]
        if not name.startswith(FIRST_PARTY_PREFIX):
            continue
        raw = gh_api(
            f"repos/{repo}/contents/{SKILLS_SUBDIR}/{name}/SKILL.md",
            "-H", "Accept: application/vnd.github.raw",
        )
        match = FRONTMATTER_RE.match(raw)
        if not match:
            print(f"  skip {name}: no frontmatter")
            continue
        flag = (yaml.safe_load(match.group(1)) or {}).get("metadata", {}).get("hermes", {}).get("profiles") or []
        if flag:
            targets[name] = [str(p) for p in flag]
            print(f"  wants {name}: {', '.join(flag)}")
    return targets


def install(skill: str, repo: str, profile: str) -> None:
    subprocess.run(
        ["hermes", "-p", profile, "skills", "install", f"{repo}/{SKILLS_SUBDIR}/{skill}",
         "--yes", "--force"],
        check=True,
        timeout=300,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )


def uninstall(skill: str, profile: str) -> bool:
    try:
        subprocess.run(
            ["hermes", "-p", profile, "skills", "uninstall", skill, "--yes"],
            check=True,
            timeout=120,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        # A hub record can be missing for files someone dropped in by hand;
        # removing the directory itself is then the only way forward.
        print(f"  uninstall {skill} failed ({str(exc).splitlines()[-1][:120]}); removing directory")
        return False
    return True


def sync_profile(profile: str, repo: str, targets: dict[str, list[str]], refresh: bool) -> tuple[list[str], list[str]]:
    home = DATA_ROOT / "profiles" / profile
    skills_dir = home / SKILLS_SUBDIR
    if not skills_dir.is_dir():
        print(f"  profile {profile}: no skills directory, skipping")
        return ([], [])
    wanted = sorted(name for name, profiles in targets.items() if profile in profiles)
    installed: list[str] = []
    pruned: list[str] = []
    for skill in wanted:
        if (skills_dir / skill).is_dir() and not refresh:
            continue
        try:
            install(skill, repo, profile)
            installed.append(skill)
            print(f"  installed {skill} into {profile}")
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            stderr = getattr(exc, "stderr", "") or ""
            print(f"  FAILED {skill}: {stderr.strip()[-200:]}")
            sys.exit(2)
    existing = sorted(
        p.name for p in skills_dir.iterdir()
        if p.is_dir() and p.name.startswith(FIRST_PARTY_PREFIX) and p.name not in wanted
    )
    for skill in existing:
        # A skill uninstalled below leaves its directory behind when the hub
        # record is stale; verify before pruning the files.
        gone = uninstall(skill, profile)
        if not gone:
            shutil.rmtree(skills_dir / skill)
        pruned.append(skill)
        print(f"  pruned {skill} from {profile}")
    return (installed, pruned)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="owner/repo of the agents repo")
    parser.add_argument("--profile", action="append", required=True, help="profile to sync (repeatable)")
    parser.add_argument("--refresh", action="store_true",
                        help="reinstall flagged skills even when present (deploy version bump)")
    args = parser.parse_args()

    print(f"agent-skills sync: {args.repo} -> {', '.join(args.profile)}"
          + (" (refresh)" if args.refresh else ""))
    try:
        targets = list_first_party_skills(args.repo)
    except (RuntimeError, json.JSONDecodeError) as exc:
        print(f"agent-skills sync aborted: {exc}")
        return 1

    all_installed: list[str] = []
    all_pruned: list[str] = []
    for profile in args.profile:
        installed, pruned = sync_profile(profile, args.repo, targets, args.refresh)
        all_installed.extend(installed)
        all_pruned.extend(pruned)

    changed = len(all_installed) + len(all_pruned)
    print(f"installed={','.join(all_installed) or '-'} pruned={','.join(all_pruned) or '-'} changed={changed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
