"""The agentmemory profile's MCP allowlist must copy real root servers.

Profiles are independent islands (profiles.py seeds the model block and
never merges the root config), so the root mcp_servers table never reaches
the agentmemory profile. The allowlist (`composition_hermes_agentmemory_profile_mcp_servers`)
copies named root entries verbatim - full tool surface - and their
${VAR} placeholders resolve from the profile's .env, which the generic
routed-profile delivery already populates.

Two failure shapes to pin: a typo in the allowlist would register nothing
and fail silently, so the assert must refuse unknown names; and the
config merge must combine the allowlist before the explicit agentmemory
entry, so the trimmed shim always wins its own key.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TASKS = (REPO / "roles/composition-hermes/tasks/main.yaml").read_text()
DEFAULTS = (REPO / "roles/composition-hermes/defaults/main.yaml").read_text()
STORAGE = (REPO / "inventory/host_vars/server-64gb-storage/core.yaml").read_text()


def _allowlisted(host=STORAGE):
    """The host's allowlist, with a naive fallback for the role default."""
    for text in (host, DEFAULTS):
        match = re.search(
            r"^composition_hermes_agentmemory_profile_mcp_servers: (.*)$", text, re.M
        )
        if match:
            return [item.strip() for item in match.group(1).strip("[]").split(",") if item.strip()]
    return []


def _root_server_names():
    """Top-level keys of the composition_hermes_mcp_servers table."""
    lines = STORAGE.splitlines()
    start = next(
        i for i, line in enumerate(lines)
        if line.startswith("composition_hermes_mcp_servers:")
    )
    names = []
    for line in lines[start + 1:]:
        if not line.startswith(" "):
            break  # next hostvar
        match = re.match(r"^  ([a-z][a-z0-9-]*):(?:\s|$)", line)
        if match:
            names.append(match.group(1))
    return names


def test_default_is_opt_in():
    assert re.search(
        r"^composition_hermes_agentmemory_profile_mcp_servers: \[\]$",
        DEFAULTS,
        re.M,
    ), "the role default must register no extra servers"


def test_storage_allowlist_names_root_table_entries():
    root = _root_server_names()
    assert root, "the root table keys must be discoverable"
    allowlist = _allowlisted()
    assert allowlist, "storage opts the coding profile into real servers"
    unknown = set(allowlist) - set(root)
    assert not unknown, f"unknown names (assert would fail at deploy): {unknown}"


def test_unknown_allowlist_names_fail_loud():
    assert "difference(composition_hermes_mcp_servers" in TASKS.replace("\n", " "), (
        "the assert must reject names absent from the root table"
    )


def test_merge_combines_allowlist_before_agentmemory():
    merge = TASKS.index("_hermes_am_seed.get('mcp_servers', {}) | combine(")
    allowlist = TASKS.index("_hermes_am_extra_servers", merge)
    shim = TASKS.index("'agentmemory'", merge)
    assert merge < allowlist < shim, (
        "the allowlist must be combined before the explicit agentmemory"
        " entry, so the trimmed shim always wins its own key"
    )


def test_allowlist_fact_reads_root_table_and_selects_by_name():
    fact = re.search(
        r"Collect the profile's allowlisted MCP servers.*?items2dict",
        TASKS,
        re.S,
    )
    assert fact, "the allowlist fact must exist"
    body = fact.group(0)
    assert "composition_hermes_mcp_servers" in body
    assert "selectattr('key', 'in', composition_hermes_agentmemory_profile_mcp_servers)" in body, (
        "the selection must filter the root table by the allowlist"
    )
