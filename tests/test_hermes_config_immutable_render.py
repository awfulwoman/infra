"""The deployed hermes config.yaml must equal its render.

Hermes rewrote the deployed config.yaml at boot: the plugin catalog's default
plugins stamped `_default_plugins_installed`, and older images stamped
`gateway.multiplex_profiles`. Every Ansible re-render then produced a
different file - the Deploy task changed and Restart Hermes fired on every
full-core run on every hermes host.

The template now stops the boot write (`security.allow_lazy_installs: false`
makes the default-plugin pass refuse before it records anything). The
multiplex key stays hostvar-gated and both hermes hosts opt in: in v1.0.8
the mode is multiplex-only once 2+ profiles are registered - the boot
settles the mode itself and persists gateway.multiplex_profiles: true
(persist_resolved_default, an explicit false is rewritten in place), so
rendering the key is the byte-stability pin that keeps the deployed bytes
identical with what the boot holds and stops the restart churn. The
${ENVVAR} values under multiplex are delivered into the profile env files
by the role's tasks; see tests/test_hermes_mcp_env_delivery.py.
Stable-render tests cover hosts that deploy hermes; agatha's hermes-jarvis
instance is retired (teardown #672) and deploys nothing.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "roles/composition-hermes/templates/config.yaml.j2"
DEFAULTS = REPO / "roles/composition-hermes/defaults/main.yaml"
HERMES_HOSTS = [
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
