"""The deployed hermes config.yaml must equal its render.

Hermes rewrote the deployed config.yaml at boot: the plugin catalog's default
plugins stamped `_default_plugins_installed`, and pre-retirement boot also
stamped `gateway.multiplex_profiles`. Every Ansible re-render then produced a
different file - the Deploy task changed and Restart Hermes fired on every
full-core run on every hermes host.

The template now stops the boot write (`security.allow_lazy_installs: false`
makes the default-plugin pass refuse before it records anything) and renders
the multiplex key itself on opt-in hosts, so the rendered bytes are the final
bytes and the render is the only writer.
"""

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "roles/composition-hermes/templates/config.yaml.j2"
DEFAULTS = REPO / "roles/composition-hermes/defaults/main.yaml"
HERMES_HOSTS = [
    REPO / "inventory/host_vars/minipc-8gb-agatha/core.yaml",
    REPO / "inventory/host_vars/server-64gb-storage/core.yaml",
]


def test_lazy_installs_disabled_in_template():
    match = re.search(r"^security:\n  allow_lazy_installs: false$", TEMPLATE.read_text(), re.M)
    assert match, "config.yaml.j2 must pin security.allow_lazy_installs: false"


def test_template_never_writes_the_plugin_marker():
    match = re.search(r"^_default_plugins_installed:", TEMPLATE.read_text(), re.M)
    assert not match, (
        "the boot-stamped marker must stay out of the render - with lazy"
        " installs disabled Hermes stops recording it"
    )


def test_multiplex_key_is_hostvar_gated():
    src = TEMPLATE.read_text()
    gate = src.index("{% if composition_hermes_multiplex_profiles %}")
    key = src.index("multiplex_profiles: true")
    close = src.index("{% endif %}", gate)  # the gate holds no nested blocks
    assert key < close, "the multiplex key must render inside the hostvar gate"
    security = src.index("security:")
    assert close < security, "the multiplex block must close before the security block"


def test_role_default_stays_opt_in():
    src = DEFAULTS.read_text()
    assert re.search(r"^composition_hermes_multiplex_profiles: false$", src, re.M)


def test_both_hermes_hosts_opt_in():
    for host in HERMES_HOSTS:
        assert re.search(r"^composition_hermes_multiplex_profiles: true$", host.read_text(), re.M), host


def test_catalog_plugin_enabled_is_rendered():
    src = TEMPLATE.read_text()
    set_block = src.index("{% set _enabled_plugins = namespace(items=[]) %}")
    loop = src.index(
        "{% for _catalog_plugin in composition_hermes_plugins_catalog %}", set_block
    )
    add = src.index(
        "{% set _ = _enabled_plugins.items.append(_catalog_plugin.name) %}", loop
    )
    enabled = src.index("  enabled:", add)
    assert add < enabled, "catalog plugin names must reach the rendered enabled list"


def test_catalog_plugin_tasks_are_pinned_and_consent_free():
    tasks = (REPO / "roles/composition-hermes/tasks/main.yaml").read_text()
    for marker, force in (
        ("Install the catalog plugins at their pinned commits", False),
        ("Re-pin the catalog plugins at their pinned commits", True),
    ):
        head = tasks.index("- name: " + marker)
        nxt = tasks.find("- name:", head + 1)
        chain = tasks[head : nxt if nxt != -1 else len(tasks)]
        assert "--ref {{ catalog_plugin.version }}" in chain, marker
        assert "--yes-deps --enable" in chain, marker
        assert ("--force --yes-deps" in chain) == force, marker


def test_agatha_migrated_to_single_catalog_knob():
    agatha = yaml.safe_load(HERMES_HOSTS[0].read_text())
    assert "composition_hermes_mobile_app_connector" not in agatha, (
        "the catalog list is the single install knob - the explicit bool"
        " migrated into it"
    )
    entries = agatha["composition_hermes_plugins_catalog"]
    names = [e["name"] for e in entries]
    assert names[0] == "hermes-mobile-app-connector", names
    assert len(names) == len(set(names)), names
    for entry in entries:
        assert re.fullmatch(r"[0-9a-f]{40}", entry["version"]), entry
        assert "#" in entry["repo"], entry
        if "#" in entry["repo"]:
            assert entry["name"] == entry["repo"].split("#", 1)[1], entry
    storage = yaml.safe_load(HERMES_HOSTS[1].read_text())
    assert "composition_hermes_mobile_app_connector" in storage
    assert not storage.get("composition_hermes_plugins_catalog"), storage

