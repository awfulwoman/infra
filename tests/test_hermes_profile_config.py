"""The merge that keeps a managed profile's config.yaml Ansible-declared.

Hermes seeds a profile's config and keeps writing into it, so the role merges
what it declares and leaves everything else alone. These tests pin the merge
semantics the role relies on: declared lists are the whole list, undeclared
keys survive, mcp_servers is exact only when declared, and re-applying the
same declaration changes nothing (which is what keeps Restart Hermes quiet).
"""

import pytest

from hermes_profile_config import deep_merge, hermes_profile_config

ROOT = {
    "searxng": {"url": "https://s/mcp", "enabled": True, "headers": {"Authorization": "Bearer ${S}"}},
    "karakeep": {"url": "https://k/mcp", "enabled": True, "headers": {"Authorization": "Bearer ${K}"}},
    "weather": {"url": "https://w/mcp", "enabled": True},
}
SEED = {
    "_config_version": 61,
    "known_builtin_toolsets": ["a"],
    "model": {"default": "m", "provider": "p"},
    "platform_toolsets": {"cli": ["memory", "todo"]},
    "mcp_servers": {"obsidian": {"url": "https://retired/mcp", "enabled": True}},
}


def test_config_deep_merges_and_replaces_lists():
    out = hermes_profile_config(
        SEED, {"config": {"platform_toolsets": {"cli": ["memory"]}, "model": {"api_mode": "x"}}}, ROOT
    )
    assert out["platform_toolsets"] == {"cli": ["memory"]}
    assert out["model"] == {"default": "m", "provider": "p", "api_mode": "x"}


def test_undeclared_keys_survive():
    out = hermes_profile_config(SEED, {"config": {"model": {"default": "n"}}}, ROOT)
    assert out["_config_version"] == 61
    assert out["known_builtin_toolsets"] == ["a"]


def test_mcp_servers_are_exactly_the_declared_ones():
    out = hermes_profile_config(SEED, {"mcp_servers": {"searxng": {}, "weather": {}}}, ROOT)
    assert set(out["mcp_servers"]) == {"searxng", "weather"}
    assert out["mcp_servers"]["searxng"] == ROOT["searxng"]


def test_override_deep_merges_into_the_root_definition():
    out = hermes_profile_config(
        SEED,
        {"mcp_servers": {"karakeep": {"enabled": False, "headers": {"Authorization": "Bearer ${KB}"}}}},
        ROOT,
    )
    assert out["mcp_servers"]["karakeep"] == {
        "url": "https://k/mcp",
        "enabled": False,
        "headers": {"Authorization": "Bearer ${KB}"},
    }


def test_mcp_servers_left_alone_when_not_declared():
    out = hermes_profile_config(SEED, {"config": {"model": {"default": "n"}}}, ROOT)
    assert out["mcp_servers"] == SEED["mcp_servers"]


def test_an_empty_declaration_clears_the_servers():
    assert hermes_profile_config(SEED, {"mcp_servers": {}}, ROOT)["mcp_servers"] == {}


def test_unknown_server_is_refused():
    with pytest.raises(KeyError, match="nope"):
        hermes_profile_config(SEED, {"mcp_servers": {"nope": {}}}, ROOT)


def test_applying_twice_is_a_no_op():
    decl = {"mcp_servers": {"searxng": {}}, "config": {"platform_toolsets": {"cli": ["memory"]}}}
    once = hermes_profile_config(SEED, decl, ROOT)
    assert hermes_profile_config(once, decl, ROOT) == once


def test_inputs_are_not_mutated():
    seed = {"model": {"default": "m"}}
    hermes_profile_config(seed, {"config": {"model": {"default": "n"}}}, ROOT)
    assert seed == {"model": {"default": "m"}}


def test_deep_merge_replaces_a_scalar_with_a_dict():
    assert deep_merge({"a": 1}, {"a": {"b": 2}}) == {"a": {"b": 2}}
