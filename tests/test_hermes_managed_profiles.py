"""The managed-profiles declaration on the hermes host.

The merge itself is unit tested in test_hermes_profile_config.py. These tests
pin the wiring around it: the role default stays empty, every server a host
names exists in the root table (the role's assert enforces it at deploy time,
this catches it at review time), the host declares the profiles that exist
today, and the tasks keep the two behaviours that stop restart churn.
"""

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
ROLE = REPO / "roles/composition-hermes"
DEFAULTS = yaml.safe_load((ROLE / "defaults/main.yaml").read_text())
HOST = yaml.safe_load((REPO / "inventory/host_vars/server-64gb-storage/core.yaml").read_text())
TASKS = (ROLE / "tasks/main.yaml").read_text()
PROFILES = HOST["composition_hermes_profiles"]


def test_role_default_is_empty():
    assert DEFAULTS["composition_hermes_profiles"] == {}


def test_host_declares_every_profile_it_runs():
    assert set(PROFILES) == {"coding", "homeassistant", "researcher", "secretary"}


def test_profile_names_match_the_roles_pattern():
    assert all(re.fullmatch(r"[a-z][a-z0-9_]*", name) for name in PROFILES)


def test_every_declared_server_exists_in_the_root_table():
    root = set(HOST["composition_hermes_mcp_servers"])
    for name, decl in PROFILES.items():
        assert set(decl.get("mcp_servers", {})) <= root, name


def test_coding_leaves_its_mcp_servers_to_the_agentmemory_block():
    assert "mcp_servers" not in PROFILES["coding"]


def test_retired_servers_are_not_declared():
    for name, decl in PROFILES.items():
        assert not {"obsidian", "n8n"} & set(decl.get("mcp_servers", {})), name


def test_researcher_gets_the_obsidian_skill_that_replaces_the_retired_mcp():
    assert "obsidian" not in PROFILES["researcher"]["config"]["skills"]["disabled"]


def test_bubbles_karakeep_token_is_delivered():
    override = PROFILES["secretary"]["mcp_servers"]["karakeep"]["headers"]["Authorization"]
    token = re.search(r"\$\{(\w+)\}", override).group(1)
    assert token in HOST["composition_hermes_mcp_env_extra_deliveries"]


def test_secrets_stay_out_of_the_declaration():
    text = yaml.safe_dump(PROFILES)
    assert not re.search(r"Bearer (?!\$\{)", text), "headers must carry placeholders only"


def test_tasks_write_only_on_a_difference_by_value():
    assert "_hermes_profile_result != _hermes_profile_seed" in TASKS
    assert "loop: \"{{ _hermes_profile_dirty | default([]) }}\"" in TASKS


def test_tasks_use_the_filter_not_inline_merging():
    assert "hermes_profile_config(" in TASKS


def test_managed_profile_tasks_run_before_the_env_delivery():
    managed = TASKS.index("# Managed profiles")
    delivery = TASKS.index("# MCP placeholder env-file delivery")
    assert managed < delivery
