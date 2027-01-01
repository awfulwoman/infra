"""The merge that keeps the launch profile's config.yaml Ansible-declared without owning it.

Three kinds of declared key, each with a promise these tests pin:
enforce wins every time, union only ever adds, seed only fills what is missing.
The last property of all: applying the same declaration twice changes nothing,
which is what keeps Restart Hermes quiet.
"""

import pytest

from hermes_default_config import enforce, hermes_default_config, seed, union

LIVE = {
    "_config_version": 69,
    "model": {"default": "glm", "provider": "ollama", "base_url": "https://o/v1", "context_length": 64000},
    "terminal": {"backend": "local"},
    "platforms": {"api_server": {"port": 8642}},
    "plugins": {"enabled": ["hermes-mobile-app-connector", "memory-wiki"], "disabled": ["basic"]},
    "gateway": {"multiplex_profiles": True},
    "security": {"allow_lazy_installs": False},
}
DECLARATION = {
    "enforce": {"platforms": {"api_server": {"port": 8642}}, "terminal": {"backend": "local"},
                "gateway": {"multiplex_profiles": True}},
    "union": {"plugins": {"enabled": ["memory-wiki"], "disabled": ["basic"]}},
    "seed": {"model": {"default": "glm", "provider": "ollama", "base_url": "https://o/v1", "context_length": 64000}},
}


def test_a_file_that_already_matches_is_unchanged():
    assert hermes_default_config(LIVE, DECLARATION) == LIVE


def test_applying_twice_changes_nothing():
    once = hermes_default_config({}, DECLARATION)
    assert hermes_default_config(once, DECLARATION) == once


def test_enforce_puts_a_changed_value_back():
    current = {**LIVE, "platforms": {"api_server": {"port": 9999}}, "terminal": {"backend": "docker"}}
    out = hermes_default_config(current, DECLARATION)
    assert out["platforms"]["api_server"]["port"] == 8642
    assert out["terminal"]["backend"] == "local"


def test_enforce_keeps_sibling_keys_the_declaration_does_not_name():
    current = {"platforms": {"api_server": {"port": 1, "key": "k"}, "telegram": {"x": 1}}}
    out = enforce(current, {"platforms": {"api_server": {"port": 8642}}})
    assert out["platforms"] == {"api_server": {"port": 8642, "key": "k"}, "telegram": {"x": 1}}


def test_enforce_replaces_a_declared_list_whole():
    assert enforce({"a": [1, 2, 3]}, {"a": [9]}) == {"a": [9]}


def test_union_adds_and_never_removes():
    current = {"plugins": {"enabled": ["user-plugin", "memory-wiki"]}}
    out = union(current, {"plugins": {"enabled": ["memory-wiki", "hermes-mobile-app-connector"]}})
    assert out["plugins"]["enabled"] == ["user-plugin", "memory-wiki", "hermes-mobile-app-connector"]


def test_union_creates_a_missing_list():
    assert union({}, {"plugins": {"disabled": ["basic"]}}) == {"plugins": {"disabled": ["basic"]}}


def test_union_is_order_stable_and_has_no_duplicates():
    out = union({"l": ["b", "a"]}, {"l": ["a", "c", "c"]})
    assert out["l"] == ["b", "a", "c"]


@pytest.mark.parametrize("current,additions", [({"p": "text"}, {"p": ["x"]}), ({"p": ["x"]}, {"p": {"q": ["y"]}})])
def test_union_refuses_a_shape_clash_rather_than_overwriting(current, additions):
    with pytest.raises(ValueError, match="union:"):
        union(current, additions)


def test_union_refuses_a_scalar_in_the_declaration():
    with pytest.raises(ValueError, match="must be a list"):
        union({}, {"port": 1})


def test_seed_never_reverts_the_users_choice():
    current = {"model": {"default": "claude", "provider": "anthropic"}}
    out = seed(current, {"model": {"default": "glm", "provider": "ollama", "context_length": 64000}})
    assert out["model"] == {"default": "claude", "provider": "anthropic", "context_length": 64000}


def test_seed_fills_a_file_that_has_nothing():
    assert seed({}, {"model": {"default": "glm"}}) == {"model": {"default": "glm"}}


def test_seed_treats_an_explicit_null_as_missing_but_keeps_false_and_zero():
    out = seed({"a": None, "b": False, "c": 0}, {"a": 1, "b": True, "c": 5})
    assert out == {"a": 1, "b": False, "c": 0}


def test_a_bare_string_model_is_left_alone():
    assert seed({"model": "glm"}, {"model": {"default": "x"}}) == {"model": "glm"}


def test_a_boot_stamp_and_the_users_edits_survive_the_apply():
    current = {**LIVE, "_default_plugins_installed": ["a"], "display": {"compact": True},
               "model": {**LIVE["model"], "default": "claude"}}
    out = hermes_default_config(current, DECLARATION)
    assert out["_default_plugins_installed"] == ["a"]
    assert out["display"] == {"compact": True}
    assert out["model"]["default"] == "claude"


def test_input_is_not_mutated():
    current = {"plugins": {"enabled": ["x"]}}
    hermes_default_config(current, DECLARATION)
    assert current == {"plugins": {"enabled": ["x"]}}


def test_a_null_or_missing_file_is_an_empty_one():
    assert hermes_default_config(None, {"enforce": {"a": 1}}) == {"a": 1}


def test_an_unknown_section_is_refused():
    with pytest.raises(ValueError, match="unknown declaration"):
        hermes_default_config({}, {"enforced": {}})


def test_the_order_is_seed_then_enforce_so_enforce_wins():
    out = hermes_default_config({}, {"seed": {"a": 1}, "enforce": {"a": 2}})
    assert out == {"a": 2}
