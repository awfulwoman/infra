"""The memory-wiki plugin is pinned, opt-in, and enabled per profile.

The gateway runs a request scoped to another served profile against that
profile's own plugins.enabled (hermes_cli/web_server_plugin_profiles.py), so
installing the plugin once shows only the launch profile. The hermes host
therefore lists every other profile in composition_hermes_memory_wiki_profiles
and the role enables the plugin there.
"""

import re
from pathlib import Path

import jinja2
import yaml

REPO = Path(__file__).resolve().parents[1]
ROLE = REPO / "roles/composition-hermes"
DEFAULTS = yaml.safe_load((ROLE / "defaults/main.yaml").read_text())
HOST = yaml.safe_load((REPO / "inventory/host_vars/server-64gb-storage/core.yaml").read_text())
TEMPLATE = (ROLE / "templates/config.yaml.j2").read_text()
TASKS = (ROLE / "tasks/main.yaml").read_text()


def render_plugins(**overrides):
    """Render the plugins block the way Ansible does (trim_blocks)."""
    start = TEMPLATE.index("{% set _enabled_plugins = [] %}")
    end = TEMPLATE.index("{% if composition_hermes_multiplex_profiles %}", start)
    env = jinja2.Environment(trim_blocks=True)
    variables = {
        "composition_hermes_mobile_app_connector": False,
        "composition_hermes_memory_wiki": False,
        "composition_hermes_oidc": True,
    }
    variables.update(overrides)
    return yaml.safe_load(env.from_string(TEMPLATE[start:end]).render(**variables))


def test_role_default_stays_opt_in():
    assert DEFAULTS["composition_hermes_memory_wiki"] is False
    assert DEFAULTS["composition_hermes_memory_wiki_profiles"] == []


def test_pin_is_a_full_commit_sha():
    assert re.fullmatch(r"[0-9a-f]{40}", DEFAULTS["composition_hermes_memory_wiki_version"])


def test_install_source_names_the_plugin_subdirectory():
    assert DEFAULTS["composition_hermes_memory_wiki_repo"].endswith("#memory-wiki")


def test_template_enables_the_plugin_only_when_asked():
    assert "memory-wiki" not in (render_plugins()["plugins"].get("enabled") or [])
    assert "memory-wiki" in render_plugins(composition_hermes_memory_wiki=True)["plugins"]["enabled"]


def test_template_keeps_the_connector_next_to_the_wiki():
    enabled = render_plugins(
        composition_hermes_memory_wiki=True, composition_hermes_mobile_app_connector=True
    )["plugins"]["enabled"]
    assert enabled == ["hermes-mobile-app-connector", "memory-wiki"]


def test_hermes_host_opts_in_for_every_other_profile():
    assert HOST["composition_hermes_memory_wiki"] is True
    # coding is the role-managed agentmemory profile; the rest are created by hand.
    assert HOST["composition_hermes_memory_wiki_profiles"] == [
        "coding", "homeassistant", "researcher", "secretary",
    ]


def test_tasks_install_pinned_and_enable_per_profile():
    assert "--ref {{ composition_hermes_memory_wiki_version }}" in TASKS
    assert "hermes -p {{ memory_wiki_profile }} plugins enable memory-wiki" in TASKS
