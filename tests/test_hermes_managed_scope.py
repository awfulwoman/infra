"""Hermes managed scope and the per-profile MCP toggles, as wired in the role and the host.

The merge/seed logic is unit tested in test_hermes_mcp_seed.py. The config the gateway
actually loads was compared with the scope off and on by rendering the templates with the
real host vars (scratch/render_eq.py in the PR description). These tests pin the wiring
that comparison relied on, textually, because CI has no Jinja.
"""

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
ROLE = REPO / "roles/composition-hermes"
DEFAULTS = yaml.safe_load((ROLE / "defaults/main.yaml").read_text())
HOST = yaml.safe_load((REPO / "inventory/host_vars/server-64gb-storage/core.yaml").read_text())
TASKS = (ROLE / "tasks/main.yaml").read_text()
CONFIG_J2 = (ROLE / "templates/config.yaml.j2").read_text()
MANAGED_J2 = (ROLE / "templates/managed-config.yaml.j2").read_text()
COMPOSE_J2 = (ROLE / "templates/docker-compose.yaml.j2").read_text()
PROFILES = HOST["composition_hermes_profiles"]
SERVERS = HOST["composition_hermes_mcp_servers"]


def test_managed_scope_is_opt_in_in_the_role_and_on_for_this_host():
    assert DEFAULTS["composition_hermes_managed_scope"] is False
    assert HOST["composition_hermes_managed_scope"] is True
    assert DEFAULTS["composition_hermes_profiles"] == {}


def test_the_managed_file_pins_lazy_installs_but_never_the_multiplex_flag():
    # the boot's default-plugin pass reads allow_lazy_installs with the managed layer applied, so the pin holds
    assert re.search(r"^security:\n  allow_lazy_installs: false$", MANAGED_J2, re.M)
    # the boot reads gateway.multiplex_profiles RAW from the launch profile's file, so a pin would not stop its
    # write, and the gateway config loader does apply the layer: a pin would reach every named profile's own
    # gateway process (hermes -p <name> gateway run). The launch profile enforces it in its own file instead.
    assert "multiplex_profiles" not in MANAGED_J2


def test_the_managed_file_never_pins_enabled_for_a_server():
    # a pinned leaf wins in every profile and refuses edits, so `enabled` on a server would stop a profile
    # switching it off; the filter strips it from the root table. The only literal is the Webapp's own.
    assert "composition_hermes_mcp_servers | hermes_mcp_definitions" in MANAGED_J2
    assert re.findall(r"^\s*enabled:", MANAGED_J2, re.M) == ["  enabled:"]


def test_the_managed_file_holds_exactly_what_is_the_same_for_every_profile():
    assert set(re.findall(r"^([a-z_]+):", MANAGED_J2, re.M)) == {"security", "providers", "webapp", "dashboard"}
    assert "{'mcp_servers':" in MANAGED_J2 or '{"mcp_servers":' in MANAGED_J2


def test_no_secret_or_per_profile_preference_is_in_the_managed_file():
    for word in ("api_key: \"{{ composition_hermes_oidc_client_secret", "client_secret", "model:", "platform_toolsets", "skills:"):
        assert word not in MANAGED_J2


def test_the_launch_config_stops_rendering_what_moved_when_the_scope_is_on():
    for marker in (
        "{% if composition_hermes_provider_key and not composition_hermes_managed_scope %}",
        "{% if composition_hermes_webapp and not composition_hermes_managed_scope %}",
        "{% if composition_hermes_mcp_servers | length > 0 and not composition_hermes_managed_scope %}",
        "{% if composition_hermes_oidc and not composition_hermes_managed_scope %}",
        "{% if composition_hermes_trusted_proxies | length > 0 and not composition_hermes_managed_scope %}",
    ):
        assert marker in CONFIG_J2, marker


def test_the_launch_config_keeps_the_byte_stable_boot_pins():
    assert "allow_lazy_installs: false" in CONFIG_J2
    assert "multiplex_profiles: true" in CONFIG_J2


def test_compose_mounts_the_managed_dir_read_only_and_only_when_on():
    mount = re.search(r"\{% if composition_hermes_managed_scope %\}.*?:/etc/hermes:ro.*?\{% endif %\}", COMPOSE_J2, re.S)
    assert mount


def test_managed_dir_and_file_are_written_before_anything_starts_the_container():
    assert TASKS.index("Ensure the managed scope directory exists") < TASKS.index("Deploy the managed scope config")
    assert "Restart Hermes" in TASKS.split("Deploy the managed scope config")[1].split("\n\n")[0]


def test_every_profile_starts_only_servers_that_exist():
    root = set(SERVERS)
    for name, decl in PROFILES.items():
        assert set(decl.get("mcp_enabled", [])) <= root, name
        assert re.fullmatch(r"[a-z][a-z0-9_]*", name)


def test_the_host_profiles_are_the_ones_that_exist_today():
    assert set(PROFILES) == {"coding", "homeassistant", "researcher", "secretary"}


def test_no_root_server_is_declared_disabled():
    for name, server in SERVERS.items():
        assert server.get("enabled") is not False and not server.get("disabled"), name


def test_the_seed_only_rewrites_a_profile_when_it_adds_something():
    assert "_hermes_profile_result != _hermes_profile_current" in TASKS
    assert "hermes_mcp_seed(" in TASKS
    assert "Restart Hermes" in TASKS.split("Seed the managed profiles' MCP toggles")[1].split("\n# ----")[0]


def test_profile_tasks_need_the_managed_scope():
    assert "composition_hermes_managed_scope | bool" in TASKS.split("Validate the managed profiles")[1].split("Check the managed profile homes")[0]


def test_profiles_are_handled_before_the_env_delivery_discovers_their_directories():
    assert TASKS.index("Seed the managed profiles' MCP toggles") < TASKS.index("# MCP placeholder env-file delivery")
