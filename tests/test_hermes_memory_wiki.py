"""The memory-wiki plugin is pinned, opt-in, and enabled per profile.

The gateway runs a request scoped to another served profile against that
profile's own plugins.enabled (hermes_cli/web_server_plugin_profiles.py), so
installing the plugin once shows only the launch profile. The hermes host
therefore lists every other profile in composition_hermes_memory_wiki_profiles
and the role installs the pinned plugin into each of them.
"""

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
ROLE = REPO / "roles/composition-hermes"
DEFAULTS = yaml.safe_load((ROLE / "defaults/main.yaml").read_text())
HOST = yaml.safe_load((REPO / "inventory/host_vars/server-64gb-storage/core.yaml").read_text())
TEMPLATE = (ROLE / "templates/config.yaml.j2").read_text()
TASKS = (ROLE / "tasks/main.yaml").read_text()


def test_role_default_stays_opt_in():
    assert DEFAULTS["composition_hermes_memory_wiki"] is False
    assert DEFAULTS["composition_hermes_memory_wiki_profiles"] == []


def test_pin_is_a_full_commit_sha():
    assert re.fullmatch(r"[0-9a-f]{40}", DEFAULTS["composition_hermes_memory_wiki_version"])


def test_install_source_names_the_plugin_subdirectory():
    assert DEFAULTS["composition_hermes_memory_wiki_repo"].endswith("#memory-wiki")


def test_template_enables_the_plugin_only_when_asked():
    # The test environment has no Jinja, so check the guard textually: the
    # append sits directly inside an `if composition_hermes_memory_wiki` block.
    assert re.search(
        r"\{% if composition_hermes_memory_wiki %\}\n"
        r"\{% set _enabled_plugins = _enabled_plugins \+ \['memory-wiki'\] %\}\n"
        r"\{% endif %\}\n",
        TEMPLATE,
    )


def test_template_appends_the_wiki_after_the_connector():
    connector = TEMPLATE.index("['hermes-mobile-app-connector']")
    wiki = TEMPLATE.index("['memory-wiki']")
    enabled_loop = TEMPLATE.index("{% for _plugin in _enabled_plugins %}")
    assert connector < wiki < enabled_loop


def test_hermes_host_opts_in_for_every_other_profile():
    assert HOST["composition_hermes_memory_wiki"] is True
    # coding is the role-managed agentmemory profile; the rest are created by hand.
    assert HOST["composition_hermes_memory_wiki_profiles"] == [
        "coding", "homeassistant", "researcher", "secretary",
    ]


def test_tasks_install_pinned_and_enable_per_profile():
    assert "--ref {{ composition_hermes_memory_wiki_version }}" in TASKS
    assert "hermes -p {{ memory_wiki_profile }} plugins install" in TASKS
    # `plugins enable` only knows a profile's own plugins/, so it cannot be used for the root copy.
    assert "plugins enable memory-wiki" not in TASKS
