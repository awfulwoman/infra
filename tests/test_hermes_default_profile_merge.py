"""The launch profile's config.yaml as declared keys, and the wiring around the merge.

The merge itself is tested in test_hermes_default_config.py. These pin what the role
hands it (default-profile.yaml.j2, read textually because CI has no Jinja) and the
tasks that run it: opt-in, refused without the managed scope, a file is created only when
missing, and it is written only when the merge changes it by value.
"""

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
ROLE = REPO / "roles/composition-hermes"
DEFAULTS = yaml.safe_load((ROLE / "defaults/main.yaml").read_text())
HOST = yaml.safe_load((REPO / "inventory/host_vars/server-64gb-storage/core.yaml").read_text())
TASKS = (ROLE / "tasks/main.yaml").read_text()
DECLARATION = (ROLE / "templates/default-profile.yaml.j2").read_text()
CONFIG_J2 = (ROLE / "templates/config.yaml.j2").read_text()


def section(name):
    """One top-level section of the declaration template: its YAML lines, plus the gating `if` lines,
    without comments and without the `set` lines the template uses to build the plugin list."""
    body = DECLARATION.split(f"\n{name}:\n", 1)[1]
    body = re.split(r"\n[a-z]+:\n", body, maxsplit=1)[0]
    keep = [line for line in body.split("\n") if not line.lstrip().startswith("#") and "{% set" not in line]
    return "\n".join(keep)


def test_the_merge_is_opt_in_in_the_role_and_on_for_this_host():
    assert DEFAULTS["composition_hermes_default_profile_merge"] is False
    assert HOST["composition_hermes_default_profile_merge"] is True
    assert DEFAULTS["composition_hermes_default_mcp_enabled"] is None


def test_the_declaration_has_exactly_the_three_sections():
    assert re.findall(r"^([a-z]+):", DECLARATION, re.M) == ["enforce", "union", "seed"]


def test_only_what_must_be_identical_is_enforced():
    enforced = section("enforce")
    for key in ("port:", "backend:", "multiplex_profiles: true"):
        assert key in enforced
    for key in ("model", "plugins", "skills", "toolsets"):
        assert key not in enforced


def test_the_model_and_the_starting_choices_are_seeded_never_enforced():
    seeded = section("seed")
    assert "model:" in seeded and "default:" in seeded and "context_length:" in seeded
    assert "model:" not in section("enforce")


def test_plugins_and_toolsets_are_added_to_never_enforced():
    added = section("union")
    for key in ("enabled:", "disabled:", "disabled_toolsets:"):
        assert key in added


def test_nothing_that_moved_to_the_managed_scope_is_declared_here():
    for key in ("providers:", "webapp:", "mcp_servers:", "oauth:", "trusted_proxies:", "allow_lazy_installs"):
        assert key not in DECLARATION.replace("# ", "#"), key


def test_the_multiplex_flag_is_gated_and_enforced_in_the_file():
    enforced = section("enforce")
    assert enforced.index("{% if composition_hermes_multiplex_profiles %}") < enforced.index("multiplex_profiles: true")


def test_the_whole_file_render_only_runs_when_the_merge_is_off():
    render = TASKS.split("- name: Deploy Hermes config.yaml", 1)[1].split("\n\n", 1)[0]
    assert "and not composition_hermes_default_profile_merge" in render


def test_the_merge_needs_the_managed_scope_and_managed_config():
    assertion = TASKS.split("Validate the launch profile merge", 1)[1].split("when:", 1)[0]
    assert "composition_hermes_managed_scope | bool" in assertion
    assert "composition_hermes_manage_config | bool" in assertion


def test_a_missing_file_gets_only_the_schema_version_and_an_existing_one_is_left_alone():
    create = TASKS.split("Create the launch profile config.yaml when the volume has none", 1)[1].split("\n\n", 1)[0]
    assert "force: false" in create
    assert "_config_version: {{ composition_hermes_config_version }}" in create
    assert create.count("\\n") == 1 and "model" not in create


def test_the_merge_chains_the_declared_keys_then_the_mcp_seed():
    work = TASKS.split("Work out the launch profile config.yaml", 1)[1].split("\n\n", 1)[0]
    assert work.index("hermes_default_config(") < work.index("hermes_mcp_seed(")
    assert "default-profile.yaml.j2" in work


def test_the_file_is_written_only_when_the_merge_changes_it_by_value():
    deploy = TASKS.split("- name: Deploy the launch profile config.yaml", 1)[1].split("\n\n", 1)[0]
    assert "_hermes_default_result != _hermes_default_current" in deploy
    assert "Restart Hermes" in deploy
    assert "no_log: true" in deploy


def test_the_launch_file_is_handled_before_the_env_delivery_and_compose_start():
    assert TASKS.index("Deploy the launch profile config.yaml") < TASKS.index("# MCP placeholder env-file delivery")


def test_the_whole_file_template_keeps_its_boot_pins_for_the_off_path():
    assert "allow_lazy_installs: false" in CONFIG_J2
    assert "multiplex_profiles: true" in CONFIG_J2
