"""The role must deliver MCP placeholder values into the env files multiplex reads.

The multiplex opt-out (infra#596) failed live and proved v1.0.8's real
behaviour: with 2+ profiles registered the boot settles multiplex itself
and persists `gateway.multiplex_profiles: true` into config.yaml
(persist_resolved_default, an explicit false is rewritten in place). Under
multiplex the ${VAR} resolver in `mcp_servers` reads only the profile
secret scope - the launch profile's `/opt/data/.env` (env_loader loads it
with override=True, so the file wins) and each routed profile's
`/opt/data/profiles/<name>/.env` - and never the container environment,
which is why `.environment_vars` delivery fails closed for tokened
servers.

So the tasks must write every `${VAR}` the servers reference - restricted
to `mcp_env` keys that have a value, so shim-only keys (gh, playrunner)
never reach the files - into those files, `no_log`, and notify
`Restart Hermes`: a running gateway memoizes its secret scopes, and only
the per-profile startup discovery re-reads them.
"""

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
TASKS = (REPO / "roles/composition-hermes/tasks/main.yaml").read_text()

# The placeholder regex exactly as the tasks embed it in the regex_findall.
PLACEHOLDER_REGEX = r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}"


def _all_tasks():
    return yaml.safe_load(TASKS)


def _delivery_lineinfile_tasks():
    """The lineinfile tasks that write placeholders into Hermes env files."""
    return [
        t["ansible.builtin.lineinfile"]
        for t in _all_tasks()
        if t.get("ansible.builtin.lineinfile")
        and "composition_hermes_mcp_env[" in str(
            t["ansible.builtin.lineinfile"].get("line", "")
        )
    ]


def _derivation_expression():
    for t in _all_tasks():
        fact = t.get("ansible.builtin.set_fact")
        if fact and "_hermes_mcp_env_deliveries" in fact:
            return fact["_hermes_mcp_env_deliveries"]
    return ""


def test_delivered_key_set_is_derived_from_placeholders_intersected_with_mcp_env():
    expr = _derivation_expression()
    assert expr, "the delivery task must derive the key set in _hermes_mcp_env_deliveries"
    # placeholders read from the rendered mcp_servers dict...
    assert "composition_hermes_mcp_servers | to_json" in expr
    assert "regex_findall" in expr
    assert PLACEHOLDER_REGEX in expr
    # ...intersected with mcp_env keys that have a non-empty value.
    assert "intersect" in expr
    assert "composition_hermes_mcp_env" in expr
    assert "selectattr('value', 'ne', '')" in expr


def test_launch_profile_env_file_receives_the_values():
    matches = [
        mod
        for mod in _delivery_lineinfile_tasks()
        if mod.get("path") == "{{ composition_config }}/data/.env"
    ]
    assert len(matches) == 1, f"expected exactly one launch-profile delivery, got {len(matches)}"
    mod = matches[0]
    assert mod["regexp"] == "^{{ _hermes_mcp_key }}="
    assert mod["line"] == (
        "{{ _hermes_mcp_key }}={{ composition_hermes_mcp_env[_hermes_mcp_key] }}"
    )
    assert mod.get("create") is True
    assert mod.get("mode") == "0600"
    assert mod.get("owner") == "{{ ansible_user }}"
    assert mod.get("group") == "{{ ansible_user }}"


def test_routed_profile_env_files_receive_the_values():
    matches = [
        mod
        for mod in _delivery_lineinfile_tasks()
        if "_hermes_mcp_pair[0]" in str(mod.get("path", ""))
    ]
    assert len(matches) == 1, f"expected exactly one routed-profile delivery, got {len(matches)}"
    mod = matches[0]
    assert mod["regexp"] == "^{{ _hermes_mcp_pair[1] }}="
    assert mod["line"] == (
        "{{ _hermes_mcp_pair[1] }}={{ composition_hermes_mcp_env[_hermes_mcp_pair[1]] }}"
    )
    assert mod.get("create") is True
    assert mod.get("mode") == "0600"
    assert mod.get("owner") == "{{ ansible_user }}"
    assert mod.get("group") == "{{ ansible_user }}"


def test_routed_profile_discovery_walks_existing_profile_directories():
    finds = [
        t["ansible.builtin.find"]
        for t in _all_tasks()
        if t.get("ansible.builtin.find")
    ]
    assert any(
        mod.get("paths") == "{{ composition_config }}/data/profiles"
        and mod.get("file_type") == "directory"
        for mod in finds
    ), "the routed-profile delivery must discover existing profile directories live"


def test_both_delivery_tasks_are_no_log_and_notify_restart():
    tasks = [
        t
        for t in _all_tasks()
        if t.get("ansible.builtin.lineinfile")
        and "composition_hermes_mcp_env[" in str(
            t["ansible.builtin.lineinfile"].get("line", "")
        )
    ]
    assert len(tasks) == 2, f"expected the launch + routed delivery tasks, got {len(tasks)}"
    for t in tasks:
        assert t.get("no_log") is True
        assert "Restart Hermes" in (t.get("notify") or [])


def test_environment_vars_render_keeps_carrying_the_values():
    # The unchanged delivery path: values must still reach .environment_vars.
    env_template = (REPO / "roles/composition-hermes/templates/environment_vars.j2").read_text()
    assert "composition_hermes_mcp_env" in env_template
