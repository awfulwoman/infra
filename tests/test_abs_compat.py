import pathlib

import pytest
import yaml

from abs_compat import (
    silo_abs_libraries,
    silo_abs_predecessors,
    silo_abs_subdomains,
)

SILO_DEFAULTS_PATH = (
    pathlib.Path(__file__).resolve().parent.parent
    / "roles"
    / "composition-silo"
    / "defaults"
    / "main.yaml"
)


@pytest.fixture
def silo_defaults():
    return yaml.safe_load(SILO_DEFAULTS_PATH.read_text())


def test_flag_true_keeps_every_abs_compat_entry():
    labels = ["silo", "jellyfin", "audiobookshelf"]

    assert silo_abs_subdomains(labels, True) == labels
    assert silo_abs_predecessors(["jellyfin", "audiobookshelf"], True) == [
        "jellyfin",
        "audiobookshelf",
    ]
    libraries = [
        {"name": "Movies"},
        {"name": "Audiobooks"},
        {"name": "Books"},
    ]
    assert silo_abs_libraries(libraries, True) == libraries


def test_flag_false_drops_audiobookshelf_from_silos_subdomains():
    """With composition_silo_audiobookshelf_enabled false, silo's subdomain
    list excludes audiobookshelf: the standalone
    composition-audiobookshelf re-claims the label, and a silo claim would
    trip the infra-named duplicate-CNAME assertion.
    """
    labels = ["silo", "jellyfin", "audiobookshelf"]

    assert silo_abs_subdomains(labels, False) == ["silo", "jellyfin"]


def test_string_flag_false_is_coerced():
    """Host vars may carry the string form the way Ansible's `| bool`
    accepts; the drop still has to happen.
    """
    assert silo_abs_subdomains(["silo", "audiobookshelf"], "false") == ["silo"]
    assert silo_abs_subdomains(["silo", "audiobookshelf"], "true") == [
        "silo",
        "audiobookshelf",
    ]


def test_flag_false_drops_audiobooks_library_and_predecessor():
    libraries = [
        {"name": "Movies"},
        {"name": "Audiobooks"},
        {"name": "Books"},
    ]

    assert silo_abs_libraries(libraries, False) == [
        {"name": "Movies"},
        {"name": "Books"},
    ]
    # Retiring a resurrected audiobookshelf would `docker compose down`
    # exactly what the rollback needs; it must drop out of teardown.
    assert silo_abs_predecessors(["jellyfin", "audiobookshelf"], False) == [
        "jellyfin"
    ]


def test_flag_false_is_idempotent_for_already_absent_entries():
    assert silo_abs_subdomains(["silo", "jellyfin"], False) == ["silo", "jellyfin"]
    assert silo_abs_subdomains([], False) == []
    assert silo_abs_libraries([], False) == []
    assert silo_abs_predecessors([], False) == []


def test_silo_defaults_default_the_flag_to_true(silo_defaults):
    """The flag must default to true so every host that does not run the
    standalone composition beside silo keeps today's behaviour.
    """
    assert silo_defaults["composition_silo_audiobookshelf_enabled"] is True


def test_silo_declared_subdomains_keep_the_flag_true_shape(silo_defaults):
    """The plain YAML list read by the composition_dns_subdomains lookup
    cannot be conditional, so it must keep the flag-true shape with
    audiobookshelf present: hosts that disable the endpoint pin the rendered
    list instead. If the declared list drops the label silently, flag-true
    hosts without a pin lose their audiobookshelf CNAME.
    """
    assert "audiobookshelf" in silo_defaults["composition_dns_subdomains"]
    assert silo_defaults["composition_silo_predecessors"] == [
        "jellyfin",
        "audiobookshelf",
    ]
    assert any(
        library["name"] == "Audiobooks"
        for library in silo_defaults["composition_silo_libraries_base"]
    )


def test_rendered_wiring_references_the_flag_and_the_filters(silo_defaults):
    """The rendered lists must stay wired to the flag through the pure
    filter functions; a drift that hardcodes a list or loses one of the
    two drops would desync provisioning and teardown.
    """
    for var, function in [
        ("composition_silo_libraries", "silo_abs_libraries"),
        ("composition_silo_predecessors_to_retire", "silo_abs_predecessors"),
    ]:
        expression = silo_defaults[var]
        assert f"| {function}(" in expression, f"{var} misses the {function} filter"
        assert (
            "composition_silo_audiobookshelf_enabled" in expression
        ), f"{var} misses the flag"


def test_storage_pin_applies_the_same_drop_rule():
    """The dns_records export play cannot see role defaults, so the silo
    pin in the storage host's compositions: entry resolves from inventory
    variables alone. It must still apply the same drop rule via the same
    filter function - a hand-written static label list would drift from the
    flag. (Text-level contract: labels values are Jinja, which pyyaml-hosted
    tests cannot evaluate.)
    """
    pin = _read_pin_labels()
    assert "silo_abs_subdomains" in pin
    assert "composition_silo_audiobookshelf_enabled" in pin
    assert "'audiobookshelf'" in pin


def _read_pin_labels():
    host_vars_path = (
        pathlib.Path(__file__).resolve().parent.parent
        / "inventory"
        / "host_vars"
        / "server-64gb-storage"
        / "core.yaml"
    )
    lines = host_vars_path.read_text().splitlines()
    start = next(
        i for i, line in enumerate(lines) if line.strip() == "- composition: silo"
    )
    pin = []
    started = False
    for line in lines[start:]:
        if "labels: >-" in line:
            started = True
            continue
        if started and line.startswith("      "):
            pin.append(line.strip())
        elif started:
            break
    assert pin, "silo pin labels not found"
    return "\n".join(pin)


def test_defaults_file_is_plain_yaml_without_stray_labels(silo_defaults):
    """The subdomain discovery lookup parses this file as plain YAML; a
    malformed entry (for example a Jinja expression as a list member) would
    surface as a broken literal DNS label rather than a flag result.
    """
    discovered = silo_defaults["composition_dns_subdomains"]
    assert all(isinstance(label, str) and "{{" not in label for label in discovered)
