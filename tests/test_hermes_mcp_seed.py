"""The toggle seed that lets a profile switch managed MCP servers on and off.

The servers are defined once in the managed scope file; each profile only
holds an on/off entry, and `hermes mcp enable|disable` can only flip a server
the profile's own config.yaml already has an entry for. The seed writes the
missing entries and never touches one that exists, so a user's or agent's
choice survives every later apply.
"""

import pytest

from hermes_mcp_seed import hermes_mcp_definitions, hermes_mcp_seed

SERVERS = ["devops", "searxng", "weather"]


def test_missing_servers_get_an_entry_with_the_chosen_state():
    out = hermes_mcp_seed({}, SERVERS, ["searxng"])
    assert out["mcp_servers"] == {
        "devops": {"enabled": False},
        "searxng": {"enabled": True},
        "weather": {"enabled": False},
    }


def test_no_enabled_list_starts_everything_on():
    out = hermes_mcp_seed({}, SERVERS, None)
    assert all(entry == {"enabled": True} for entry in out["mcp_servers"].values())


def test_empty_enabled_list_starts_everything_off():
    out = hermes_mcp_seed({}, SERVERS, [])
    assert all(entry == {"enabled": False} for entry in out["mcp_servers"].values())


@pytest.mark.parametrize("existing", [{"enabled": True}, {"enabled": False}, {"url": "https://own/mcp"}, {}])
def test_an_existing_entry_is_never_touched(existing):
    config = {"mcp_servers": {"devops": existing}}
    out = hermes_mcp_seed(config, SERVERS, [])
    assert out["mcp_servers"]["devops"] == existing


def test_a_user_switching_a_server_on_survives_the_next_apply():
    first = hermes_mcp_seed({}, SERVERS, [])
    first["mcp_servers"]["devops"]["enabled"] = True  # `hermes mcp enable devops`
    second = hermes_mcp_seed(first, SERVERS, [])
    assert second["mcp_servers"]["devops"] == {"enabled": True}
    assert second == first


def test_applying_twice_changes_nothing():
    once = hermes_mcp_seed({"a": 1}, SERVERS, ["weather"])
    assert hermes_mcp_seed(once, SERVERS, ["weather"]) == once


def test_unmanaged_entries_and_other_keys_are_kept():
    config = {"_config_version": 61, "mcp_servers": {"retired": {"url": "https://old/mcp"}}}
    out = hermes_mcp_seed(config, SERVERS, ["weather"])
    assert out["_config_version"] == 61
    assert out["mcp_servers"]["retired"] == {"url": "https://old/mcp"}


def test_a_null_mcp_servers_section_is_treated_as_empty():
    out = hermes_mcp_seed({"mcp_servers": None}, SERVERS, ["weather"])
    assert set(out["mcp_servers"]) == set(SERVERS)


def test_input_is_not_mutated():
    config = {"mcp_servers": {"devops": {"enabled": True}}}
    hermes_mcp_seed(config, SERVERS, [])
    assert config == {"mcp_servers": {"devops": {"enabled": True}}}


def test_a_name_outside_the_managed_servers_is_refused():
    with pytest.raises(KeyError, match="not in composition_hermes_mcp_servers"):
        hermes_mcp_seed({}, SERVERS, ["searxgn"])


# ---- the managed-scope definitions ---------------------------------------


def test_definitions_drop_enabled_so_each_profile_can_set_it():
    root = {"searxng": {"url": "https://s/mcp", "enabled": True, "headers": {"Authorization": "Bearer ${S}"}}}
    assert hermes_mcp_definitions(root) == {
        "searxng": {"url": "https://s/mcp", "headers": {"Authorization": "Bearer ${S}"}}
    }


def test_definitions_keep_everything_else_and_do_not_mutate_the_root():
    root = {"a": {"url": "https://a/mcp", "enabled": True, "tools": {"include": ["x"]}}}
    out = hermes_mcp_definitions(root)
    assert out["a"]["tools"] == {"include": ["x"]}
    assert root["a"]["enabled"] is True


@pytest.mark.parametrize("server", [{"url": "u", "enabled": False}, {"url": "u", "disabled": True}])
def test_a_server_declared_disabled_is_refused(server):
    with pytest.raises(KeyError, match="declared disabled"):
        hermes_mcp_definitions({"x": server})


def test_no_servers_is_an_empty_table():
    assert hermes_mcp_definitions(None) == {}
